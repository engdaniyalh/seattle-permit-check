"""Fixture save/replay for Seattle Permit Check.

On a Tavily or Claude failure, pipeline.py replays a saved run with an
identical input FROM TODAY, labeled "cached" with its original saved time.
Error cards (the refusal produced BY a failure) are never saved -- only a
successful live run is written here.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from rules import Card, Claim, Source, VerifiedClaim

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _key(project: str, size: str, area_answer: str, elevated_answer: str) -> str:
    normalized = (
        f"{project.strip().lower()}|{size.strip().lower()}|"
        f"{area_answer.strip().lower()}|{elevated_answer.strip().lower()}"
    )
    return hashlib.sha256(normalized.encode()).hexdigest()


def save(
    project: str, size: str, area_answer: str, elevated_answer: str,
    card: Card, sources: list[Source], queries: list[str],
) -> None:
    FIXTURES_DIR.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    payload = {
        "request": {
            "project": project, "size": size,
            "area_answer": area_answer, "elevated_answer": elevated_answer,
        },
        "card": asdict(card),
        "sources": [asdict(s) for s in sources],
        "queries": queries,
        "saved_at": now.isoformat(),
        "saved_date": now.date().isoformat(),
    }
    path = FIXTURES_DIR / f"{_key(project, size, area_answer, elevated_answer)}.json"
    path.write_text(json.dumps(payload, indent=2))


def load_if_today(project: str, size: str, area_answer: str, elevated_answer: str) -> dict | None:
    """Replay a saved run only if it was saved on today's date (UTC)."""
    path = FIXTURES_DIR / f"{_key(project, size, area_answer, elevated_answer)}.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text())
    today = datetime.now(timezone.utc).date().isoformat()
    if payload.get("saved_date") != today:
        return None

    sources = [Source(**s) for s in payload["sources"]]
    claims = [
        VerifiedClaim(
            claim=Claim(**vc["claim"]),
            verified=vc["verified"],
            source=Source(**vc["source"]) if vc["source"] else None,
        )
        for vc in payload["card"]["claims"]
    ]
    card = Card(
        verdict=payload["card"]["verdict"],
        next_action=payload["card"]["next_action"],
        claims=claims,
        override_reason=payload["card"]["override_reason"],
    )
    return {
        "card": card,
        "sources": sources,
        "origin": "cached",
        "queries": payload.get("queries", []),
        "cached_at": payload["saved_at"],
    }
