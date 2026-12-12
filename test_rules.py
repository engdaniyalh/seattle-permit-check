"""Tests for rules.py. No network. Run: uv run pytest test_rules.py -q"""
from rules import CHECK, NEEDED, NO_PERMIT, Claim, Proposal, Source, decide, parse_size

# Two real chunks as Tavily actually returns them (captured live this session,
# literal " [...] " marker), including the real curly apostrophes.
CHUNK_1 = (
    "You don’t need a permit if you’re building a fence with a total "
    "height of 8 feet high or less that doesn’t have masonry or concrete "
    "elements over 6 feet. You will need a construction permit if the fence "
    "will be located in a flood-prone area."
)
CHUNK_2 = (
    "In neighborhood residential and multifamily zones, our zoning code "
    "limits your fence height to 6 feet, with an additional 2 feet of "
    "architectural features such as arbors or trellises."
)
SRC = Source(
    id="S1",
    url="https://www.seattle.gov/construction-and-inspections/permits/common-projects/fences",
    host="www.seattle.gov",
    text=f"{CHUNK_1} [...] {CHUNK_2}",
    mode="extract",
    date=None,
    date_type="undated",
)
SOURCES = {"S1": SRC}
EXEMPTION_QUOTE = "You don’t need a permit if you’re building a fence with a total height of 8 feet high or less"

DECK_EXEMPTION_QUOTE = "You don’t need a permit if your deck is less than 18 inches above grade"
DECK_SRC = Source(
    id="S1",
    url="https://www.seattle.gov/construction-and-inspections/permits/common-projects/decks",
    host="www.seattle.gov",
    text=f"{DECK_EXEMPTION_QUOTE}. [...] {CHUNK_2}",
    mode="extract",
    date=None,
    date_type="undated",
)
DECK_SOURCES = {"S1": DECK_SRC}


def _proposal(verdict, quote, states_exemption=True, supported=True):
    return Proposal(
        verdict=verdict,
        claims=[Claim(text="fence under 6 ft is exempt", source_id="S1",
                       quote=quote, states_exemption=states_exemption)],
        next_action="Start your fence; keep a photo of the finished height.",
        project_type_supported=supported,
    )


def _decide(proposal, area_answer="no", project="fence", size="6 ft", sources=None, elevated_answer="no"):
    return decide(proposal, sources or SOURCES, area_answer, project, size, elevated_answer)


# --- quote verification -----------------------------------------------------

def test_quote_altered_by_one_word_is_dropped():
    bad = EXEMPTION_QUOTE.replace("8 feet", "7 feet")
    card = _decide(_proposal(NO_PERMIT, bad))
    assert card.verdict == CHECK
    assert card.claims[0].verified is False


def test_quote_too_short_is_dropped():
    card = _decide(_proposal(NO_PERMIT, "You don't need a permit"))
    assert card.verdict == CHECK


def test_quote_cited_to_wrong_source_is_dropped():
    p = _proposal(NO_PERMIT, EXEMPTION_QUOTE)
    p.claims[0].source_id = "S9"
    card = _decide(p)
    assert card.verdict == CHECK
    assert card.claims[0].verified is False


def test_quote_spanning_chunk_marker_is_not_verified():
    """A quote that only exists if you concatenate across the ' [...] ' chunk
    boundary must NOT verify — chunks are checked individually."""
    spanning = "elements over 6 feet. You will need a construction permit if the fence will be located in a flood-prone area. In neighborhood residential"
    card = _decide(_proposal(NO_PERMIT, spanning))
    assert card.verdict == CHECK
    assert card.claims[0].verified is False


def test_curly_apostrophe_in_model_quote_matches_straight_source():
    """Model quotes the curly apostrophe exactly as the source has it — must verify."""
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE))
    assert card.claims[0].verified is True


def test_straight_apostrophe_in_model_quote_still_matches_curly_source():
    straight_quote = EXEMPTION_QUOTE.replace("’", "'")
    card = _decide(_proposal(NO_PERMIT, straight_quote))
    assert card.claims[0].verified is True


# --- no-claims / unsupported -------------------------------------------------

def test_no_claims_escalates_to_check():
    p = Proposal(verdict=NO_PERMIT, claims=[], next_action="x", project_type_supported=True)
    card = _decide(p)
    assert card.verdict == CHECK
    assert card.override_reason == "insufficient evidence"


def test_unsupported_project_type_escalates_to_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE, supported=False))
    assert card.verdict == CHECK


def test_helipad_like_nonsense_refuses():
    p = Proposal(verdict=NO_PERMIT, claims=[], next_action="", project_type_supported=False)
    card = _decide(p)
    assert card.verdict == CHECK
    assert card.claims == []


# --- size threshold -----------------------------------------------------

def test_fence_10ft_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="10 ft")
    assert card.verdict == CHECK
    assert "size" in card.override_reason


def test_fence_exactly_6ft_passes_size_gate():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="6 ft")
    assert card.verdict == NO_PERMIT


def test_deck_18in_forces_check():
    p = _proposal(NO_PERMIT, DECK_EXEMPTION_QUOTE)
    card = _decide(p, project="deck", size="18 in", sources=DECK_SOURCES)
    assert card.verdict == CHECK


def test_deck_under_18in_passes_size_gate():
    p = _proposal(NO_PERMIT, DECK_EXEMPTION_QUOTE)
    card = _decide(p, project="deck", size="17 in", sources=DECK_SOURCES)
    assert card.verdict == NO_PERMIT


def test_unparseable_size_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="pretty big")
    assert card.verdict == CHECK
    assert "size" in card.override_reason


# --- ambiguous size strings (parse_size and decide) --------------------------

def test_parse_size_zero_is_none():
    assert parse_size("0") is None


def test_parse_size_negative_is_none():
    assert parse_size("-3 ft") is None


def test_parse_size_compound_feet_and_inches_is_none():
    assert parse_size("5 ft 6 in") is None


def test_parse_size_dimension_pair_is_none():
    assert parse_size("10 x 12 ft") is None


def test_size_zero_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="0")
    assert card.verdict == CHECK


def test_size_negative_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="-3 ft")
    assert card.verdict == CHECK


def test_size_compound_feet_and_inches_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="5 ft 6 in")
    assert card.verdict == CHECK


def test_size_dimension_pair_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), size="10 x 12 ft")
    assert card.verdict == CHECK


# --- area answer -----------------------------------------------------

def test_area_yes_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), area_answer="yes")
    assert card.verdict == CHECK
    assert "area" in card.override_reason


def test_area_not_sure_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), area_answer="not sure")
    assert card.verdict == CHECK


# --- elevated answer (roof / over-story / retaining wall or bulkhead) -------

def test_elevated_yes_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), elevated_answer="yes")
    assert card.verdict == CHECK
    assert "roof" in card.override_reason or "retaining wall" in card.override_reason


def test_elevated_not_sure_forces_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), elevated_answer="not sure")
    assert card.verdict == CHECK


def test_deck_12in_on_a_roof_forces_check():
    """A 12 in deck is under the 18 in size threshold and would otherwise pass,
    but being on a roof must still force CHECK WITH THE CITY."""
    p = _proposal(NO_PERMIT, DECK_EXEMPTION_QUOTE)
    card = _decide(p, project="deck", size="12 in", sources=DECK_SOURCES, elevated_answer="yes")
    assert card.verdict == CHECK


def test_elevated_no_does_not_force_check():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), elevated_answer="no")
    assert card.verdict == NO_PERMIT


# --- top-claim exemption rule -----------------------------------------------------

def test_no_permit_requires_exemption_phrase_in_quote():
    """Verified quote, states_exemption True, but no required phrase -> CHECK."""
    quote = "You will need a construction permit if the fence will be located in a flood-prone area"
    card = _decide(_proposal(NO_PERMIT, quote, states_exemption=True))
    assert card.verdict == CHECK
    assert "exemption" in card.override_reason


def test_no_permit_requires_states_exemption_true():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE, states_exemption=False))
    assert card.verdict == CHECK


def test_no_permit_requires_source_naming_the_project():
    """Source text doesn't mention 'deck' even though the quote verifies and
    carries an exemption phrase -- must still fail because it doesn't name
    the project being asked about."""
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE), project="deck", size="12 in")
    assert card.verdict == CHECK
    assert "exemption" in card.override_reason


def test_clean_no_permit_path_all_gate2_requirements_met():
    card = _decide(_proposal(NO_PERMIT, EXEMPTION_QUOTE))
    assert card.verdict == NO_PERMIT
    assert card.override_reason is None


# --- verdict validity + caution guard -----------------------------------------------------

def test_permit_needed_passes_through_with_verified_quote():
    quote = "You will need a construction permit if the fence will be located in a flood-prone area"
    p = _proposal(NEEDED, quote, states_exemption=False)
    card = _decide(p)
    assert card.verdict == NEEDED


def test_invalid_model_verdict_becomes_check():
    p = _proposal("MAYBE_OK", EXEMPTION_QUOTE)
    card = _decide(p)
    assert card.verdict == CHECK
    assert card.override_reason == "invalid model verdict"


def test_never_less_cautious_than_proposal():
    card = _decide(_proposal(CHECK, EXEMPTION_QUOTE))
    assert card.verdict == CHECK
