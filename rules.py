"""Pure verdict logic for Seattle Permit Check. No network, no I/O.

BRIEFING.md section "Rules in code" controls. Caution order: CHECK > NEEDED > NO PERMIT.
Code may only move a verdict toward more caution, never away from it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

NEEDED = "PERMIT NEEDED"
NO_PERMIT = "USUALLY NO PERMIT"
CHECK = "CHECK WITH THE CITY"

_CAUTION = {NO_PERMIT: 0, NEEDED: 1, CHECK: 2}

_MARKDOWN = re.compile(r"[*_`#>\[\]()]")
_WS = re.compile(r"\s+")


def _normalize(text: str) -> str:
    text = _MARKDOWN.sub("", text)
    text = _WS.sub(" ", text)
    return text.strip().lower()


@dataclass
class Source:
    id: str
    url: str
    host: str
    text: str
    mode: str  # "extract" | "snippet"
    date: str | None
    date_type: str  # "revision" | "published" | "undated"


@dataclass
class Claim:
    text: str
    source_id: str
    quote: str
    states_exemption: bool  # the quote itself says this project type is exempt


@dataclass
class VerifiedClaim:
    claim: Claim
    verified: bool
    source: Source | None


def verify_quote(claim: Claim, sources: dict[str, Source]) -> VerifiedClaim:
    """Rule 1: quote must be 6+ words, found verbatim (normalized) in the cited source."""
    source = sources.get(claim.source_id)
    if source is None:
        return VerifiedClaim(claim, False, None)
    words = claim.quote.split()
    if len(words) < 6:
        return VerifiedClaim(claim, False, source)
    if _normalize(claim.quote) not in _normalize(source.text):
        return VerifiedClaim(claim, False, source)
    return VerifiedClaim(claim, True, source)


def verify_claims(claims: list[Claim], sources: dict[str, Source]) -> list[VerifiedClaim]:
    return [verify_quote(c, sources) for c in claims]


@dataclass
class Proposal:
    verdict: str
    claims: list[Claim]
    next_action: str
    project_type_supported: bool  # Claude judged the input project type as in scope


@dataclass
class Card:
    verdict: str
    next_action: str
    claims: list[VerifiedClaim]
    override_reason: str | None


_FALLBACK_NEXT_ACTION = (
    "Call Seattle SDCI or use their online permit lookup before starting work."
)


def decide(proposal: Proposal, sources: dict[str, Source], area_answer: str) -> Card:
    """Apply the 4 rules in BRIEFING.md, in order. Never less cautious than proposed."""
    verified = verify_claims(proposal.claims, sources)
    surviving = [v for v in verified if v.verified]
    top_dropped = bool(verified) and not verified[0].verified

    # Rule 2: no surviving claims, top claim dropped, or unsupported project type -> CHECK
    if not surviving or top_dropped or not proposal.project_type_supported:
        return Card(CHECK, _FALLBACK_NEXT_ACTION, verified, "insufficient evidence")

    verdict = proposal.verdict
    override_reason = None

    # Rule 3: area answer "yes" or "not sure" forces USUALLY NO PERMIT -> CHECK
    if verdict == NO_PERMIT and area_answer in ("yes", "not sure"):
        verdict = CHECK
        override_reason = "environmentally critical / flood-prone area answer requires a city check"

    # Rule 4: USUALLY NO PERMIT needs a verified quote stating the exemption
    if verdict == NO_PERMIT:
        has_exemption_quote = any(v.verified and v.claim.states_exemption for v in surviving)
        if not has_exemption_quote:
            verdict = CHECK
            override_reason = "no verified quote states an exemption for this project type"

    # Final guard: never move away from caution relative to the proposal.
    if _CAUTION[verdict] < _CAUTION[proposal.verdict]:
        verdict = proposal.verdict

    next_action = _FALLBACK_NEXT_ACTION if (override_reason or verdict == CHECK) else proposal.next_action
    return Card(verdict, next_action, verified, override_reason)
