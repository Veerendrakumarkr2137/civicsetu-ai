from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import warnings

from fastapi import HTTPException, UploadFile
import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete

from .cases import audit
from .db import now
from .models import Evidence, PhotoCapture, key


MAX_UPLOAD = 5 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 15_000_000
CAPTURE_LIFETIME = timedelta(minutes=10)
CLOCK_TOLERANCE = timedelta(seconds=30)


class CaptureLocation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: float = Field(gt=0, le=100)
    captured_ms: int = Field(ge=0, le=4102444800000)
    position_ms: int = Field(ge=0, le=4102444800000)


def open_capture(db, actor, target, kind, revision):
    issued = now()
    db.execute(delete(PhotoCapture).where(PhotoCapture.expires <= issued))
    capture = PhotoCapture(actor=actor.id, target=target, kind=kind, revision=revision,
                           issued=issued, expires=issued + CAPTURE_LIFETIME)
    db.add(capture)
    db.commit()
    return {"id": capture.id, "expires_in": int(CAPTURE_LIFETIME.total_seconds())}


def consume_capture(db, actor, target, kind, revision, payload):
    if not payload or len(payload) > 1000:
        raise HTTPException(422, "Take a photograph with the in-app camera and allow precise location.")
    try:
        location = CaptureLocation.model_validate_json(payload)
    except ValidationError as error:
        raise HTTPException(422, "Take a new camera photo with a valid location accurate to within 100 metres.") from error
    if not 0 <= location.captured_ms - location.position_ms <= 15_000:
        raise HTTPException(422, "The location reading is stale. Take another photograph.")
    captured = datetime.fromtimestamp(location.captured_ms / 1000, timezone.utc).replace(tzinfo=None)
    current = now()
    issued = db.scalar(delete(PhotoCapture).where(
        PhotoCapture.id == location.id, PhotoCapture.actor == actor.id, PhotoCapture.target == target,
        PhotoCapture.kind == kind, PhotoCapture.revision == revision, PhotoCapture.expires > current,
    ).returning(PhotoCapture.issued))
    if not issued:
        raise HTTPException(409, "The camera session expired or is unavailable. Take another photograph.")
    if not issued - CLOCK_TOLERANCE <= captured <= current + CLOCK_TOLERANCE:
        raise HTTPException(422, "Check your device's date and time, then take another photograph.")
    return {"captured_at": captured, "latitude": location.latitude, "longitude": location.longitude,
            "accuracy": location.accuracy}


def sanitize(upload: UploadFile) -> bytes:
    raw = upload.file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "Photographs can be up to 5 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=["JPEG"]) as source:
                if getattr(source, "is_animated", False):
                    raise ValueError("Expected one still image")
                result = ImageOps.exif_transpose(source).convert("RGB")
                result.thumbnail((2400, 2400))
                cleaned = BytesIO()
                result.save(cleaned, "JPEG", quality=88, optimize=True)
                return cleaned.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombWarning, Image.DecompressionBombError, ValueError) as error:
        raise HTTPException(415, "Take a new JPEG photograph with the in-app camera.") from error


class EvidenceStore:
    def __init__(self, settings):
        self.settings = settings

    def address(self, case, identifier):
        return f"{case.org}/{case.id}/{identifier}.jpeg"

    @property
    def headers(self):
        secret = self.settings.storage_key
        headers = {"apikey": secret}
        if not secret.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {secret}"
        return headers

    def path(self, address):
        root = self.settings.evidence_dir.resolve()
        target = (root / address).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404, "Evidence not found.")
        return target

    def put(self, address, image):
        if self.settings.supabase_url and not self.settings.demo:
            if not self.settings.storage_key:
                raise HTTPException(503, "Private evidence storage is not configured.")
            self.remote("POST", address, content=image, headers={"Content-Type": "image/jpeg"})
            return
        target = self.path(address)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(image)

    def read(self, address):
        if self.settings.supabase_url and not self.settings.demo:
            return self.remote("GET", address, authenticated=True).content
        target = self.path(address)
        if not target.is_file():
            raise HTTPException(404, "Evidence not found.")
        return target.read_bytes()

    def remove(self, address):
        if self.settings.supabase_url and not self.settings.demo:
            self.remote("DELETE", address)
        else:
            self.path(address).unlink(missing_ok=True)

    def remote(self, method, address, authenticated=False, **options):
        bucket = self.settings.bucket
        prefix = "authenticated/" if authenticated else ""
        url = f"{self.settings.supabase_url}/storage/v1/object/{prefix}{bucket}/{address}"
        headers = self.headers | options.pop("headers", {})
        try:
            response = httpx.request(method, url, headers=headers, timeout=10, **options)
            response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            raise HTTPException(503, "Private evidence storage is temporarily unavailable.") from error

    def record(self, db, case, actor, kind, image, capture, correlation):
        identifier = key()
        address = self.address(case, identifier)
        self.put(address, image)
        db.add(Evidence(id=identifier, grievance=case.id, uploader=actor.id, kind=kind, cycle=case.rejected,
                        content_type="image/jpeg", size=len(image), checksum=sha256(image).hexdigest(), **capture))
        case.updated = now()
        audit(db, case, actor, "EVIDENCE_ADDED", correlation, kind=kind, cycle=case.rejected, location_recorded=True)
        return address
