from datetime import timedelta
import math

import httpx
from sqlalchemy import select, text

from .cases import SYSTEM, audit
from .intake import concept_vector, cosine, normalize, provider
from .models import Grievance, History, Incident


def embedding(settings, phrase):
    response = provider(settings, "embeddings", json={"model": settings.embedding_model, "input": phrase})
    values = response["data"][0]["embedding"]
    if not 1 <= len(values) <= 4000 or any(type(value) not in {float, int} or not math.isfinite(value) for value in values):
        raise ValueError("Invalid embedding")
    return "[" + ",".join(str(value) for value in values) + "]", len(values)


def vector_history(db, category, phrase, settings):
    available = db.scalar(text("SELECT to_regclass('public.historical_embeddings') IS NOT NULL"))
    if not available:
        return []
    vector, dimension = embedding(settings, phrase)
    return db.execute(text("""
        SELECT h.id, h.resolution, h.location,
               1 - (e.embedding OPERATOR(extensions.<=>) CAST(:vector AS extensions.vector)) AS similarity
        FROM historical_embeddings e JOIN historical_grievances h ON h.id = e.history
        WHERE h.category = :category AND e.model = :model AND e.dimensions = :dimensions
          AND h.resolution <> ''
        ORDER BY similarity DESC LIMIT 3
    """), {"vector": vector, "category": category, "model": settings.embedding_model, "dimensions": dimension}).all()


def retrieve(db, category, case, settings):
    query = concept_vector(case.description, category.keywords)
    matching = []
    if settings.ai_url and settings.embedding_model and db.bind.dialect.name == "postgresql":
        try:
            ranked = vector_history(db, category.id, case.description, settings)
            if ranked:
                return [{"id": item.id, "similarity": round(item.similarity, 3),
                         "resolution": item.resolution, "taluka": item.location}
                        for item in ranked if item.similarity >= 0.4], settings.embedding_model
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError):
            pass
    for row in db.scalars(select(History).where(
        History.category == category.id, History.resolution != ""
    ).order_by(History.id).limit(1000)):
        score = cosine(query, concept_vector(row.description, category.keywords))
        if score >= 0.25:
            matching.append({"id": row.id, "similarity": round(score, 3), "resolution": row.resolution, "taluka": row.location})
    matching.sort(key=lambda item: (-item["similarity"], not case.region and item["taluka"] != case.location, item["id"]))
    return matching[:3], "multilingual-concept-vectors"


def duplicate_features(category, one, two):
    asset_a, asset_b = (normalize(item.facts.get("asset", "")) for item in (one, two))
    anchor_a, anchor_b = (normalize(item.facts.get("anchor", "")) for item in (one, two))
    segment_a, segment_b = (normalize(item.facts.get("segment", "")) for item in (one, two))
    time_a, time_b = (normalize(item.facts.get("incident_time", "")) for item in (one, two))
    score = cosine(concept_vector(one.description, category.keywords), concept_vector(two.description, category.keywords))
    hours = abs((one.created - two.created).total_seconds()) / 3600
    return {
        "semantic_similarity": round(score, 3),
        "same_category": one.category == two.category,
        "same_taluka": one.region == two.region and normalize(one.location) == normalize(two.location),
        "same_landmark": bool(anchor_a and anchor_a == anchor_b),
        "same_asset": bool(asset_a and asset_a == asset_b),
        "location_conflict": bool(segment_a and segment_b and segment_a != segment_b) or
                             bool(asset_a and asset_b and asset_a != asset_b),
        "time_conflict": bool(time_a and time_b and time_a != time_b),
        "report_hours_apart": round(hours, 2),
    }


def incident_match(features, active=True):
    return (features["same_category"] and features["same_taluka"] and not features["location_conflict"] and
            (features["same_landmark"] or features["same_asset"]) and not features["time_conflict"]
            and features["semantic_similarity"] >= 0.36 and (not active or features["report_hours_apart"] <= 48))


def new_incident(db, case, previous=None):
    incident = Incident(org=case.org, category=case.category, location=case.location,
                        anchor=normalize(case.facts.get("anchor", "")), previous=previous)
    db.add(incident)
    db.flush()
    return incident.id


def analyze_case(db, case, category, settings, correlation):
    if not category or case.sensitive or case.hide_identity or not case.department:
        return
    history, model = retrieve(db, category, case, settings)
    audit(db, case, SYSTEM, "HISTORICAL_RETRIEVAL", correlation, model=model,
          reason="Retrieved similar historical records." if history else "No relevant historical evidence.",
          history=history)
    if case.status != "ASSIGNED":
        return
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
                   {"scope": f"{case.org}:{category.id}:{case.region or case.location}"})
    candidates = db.scalars(select(Grievance).where(
        Grievance.org == case.org, Grievance.department == case.department,
        Grievance.category == case.category, Grievance.location == case.location, Grievance.region == case.region,
        Grievance.id != case.id, Grievance.incident.is_not(None),
        Grievance.sensitive.is_(False), Grievance.hide_identity.is_(False),
        Grievance.created >= case.created - timedelta(days=90),
    ).order_by(Grievance.created.desc()).limit(120))
    active, recurrent = [], []
    for candidate in candidates:
        facts = duplicate_features(category, case, candidate)
        if candidate.status != "CLOSED" and incident_match(facts):
            active.append((candidate, facts))
        elif candidate.status == "CLOSED" and incident_match(facts, active=False):
            recurrent.append((candidate, facts))
    if active:
        candidate, facts = max(active, key=lambda item: item[1]["semantic_similarity"])
        case.incident = candidate.incident
        audit(db, case, SYSTEM, "INCIDENT_LINKED", correlation, model="multifactor-incident-v1",
              reason="A recent active case passed the category, landmark or asset, time, and similarity checks.",
              match=facts, incident=case.incident)
    else:
        case.incident = new_incident(db, case, recurrent[0][0].incident if recurrent else None)
        audit(db, case, SYSTEM, "INCIDENT_CREATED", correlation, model="multifactor-incident-v1",
              reason="Potential recurrence linked to prior incident." if recurrent else "No active case met the shared incident criteria.",
              match=recurrent[0][1] if recurrent else None, incident=case.incident)
