"""Pure verdict logic for Seattle Permit Check. No network, no I/O.

BRIEFING.md's "Rules in code" section controls, as sharpened by the owner's
Gate 2 instructions. Caution order: CHECK > NEEDED > NO PERMIT. Code may only
move a verdict toward more caution, never away from it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

NEEDED = "PERMIT NEEDED"
NO_PERMIT = "USUALLY NO PERMIT"
CHECK = "CHECK WITH THE CITY"

ALLOWED_VERDICTS = {NEEDED, NO_PERMIT, CHECK}
_CAUTION = {NO_PERMIT: 0, NEEDED: 1, CHECK: 2}

# Tavily's real extract() responses join chunks with this literal marker —
# confirmed live this session against www.seattle.gov/.../fences, not assumed.
_CHUNK_MARKER = re.compile(r"\s*\[\.\.\.\]\s*")

_MARKDOWN = re.compile(r"[*_`#>\[\]()]")
_WS = re.compile(r"\s+")
_CURLY = str.maketrans({
    "‘": "'", "’": "'",  # curly single quotes -> straight
    "“": '"', "”": '"',  # curly double quotes -> straight
})

EXEMPTION_PHRASES = ("don't need a permit", "do not need a permit", "not require a permit")


def _normalize(text: str) -> str:
    text = text.translate(_CURLY)
    text = _MARKDOWN.sub("", text)
    text = _WS.sub(" ", text)
    return text.strip().lower()


def chunks(text: str) -> list[str]:
    """Split source text on the real Tavily chunk marker ' [...] '."""
    return [c for c in _CHUNK_MARKER.split(text) if c.strip()]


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
    """Quote must be 6+ words, found verbatim (normalized) INSIDE ONE chunk
    of the cited source — never spanning a chunk-marker boundary."""
    source = sources.get(claim.source_id)
    if source is None:
        return VerifiedClaim(claim, False, None)
    words = claim.quote.split()
    if len(words) < 6:
        return VerifiedClaim(claim, False, source)
    normalized_quote = _normalize(claim.quote)
    for chunk in chunks(source.text):
        if normalized_quote in _normalize(chunk):
            return VerifiedClaim(claim, True, source)
    return VerifiedClaim(claim, False, source)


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

# (value, unit) where unit is "ft" or "in". None means unparseable.
_SIZE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(feet|foot|ft|'|inches|inch|in|\")", re.IGNORECASE
)
_UNIT_TO_FT = {"feet": "ft", "foot": "ft", "ft": "ft", "'": "ft",
               "inches": "in", "inch": "in", "in": "in", '"': "in"}

# Dimension pairs ("10 x 12 ft") and negative sizes ("-3 ft") are ambiguous,
# not a single linear size -> always unparseable, never guessed at.
_DIM_SEPARATOR = re.compile(r"\d\s*(?:x|×|by)\s*\d", re.IGNORECASE)
_NEGATIVE = re.compile(r"-\s*\d")


def parse_size(size: str) -> tuple[float, str] | None:
    """Parse a free-text size into (value, 'ft'|'in'). None if unparseable or
    ambiguous: no number+unit, more than one number+unit (e.g. "5 ft 6 in"),
    a dimension pair ("10 x 12 ft"), a negative value, or zero."""
    text = size or ""
    if _DIM_SEPARATOR.search(text) or _NEGATIVE.search(text):
        return None
    matches = _SIZE_RE.findall(text)
    if len(matches) != 1:
        return None
    value_str, unit_str = matches[0]
    try:
        value = float(value_str)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value, _UNIT_TO_FT[unit_str.lower()]


def _exceeds_size_threshold(project: str, size: str) -> bool:
    """fence > 6 ft, deck >= 18 in, or an unparseable size -> treat as exceeding."""
    parsed = parse_size(size)
    if parsed is None:
        return True
    value, unit = parsed
    if project == "fence":
        feet = value if unit == "ft" else value / 12.0
        return feet > 6
    if project == "deck":
        inches = value if unit == "in" else value * 12.0
        return inches >= 18
    return True  # unknown project type: treat as exceeding, caution wins


def decide(
    proposal: Proposal,
    sources: dict[str, Source],
    area_answer: str,
    project: str,
    size: str,
    elevated_answer: str,
) -> Card:
    """Apply the rules in order. Never less cautious than the model's proposal."""
    # A model verdict outside the allowed list is treated as the most cautious
    # value immediately, before anything else runs.
    raw_verdict = proposal.verdict if proposal.verdict in ALLOWED_VERDICTS else CHECK
    invalid_verdict = raw_verdict != proposal.verdict

    verified = verify_claims(proposal.claims, sources)
    surviving = [v for v in verified if v.verified]
    top_dropped = bool(verified) and not verified[0].verified

    # Rule 2: no surviving claims, top claim dropped, or unsupported project type -> CHECK
    if not surviving or top_dropped or not proposal.project_type_supported:
        return Card(CHECK, _FALLBACK_NEXT_ACTION, verified, "insufficient evidence")

    verdict = raw_verdict
    override_reason = "invalid model verdict" if invalid_verdict else None

    # Rule (size threshold): fence > 6 ft, deck >= 18 in, or unparseable size -> CHECK
    if verdict == NO_PERMIT and _exceeds_size_threshold(project, size):
        verdict = CHECK
        override_reason = "size exceeds the no-permit threshold, or size could not be parsed"

    # Rule 3 (area): area answer "yes" or "not sure" forces USUALLY NO PERMIT -> CHECK
    if verdict == NO_PERMIT and area_answer in ("yes", "not sure"):
        verdict = CHECK
        override_reason = "environmentally critical / flood-prone area answer requires a city check"

    # Rule 3b (elevated): on a roof, over a basement/other story, or on a
    # retaining wall or bulkhead -- "yes" or "not sure" forces a city check.
    if verdict == NO_PERMIT and elevated_answer in ("yes", "not sure"):
        verdict = CHECK
        override_reason = "roof, over-story, or retaining wall / bulkhead placement requires a city check"

    # Rule 3 (exemption): the TOP surviving claim must carry the exemption, from a
    # seattle.gov source that names the project, with a quote containing one of the
    # required exemption phrases.
    if verdict == NO_PERMIT:
        top = surviving[0]
        quote_norm = _normalize(top.claim.quote)
        host_ok = bool(top.source) and top.source.host in ("seattle.gov", "www.seattle.gov")
        names_project = bool(top.source) and project.lower() in _normalize(top.source.text)
        has_phrase = any(p in quote_norm for p in EXEMPTION_PHRASES)
        if not (top.claim.states_exemption and host_ok and names_project and has_phrase):
            verdict = CHECK
            override_reason = "top claim does not carry a qualifying exemption quote from an official source naming the project"

    # Rule 4: final guard — never move away from caution relative to the proposal.
    if _CAUTION[verdict] < _CAUTION[raw_verdict]:
        verdict = raw_verdict

    next_action = _FALLBACK_NEXT_ACTION if (override_reason or verdict == CHECK) else proposal.next_action
    return Card(verdict, next_action, verified, override_reason)
