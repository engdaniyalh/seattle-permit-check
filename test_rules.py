"""Tests for rules.py. No network. Run: uv run pytest test_rules.py -q"""
from rules import CHECK, NEEDED, NO_PERMIT, Claim, Proposal, Source, decide

SRC = Source(
    id="S1",
    url="https://seattle.gov/sdci/permits/fences",
    host="seattle.gov",
    text=(
        "Fences up to six feet in height are generally exempt from a permit "
        "in most residential zones. Fences over eight feet require a permit."
    ),
    mode="extract",
    date="2026-03-01",
    date_type="published",
)
SOURCES = {"S1": SRC}


def _proposal(verdict, quote, states_exemption=True, supported=True):
    return Proposal(
        verdict=verdict,
        claims=[Claim(text="fence under 6 ft is exempt", source_id="S1",
                       quote=quote, states_exemption=states_exemption)],
        next_action="Start your fence; keep a photo of the finished height.",
        project_type_supported=supported,
    )


def test_quote_altered_by_one_word_is_dropped():
    bad = "Fences up to seven feet in height are generally exempt from a permit"
    card = decide(_proposal(NO_PERMIT, bad), SOURCES, "no")
    assert card.verdict == CHECK
    assert card.claims[0].verified is False


def test_quote_too_short_is_dropped():
    card = decide(_proposal(NO_PERMIT, "Fences up to six feet"), SOURCES, "no")
    assert card.verdict == CHECK


def test_quote_cited_to_wrong_source_is_dropped():
    p = _proposal(NO_PERMIT, "Fences up to six feet in height are generally exempt from a permit")
    p.claims[0].source_id = "S9"
    card = decide(p, SOURCES, "no")
    assert card.verdict == CHECK
    assert card.claims[0].verified is False


def test_no_claims_escalates_to_check():
    p = Proposal(verdict=NO_PERMIT, claims=[], next_action="x", project_type_supported=True)
    card = decide(p, SOURCES, "no")
    assert card.verdict == CHECK
    assert card.override_reason == "insufficient evidence"


def test_unsupported_project_type_escalates_to_check():
    good = "Fences up to six feet in height are generally exempt from a permit"
    card = decide(_proposal(NO_PERMIT, good, supported=False), SOURCES, "no")
    assert card.verdict == CHECK


def test_area_yes_forces_check():
    good = "Fences up to six feet in height are generally exempt from a permit"
    card = decide(_proposal(NO_PERMIT, good), SOURCES, "yes")
    assert card.verdict == CHECK
    assert "area" in card.override_reason


def test_area_not_sure_forces_check():
    good = "Fences up to six feet in height are generally exempt from a permit"
    card = decide(_proposal(NO_PERMIT, good), SOURCES, "not sure")
    assert card.verdict == CHECK


def test_no_permit_requires_exemption_quote():
    good = "Fences over eight feet require a permit"  # verified, but doesn't state exemption
    card = decide(_proposal(NO_PERMIT, good, states_exemption=False), SOURCES, "no")
    assert card.verdict == CHECK
    assert "exemption" in card.override_reason


def test_clean_no_permit_path():
    good = "Fences up to six feet in height are generally exempt from a permit"
    card = decide(_proposal(NO_PERMIT, good), SOURCES, "no")
    assert card.verdict == NO_PERMIT
    assert card.override_reason is None


def test_permit_needed_passes_through_with_verified_quote():
    quote = "Fences over eight feet require a permit"
    p = _proposal(NEEDED, quote, states_exemption=False)
    card = decide(p, SOURCES, "no")
    assert card.verdict == NEEDED


def test_never_less_cautious_than_proposal():
    """Even a clean verified NO_PERMIT claim can't downgrade a proposal that was CHECK."""
    good = "Fences up to six feet in height are generally exempt from a permit"
    p = _proposal(CHECK, good)
    card = decide(p, SOURCES, "no")
    assert card.verdict == CHECK


def test_helipad_like_nonsense_has_no_claims_and_refuses():
    p = Proposal(verdict=NO_PERMIT, claims=[], next_action="", project_type_supported=False)
    card = decide(p, SOURCES, "no")
    assert card.verdict == CHECK
    assert card.claims == []
