"""Streamlit UI only. All logic lives in pipeline.py and rules.py.

Answers four questions in order: Can I build it? Why? How do I know?
What now? Everything else (all claims, raw queries, timing) is tucked
into a collapsed "How we checked" panel.

No st.form: on_change for clear-on-edit and on_click for the example
buttons both require plain widgets -- Streamlit does not fire on_change
for widgets inside a form. Example buttons set fields AND trigger the
pipeline run from their on_click callback so the result appears on the
same click, not a second one.
"""
import time
from datetime import datetime, timezone

import streamlit as st
from dateutil import parser as dateparser
from dotenv import load_dotenv

from pipeline import Request, run
from rules import CHECK, NEEDED, NO_PERMIT

load_dotenv()

STALE_YEARS = 2
FENCE_PERMIT_PREP_URL = "https://seattle.gov/sdci/permits/common-projects/fences"


def _is_stale(date_str: str | None) -> bool:
    if not date_str:
        return False
    try:
        parsed = dateparser.parse(date_str)
    except (ValueError, OverflowError):
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    age_days = (datetime.now(timezone.utc) - parsed).days
    return age_days > STALE_YEARS * 365

st.set_page_config(page_title="Seattle Permit Check", page_icon="\U0001F3D7️")
st.title("Can I build it without a permit?")
st.caption("Does my fence or deck need a permit? Checked against seattle.gov.")

VERDICT_STYLE = {
    NO_PERMIT: ("green", "✅", "Usually no permit"),
    NEEDED: ("red", "⛔", "Permit needed"),
    CHECK: ("orange", "⚠️", "Check with the city"),
}


def _descriptive_link_text(url: str) -> str:
    """Short, descriptive link text instead of a raw URL (screen readers read
    a raw URL character by character)."""
    path = url.split("seattle.gov", 1)[-1].strip("/")
    last_segment = path.rsplit("/", 1)[-1] or "page"
    words = last_segment.replace("-", " ").replace("_", " ")
    return f"seattle.gov: {words}" if words else "seattle.gov"


def _plain_reason(card) -> str:
    """One plain sentence naming the deciding reason. Every case returns a
    sentence -- including a clean pass with no override."""
    reason = (card.override_reason or "").lower()
    if not reason:
        if card.verdict == NO_PERMIT:
            return "Based on the city's rule, this doesn't need a permit."
        if card.verdict == NEEDED:
            return "Based on the city's rule, this needs a permit."
        return "We couldn't confirm this from the city's pages."
    if "size" in reason:
        return "The size you entered decided this."
    if "area" in reason or "critical" in reason:
        return "Your area answer decided this."
    if "roof" in reason or "retaining wall" in reason:
        return "Where it's built decided this."
    if "exemption" in reason:
        return "The city's page didn't clearly say this project is exempt."
    return "We couldn't confirm this from the city's pages."


EXAMPLES = {
    "6 ft fence": ("fence", "6 ft", "no", "no"),
    "30 in deck": ("deck", "30 in above ground", "no", "no"),
    "Not sure about my lot": ("fence", "6 ft", "not sure", "no"),
}

if "field_project" not in st.session_state:
    st.session_state.field_project = "fence"
    st.session_state.field_size = ""
    st.session_state.field_area = "no"
    st.session_state.field_elevated = "no"
if "result" not in st.session_state:
    st.session_state.result = None


def _clear_result() -> None:
    st.session_state.result = None


def _apply_example(name: str) -> None:
    p, s, a, e = EXAMPLES[name]
    st.session_state.field_project = p
    st.session_state.field_size = s
    st.session_state.field_area = a
    st.session_state.field_elevated = e
    st.session_state.result = None
    st.session_state.trigger_run = True


st.write("Try an example:")
cols = st.columns(3)
for col, name in zip(cols, EXAMPLES):
    col.button(name, key=f"ex_{name}", on_click=_apply_example, args=(name,))

project = st.text_input(
    "Project type (fence or deck)", key="field_project", on_change=_clear_result
)
size = st.text_input(
    "Size (feet or inches)", key="field_size", on_change=_clear_result
)
area_answer = st.selectbox(
    "In an environmentally critical or flood-prone area?",
    ["no", "yes", "not sure"], key="field_area", on_change=_clear_result,
)
elevated_answer = st.selectbox(
    "Is it on a roof, over a basement or other story, or on a retaining "
    "wall or bulkhead?",
    ["no", "yes", "not sure"], key="field_elevated", on_change=_clear_result,
)
submitted = st.button("Check")

if submitted or st.session_state.pop("trigger_run", False):
    req = Request(
        project=project.strip(), size=size.strip(),
        area_answer=area_answer, elevated_answer=elevated_answer,
    )
    stage = st.empty()
    stage.write("Stage: searching seattle.gov...")
    start = time.time()
    result = run(req)
    result["elapsed_s"] = time.time() - start
    stage.empty()
    st.session_state.result = result

result = st.session_state.result
if result is not None:
    card = result["card"]
    color, icon, label = VERDICT_STYLE.get(card.verdict, ("gray", "❔", card.verdict))
    verified = [v for v in card.claims if v.verified]
    top = verified[0] if verified else None

    with st.container(border=True):
        st.markdown(f"## {icon} :{color}[{label}]")
        st.write(_plain_reason(card))

    st.subheader("How do I know?")
    if top is not None:
        date_label = (
            f"{top.source.date} ({top.source.date_type})"
            if top.source and top.source.date else "undated"
        )
        origin_label = " — cached result" if result.get("origin") == "cached" else ""
        mode_label = (
            " — snippet only, not the full page"
            if top.source and top.source.mode == "snippet" else ""
        )
        st.markdown(f"> “{top.claim.quote}”")
        if top.source and top.source.url.startswith("https://"):
            st.markdown(f"[Read the city's rule]({top.source.url})")
        st.caption(f"{date_label}{mode_label}{origin_label}")
        if top.source and _is_stale(top.source.date):
            st.warning(
                f"This source is dated more than {STALE_YEARS} years ago — "
                "information may be outdated."
            )
    else:
        st.write("No city source could be verified for this answer.")

    st.subheader("What now?")
    unsupported = card.override_reason == "unsupported project type"
    next_action = (
        "Confirm with SDCI before you start."
        if card.override_reason and not unsupported else card.next_action
    )
    st.write(next_action)
    if project.strip().lower() == "fence" and card.verdict in (NEEDED, CHECK):
        st.markdown(
            "If you need a permit, prepare: application, scaled plans, site "
            "plan, section and detail drawings. "
            f"[See the fence permit page]({FENCE_PERMIT_PREP_URL})."
        )

    with st.expander("How we checked"):
        cache_note = (
            f" — cached ({result['cached_at']})"
            if result.get("origin") == "cached" and result.get("cached_at") else ""
        )
        st.caption(f"{result['elapsed_s']:.1f}s total" + cache_note)
        if verified:
            for v in verified:
                date_label = (
                    f"{v.source.date} ({v.source.date_type})"
                    if v.source and v.source.date else "undated"
                )
                url = v.source.url if v.source else ""
                link = (
                    f"[{_descriptive_link_text(url)}]({url})"
                    if url.startswith("https://") else (url or "(no source)")
                )
                st.markdown(
                    f"- **{v.claim.text}**\n"
                    f"  > “{v.claim.quote}”\n"
                    f"  Source: {link} · {date_label} · {v.source.mode if v.source else ''}"
                )
        elif unsupported:
            st.info("This tool doesn't check this project type yet.")
        else:
            st.info("No verified claim survived. Showing the code's refusal verdict above.")
        if unsupported:
            st.write("No search was needed — this tool only covers fences and decks.")
        else:
            st.write("Queries:")
            st.write(result.get("queries", []))
        for s in result.get("sources", []):
            link = (
                f"[{_descriptive_link_text(s.url)}]({s.url})"
                if s.url.startswith("https://") else s.url
            )
            st.markdown(f"**{s.id}** {link} — {s.mode}, {s.date_type}")

st.divider()
st.caption("Decision support only. Confirm with SDCI.")
st.caption("Built for Seattle Build Day, track: City Hall Decoded.")
