"use client";

import { Camera, MapPin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "./api-client";
import { drawProofStamp, proofStampHeight } from "./proof-stamp";

export type CapturedPhoto = {
  jpeg: Blob;
  location: {
    id: string;
    latitude: number;
    longitude: number;
    accuracy: number;
    captured_ms: number;
    position_ms: number;
  };
};

export function attachPhoto(form: FormData, proof: CapturedPhoto) {
  form.append("photo", proof.jpeg, "camera-proof.jpg");
  form.append("capture", JSON.stringify(proof.location));
}

function readPosition() {
  return new Promise<GeolocationPosition>((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(resolve, error => {
      const message = error.code === error.PERMISSION_DENIED
        ? "Allow precise location in your browser and device settings to take a proof photo."
        : "Location could not be read. Turn on location services and try again from the site.";
      reject(new Error(message));
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 15_000 });
  });
}

function encodeJpeg(canvas: HTMLCanvasElement) {
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(jpeg => {
      if (jpeg) resolve(jpeg);
      else reject(new Error("This browser could not capture a photograph."));
    }, "image/jpeg", 0.88);
  });
}

async function takeFrame(video: HTMLVideoElement, area: string, position: CapturedPhoto["location"]) {
  const width = video.videoWidth;
  const height = video.videoHeight;
  if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || !width || !height ||
      !video.srcObject || !(video.srcObject as MediaStream).active) {
    throw new Error("The camera is unavailable. Close and reopen it to try again.");
  }
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 2398 / Math.max(width, height + proofStampHeight(width)));
  canvas.width = Math.round(width * scale);
  const frameHeight = Math.round(height * scale);
  canvas.height = frameHeight + proofStampHeight(canvas.width);
  const drawing = canvas.getContext("2d");
  if (!drawing) throw new Error("This browser could not capture a photograph.");
  drawing.drawImage(video, 0, 0, canvas.width, frameHeight);
  const stamp = { area, latitude: position.latitude, longitude: position.longitude,
    accuracy: position.accuracy, capturedMs: position.captured_ms };
  // The exact coordinates are available in this device's preview and the private capture metadata.
  drawProofStamp(drawing, frameHeight, stamp, false);
  const jpeg = await encodeJpeg(canvas);
  drawProofStamp(drawing, frameHeight, stamp, true);
  const preview = await encodeJpeg(canvas);
  return { jpeg, preview };
}

export default function CameraProof({ title, area, endpoint, version, disabled, onCaptured, onSave }: {
  title: string;
  area: string;
  endpoint: string;
  version?: number;
  disabled: boolean;
  onCaptured?: (proof: CapturedPhoto | undefined) => void;
  onSave?: (proof: CapturedPhoto) => Promise<boolean>;
}) {
  const camera = useRef<MediaStream | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const attempt = useRef<AbortController | null>(null);
  const [opened, setOpened] = useState(false);
  const [ready, setReady] = useState(false);
  const [phase, setPhase] = useState<"opening" | "capturing" | null>(null);
  const [error, setError] = useState("");
  const [photo, setPhoto] = useState<CapturedPhoto>();
  const [preview, setPreview] = useState("");

  useEffect(() => () => {
    attempt.current?.abort();
    camera.current?.getTracks().forEach(track => track.stop());
  }, []);

  useEffect(() => {
    if (opened && video.current) video.current.srcObject = camera.current;
  }, [opened]);

  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview);
  }, [preview]);

  function closeCamera() {
    attempt.current?.abort();
    camera.current?.getTracks().forEach(track => track.stop());
    camera.current = null;
    setOpened(false);
    setReady(false);
    setPhase(null);
  }

  function removePhoto() {
    setPhoto(undefined);
    setPreview("");
    onCaptured?.(undefined);
  }

  async function openCamera() {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || !navigator.geolocation) {
      setError("Camera and location require an HTTPS connection or localhost and a supported browser.");
      return;
    }
    const request = new AbortController();
    attempt.current = request;
    setPhase("opening");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } }, audio: false,
      });
      if (request.signal.aborted) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      camera.current = stream;
      setOpened(true);
    } catch {
      if (!request.signal.aborted) setError("Allow camera access in your browser or connect a camera, then try again.");
    } finally {
      if (!request.signal.aborted) setPhase(null);
    }
  }

  async function capture() {
    const request = attempt.current;
    const source = video.current;
    if (!request || !source) return;
    setError("");
    setPhase("capturing");
    try {
      const body = new FormData();
      if (version !== undefined) body.append("version", String(version));
      const session = await api<{ id: string }>(endpoint, { method: "POST", body, signal: request.signal });
      const position = await readPosition();
      if (request.signal.aborted) return;
      if (position.coords.accuracy > 100 || position.coords.accuracy <= 0) {
        throw new Error("Location accuracy must be within 100 metres. Enable precise location and try again from an open area.");
      }
      const capturedMs = Date.now();
      const positionMs = Math.floor(position.timestamp);
      const positionAge = capturedMs - positionMs;
      if (!Number.isFinite(positionAge) || positionAge < 0 || positionAge > 15_000) {
        throw new Error("The location reading is stale. Wait for a fresh location and take another photograph.");
      }
      const location = {
        id: session.id, latitude: position.coords.latitude, longitude: position.coords.longitude,
        accuracy: position.coords.accuracy, captured_ms: capturedMs, position_ms: positionMs,
      };
      const images = await takeFrame(source, area, location);
      if (request.signal.aborted) return;
      const proof = { jpeg: images.jpeg, location };
      setPhoto(proof);
      setPreview(URL.createObjectURL(images.preview));
      onCaptured?.(proof);
      closeCamera();
    } catch (problem) {
      if (!request.signal.aborted) setError((problem as Error).message);
    } finally {
      if (!request.signal.aborted) setPhase(null);
    }
  }

  return <div className="stack camera-proof">
    {opened && <video ref={video} autoPlay muted playsInline aria-label="Live camera preview"
      onCanPlay={() => setReady(true)} />}
    {photo && <figure className="stack">
      {/* The camera preview is a local object URL. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {preview && <img src={preview} alt="Captured proof preview" />}
      <figcaption className="small muted"><MapPin size={15} /> {area || "GPS capture"} · location accuracy ±{Math.ceil(photo.location.accuracy)} m.
        The saved photo shows the approximate GPS area.</figcaption>
    </figure>}
    <div className="control-row">
      {!opened && !phase && !photo && <button className="secondary" type="button" disabled={disabled}
        onClick={() => void openCamera()}><Camera size={17} />{title}</button>}
      {opened && <button className="primary" type="button" disabled={!ready || !!phase || disabled}
        onClick={() => void capture()}><Camera size={17} />Take GPS photo</button>}
      {(opened || phase === "opening") && <button className="text-button" type="button" onClick={closeCamera}>Close camera</button>}
      {photo && onSave && <button className="primary" type="button" disabled={disabled}
        onClick={async () => { if (await onSave(photo)) removePhoto(); }}>Save GPS photo</button>}
      {photo && <button className="text-button" type="button" disabled={disabled} onClick={removePhoto}>Remove photograph</button>}
    </div>
    {phase && <p className="small muted" role="status">{phase === "opening" ? "Opening camera…" : "Getting your precise location…"}</p>}
    {error && <p className="alert warning" role="alert">{error}</p>}
  </div>;
}
