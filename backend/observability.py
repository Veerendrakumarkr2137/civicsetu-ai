from collections import defaultdict
from datetime import timezone
from hashlib import sha256

import httpx
from sqlalchemy import select

from .models import Audit, TraceExport


def hex_id(value):
    return sha256(value.encode()).hexdigest()[:16]


def nanos(value):
    return int(value.replace(tzinfo=timezone.utc).timestamp() * 1_000_000_000)


def attr(key, value):
    return {"key": key, "value": {"stringValue": str(value)}}


def safe_trace_values(event):
    details = event.details
    values = {key: details[key] for key in ("model", "confidence", "policy", "outcome")
              if isinstance(details.get(key), (str, int, float))}
    history = details.get("history")
    if history:
        values["historical_ids"] = ", ".join(item["id"] for item in history)
    return values


def trace_payload(records):
    groups = defaultdict(list)
    for record in records:
        groups[record.correlation].append(record)
    spans = []
    for correlation, batch in groups.items():
        root = hex_id(correlation)
        spans.append({"traceId": correlation, "spanId": root, "name": "CivicSetu AI workflow",
                      "startTimeUnixNano": str(nanos(batch[0].created)),
                      "endTimeUnixNano": str(nanos(batch[-1].created) + 1_000_000),
                      "attributes": [attr("langfuse.environment", "synthetic-demo")]})
        for event in batch:
            safe = [attr("civic.actor", event.actor), attr("civic.state", event.state)]
            safe.extend(attr(f"civic.{key}", value) for key, value in safe_trace_values(event).items())
            spans.append({"traceId": correlation, "spanId": hex_id(f"{correlation}:{event.id}"),
                          "parentSpanId": root, "name": event.action, "attributes": safe,
                          "startTimeUnixNano": str(nanos(event.created)),
                          "endTimeUnixNano": str(nanos(event.created) + 500_000)})
    return {"resourceSpans": [{
        "resource": {"attributes": [attr("service.name", "civicsetu-ai")]},
        "scopeSpans": [{"scope": {"name": "civicsetu.audit"}, "spans": spans}],
    }]}


def export_traces(sessions, settings):
    if not (settings.demo and settings.langfuse_url and settings.langfuse_public and settings.langfuse_secret):
        return 0
    with sessions() as db:
        cursor = db.get(TraceExport, "langfuse")
        last = cursor.last_audit if cursor else 0
        records = list(db.scalars(select(Audit).where(Audit.id > last, Audit.actor == "AI_SYSTEM").order_by(Audit.id).limit(200)))
    if not records:
        return 0
    response = httpx.post(f"{settings.langfuse_url}/api/public/otel/v1/traces",
                          auth=(settings.langfuse_public, settings.langfuse_secret),
                          headers={"x-langfuse-ingestion-version": "4"}, json=trace_payload(records),
                          timeout=8)
    response.raise_for_status()
    try:
        result = response.json() if response.content else {}
    except ValueError as error:
        raise httpx.ProtocolError("Langfuse returned an invalid receipt") from error
    if result.get("partialSuccess", {}).get("rejectedSpans", "0") not in ("0", 0):
        raise httpx.ProtocolError("Langfuse rejected part of the trace batch")
    with sessions.begin() as db:
        cursor = db.get(TraceExport, "langfuse", with_for_update=True)
        if not cursor:
            db.add(TraceExport(name="langfuse", last_audit=records[-1].id))
        else:
            cursor.last_audit = max(cursor.last_audit, records[-1].id)
    return len(records)
