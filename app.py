"""Streamlit UI only. All logic lives in pipeline.py and rules.py.

Pipeline runs only on button click. Result is kept in st.session_state so it
survives reruns triggered by other widgets (e.g. opening the expander).

The demo-preset selector lives OUTSIDE the form and writes into the form
widgets' own session_state keys via on_change. (Streamlit gotcha: a widget's
`value=` argument is only honored on its first render; after that the widget
owns its state via its `key`, so presets must be applied through session_state
+ on_change, not by recomputing `value=` on every rerun.)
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
st.title("Seattle Permit Check")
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

DEMO_PRESETS = {
    "Fence, 6 ft, not critical area (expect: usually no permit)": ("fence", "6 ft", "no", "no"),
    "Deck, 30 in above ground (expect: permit needed)": ("deck", "30 in above ground", "no", "no"),
    "Fence, 6 ft, area unknown (expect: check with the city)": ("fence", "6 ft", "not sure", "no"),
    "Deck, 12 in, on a roof (elevated placement overrides size)": ("deck", "12 in", "no", "yes"),
    "Build a helipad (expect: check, no invented claim)": ("helipad", "n/a", "no", "no"),
}

if "result" not in st.session_state:
    st.session_state.result = None
if "field_project" not in st.session_state:
    st.session_state.field_project = "fence"
    st.session_state.field_size = ""
    st.session_state.field_area = "no"
    st.session_state.field_elevated = "no"


def _apply_preset() -> None:
    choice = st.session_state.preset_choice
    if choice != "(custom)":
        p, s, a, e = DEMO_PRESETS[choice]
        st.session_state.field_project = p
        st.session_state.field_size = s
        st.session_state.field_area = a
        st.session_state.field_elevated = e


st.selectbox(
    "One-click demo input", ["(custom)"] + list(DEMO_PRESETS),
    key="preset_choice", on_change=_apply_preset,
)

with st.form("input_form"):
    project = st.text_input("Project type (fence or deck)", key="field_project")
    size = st.text_input("Size (feet or inches)", key="field_size")
    area_answer = st.selectbox(
        "In an environmentally critical or flood-prone area?",
        ["no", "yes", "not sure"], key="field_area",
    )
    elevated_answer = st.selectbox(
        "Is it on a roof, over a basement or other story, or on a retaining "
        "wall or bulkhead?",
        ["no", "yes", "not sure"], key="field_elevated",
    )
    submitted = st.form_submit_button("Check")

if submitted:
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

    cache_note = f" — cached ({result['cached_at']})" if result.get("origin") == "cached" and result.get("cached_at") else ""
    st.caption(f"{result['elapsed_s']:.1f}s total" + cache_note)

    color, icon, label = VERDICT_STYLE.get(card.verdict, ("gray", "❔", card.verdict))
    st.markdown(f"## {icon} :{color}[{label}]")
    st.write(card.next_action)
    if card.override_reason:
        st.caption(f"Code override: {card.override_reason}")

    verified = [v for v in card.claims if v.verified]
    if verified:
        st.subheader("Checks")
        for v in verified:
            date_label = f"{v.source.date} ({v.source.date_type})" if v.source and v.source.date else "undated"
            url = v.source.url if v.source else ""
            link = f"[{_descriptive_link_text(url)}]({url})" if url.startswith("https://") else (url or "(no source)")
            st.markdown(
                f"- **{v.claim.text}**\n"
                f"  > “{v.claim.quote}”\n"
                f"  Source: {link} · {date_label} · {v.source.mode if v.source else ''}"
            )
            if v.source and _is_stale(v.source.date):
                st.warning(f"This source is dated more than {STALE_YEARS} years ago — information may be outdated.")
    else:
        st.info("No verified claim survived. Showing the code's refusal verdict above.")

    with st.expander("Queries and raw results"):
        st.write(result.get("queries", []))
        for s in result.get("sources", []):
            link = f"[{_descriptive_link_text(s.url)}]({s.url})" if s.url.startswith("https://") else s.url
            st.markdown(f"**{s.id}** {link} — {s.mode}, {s.date_type}")

    st.caption("Decision support only. Confirm with SDCI.")

st.divider()
st.caption("Built for Seattle Build Day, track: City Hall Decoded.")
