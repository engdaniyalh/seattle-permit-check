# Architecture Overview

Seattle Permit Check: evidence-verified permit guidance for a Seattle homeowner or small
contractor. Structure follows the [architecture.md template](https://architecture.md/).

**Status:** Slice 1 built and proven against live APIs. Slice 2 (deck case, refusal case,
cache) not started. **Precedence:** `BRIEFING.md` controls the sprint (scope, clock, cut
rules, verdict rules). This file describes how the software is built, and lags the code —
update it when the code changes, not before. **[S]** = built this sprint. **[L]** = later,
not built. A claim in this file with no `[S]`/`[L]` marker is current and verified; see
Section 9 for exactly what "verified" means here.

**Design invariants**
1. The model proposes; code decides (`rules.decide`, `pipeline.py:200-229`).
2. Code may only move a verdict toward more caution, never away from it.
   Caution order: `CHECK WITH THE CITY` > `PERMIT NEEDED` > `USUALLY NO PERMIT`.
3. No claim is displayed without a verified quote and a source link.
4. Cached or snippet-only data is always labeled. **[L]** — cache labeling is not yet
   implemented; the current pipeline always returns `origin: "live"` (see Section 9, Gap 1).
5. The app never files a permit, submits anything to the city, or writes to a system of
   record. It is read-only guidance.

## 1. Project Structure

Actual layout, `ls`'d this session:

```
seattle-permit-check/
├── app.py            # [S] Streamlit UI only; no business logic — 91 lines
├── pipeline.py        # [S] search, rank, extract, Claude call, orchestration — 232 lines
├── rules.py            # [S] pure quote verification + verdict rules, no network — 121 lines
├── test_rules.py      # [S] 12 unit tests, no network — 108 lines, all passing
├── BRIEFING.md         # owner's controlling spec for this challenge
├── lock_sheet.md       # Min 0–20 lock decision and score (15/16)
├── README.md           # inherited from the starter repo, not yet rewritten for this app
├── LICENSE              # MIT, inherited from the Tavily starter repo this was cloned from
├── .env.example         # variable names only, no values
├── .env                 # TAVILY_API_KEY, ANTHROPIC_API_KEY — git-ignored, confirmed this session
├── .gitignore
├── pyproject.toml       # 4 runtime deps + pytest, trimmed from the starter's 9
└── uv.lock
```

**Not present yet (all `[L]` unless a later slice builds them):**
`retrieve.py`, `rank.py`, `verify.py` as separate modules — currently inlined in `pipeline.py`
and `rules.py` per the owner's own file list in `BRIEFING.md` ("Build in app.py, pipeline.py,
rules.py, test_rules.py only"). `fixtures/`, `cache.py`, `runlog.py`, `tests/test_pipeline.py`
— none exist. No `config.py` — constants (`ALLOWED_DOMAINS`, `SUPPORTED_PROJECTS`, `MODEL`)
live at the top of `pipeline.py`.

**Dependency rule:** `app.py` → `pipeline.run()` → `rules.decide()` (pure) and the two
external clients (`TavilyClient`, `Anthropic`). `rules.py` imports nothing from `pipeline.py`
or `app.py` — verified by inspection, not by an import-linter; no CI gate enforces this yet.

## 2. High-Level System Diagram

```
                    +---------------- laptop -----------------+
                    |                                          |
[Homeowner/       | [Streamlit UI] --> [pipeline.run()]        |
 contractor]       |  (app.py)             |                   |
  / judge          |                       |                   |
                    |     +-----------------+-----------+       |
                    |     |                 |           |       |
                    | [search/rank/   [Claude call]  [rules.decide|
                    |  extract]       (synthesize)     (pure)]  |
                    +------|-----------------|------------------+
                           |                 |
                     [Tavily API]      [Claude API]
                           |
                [seattle.gov pages only] (untrusted content, see Sec. 7)
```

**Request flow, as actually coded (`pipeline.run`, `pipeline.py:206-232`)**
```
Request(project, size, area_answer)
  -> if project not in {fence, deck}: CHECK immediately, no API calls        [S]
  -> SEARCH   3 angle queries, parallel, include_domains=["seattle.gov"]     [S]
  -> RANK     dedupe by URL, sort (official host, project named, score)     [S]
  -> EXTRACT  one call, top 3 URLs, 4.0s timeout, falls back to the search
              snippet on failure (labeled mode="snippet" per source)        [S]
  -> REASON   Claude, sources only, no tools, JSON contract, 1 retry        [S]
  -> VERIFY   quote normalized + substring match, 6-word minimum            [S]
  -> DECIDE   rules.py's 4 rules, in order, caution-only override           [S]
  -> CARD     returned to app.py for rendering                               [S]
```

**What is not yet true of this flow, stated plainly:**
- There is no SEARCH-failure or REASON-failure fallback to a cache — on any unhandled
  exception from Tavily or Anthropic, `pipeline.run()` currently raises and Streamlit shows
  its default error screen, not a refusal card. **Gap 2** (Section 9).
- "3 angles, parallel" was run once this session for the fence case and took 5.0s total
  end to end (search + extract + Claude). That is one measurement, not a distribution —
  see Section 9 before quoting it as a general latency figure.

## 3. Core Components

### 3.1. Frontend
**Name:** Permit Check UI [S]
**Description:** one Streamlit page. A form (project type, size, critical-area answer), a
demo-preset dropdown matching BRIEFING.md's 4 demo inputs, a verdict heading, a next-action
line, a table of verified checks (`Check | Quote | Source | Date (type) | Mode`), a raw
queries/sources expander, a fixed footer.
**Technologies:** Python 3.11+, Streamlit ≥1.40.
**Deployment:** local only, `streamlit run app.py`, no `--server.address` flag set yet so it
currently binds to all interfaces by Streamlit's default — **[L fix needed before any public
Wi-Fi demo]**: pass `--server.address localhost` or set it in `.streamlit/config.toml`.
**Verified this session:** file compiles and imports cleanly as part of the live pipeline
test; the Streamlit page itself has not been opened in a browser yet (checklist item C.8,
still pending).

### 3.2. Backend
These are functions in one process, not network services — same shape as the owner's
original Machine Verdict Card design.

#### 3.2.1. Pipeline [S]
`pipeline.run(Request) -> dict{card, sources, origin, queries}`. No separate stage-deadline
enforcement exists yet — `extract()` has a 4.0s Tavily-side `timeout`, but nothing bounds the
Claude call or the overall request. **Gap 3.**

#### 3.2.2. Retriever and ranker [S, inlined in pipeline.py]
- **Search:** `search_depth="basic"`, `auto_parameters=False`, `max_results=5`,
  `chunks_per_source=3`, `include_domains=["seattle.gov"]`, `include_published_date=True`,
  `include_usage=True`. Three angle queries run via `ThreadPoolExecutor(max_workers=3)`.
  **Verified this session:** `chunks_per_source` and `include_published_date` are not named
  parameters of `TavilyClient.search` in the installed SDK (0.8.5) — `preflight.py` found
  them passed through `**kwargs`. They did not raise an error in the live run, but their
  actual effect on the response has not been independently confirmed against Tavily's docs.
- **Rank:** `(official_host, project_named_in_text, tavily_score)` descending, by exact
  parsed hostname against `{"seattle.gov", "www.seattle.gov"}`.
- **Extract:** top 3 URLs, one call, `extract_depth="basic"`, `query="permit requirements"`,
  `chunks_per_source=3`, `timeout=4.0`. On any exception, falls back per-URL to the search
  result's own `content` snippet, with `mode="snippet"`.
- **Date:** a regex for "last updated / revised" text, else Tavily's `published_date`, else
  `None` + `date_type="undated"`. **Verified this session, live:** 1 of 3 sources returned a
  `published_date` ("Thu, 26 Mar 2020"); 2 of 3 were `undated`. No source has yet returned a
  text-embedded revision date — the regex path is untested against a real match.

#### 3.2.3. Synthesizer [S]
`claude-sonnet-5-5`, `max_tokens=4096`, no `tools` parameter (the model cannot call Tavily
or anything else — this is enforced by simply never passing a `tools` argument, not by a
guardrail that would catch a future regression). System prompt labels source text as data,
not instructions. One retry on invalid JSON or `stop_reason == "max_tokens"`, else the
pipeline falls through to a refusal-style card via `rules.decide`'s empty-claims path.
**Verified this session, live:** one real call returned `stop_reason="end_turn"`, valid JSON,
3 claims, in about 1s of the 5.0s total. This is not "structured output" via a JSON schema
parameter — it is prompt-instructed JSON parsed with a regex (`pipeline.py:_parse_response`).
The original `BRIEFING-AX5000-reference.md` spec called for real structured output; this
pipeline does not use it. **Gap 4** — worth fixing before Freeze if time allows, since a
regex-extracted JSON blob is a weaker contract than a schema-validated response.

#### 3.2.4. Verifier and rules engine [S]
Pure functions in `rules.py`, no network, 12 unit tests, all passing as of this session.
**Quote check:** strip markdown-ish characters (`*_\`#>[]()`), collapse whitespace, lowercase,
require the quote (6+ words) as a normalized substring of the cited source's full text.
**Verdict rules, in order, exactly as specified in `BRIEFING.md`:**
1. No surviving verified claim, the top claim dropped, or the project type unsupported →
   `CHECK WITH THE CITY`.
2. `USUALLY NO PERMIT` downgrades to `CHECK WITH THE CITY` if the critical-area answer is
   "yes" or "not sure".
3. `USUALLY NO PERMIT` downgrades to `CHECK WITH THE CITY` if no surviving claim has
   `states_exemption=True` — a boolean the model itself reports per claim, not independently
   verified by code. **This is a real gap, stated honestly:** the quote-verification proves
   the quote exists in the source; it does not prove the quote actually states an exemption.
   `states_exemption` is currently trusted from the model's own JSON output. **Gap 5.**
4. A final guard re-applies the caution ordering so no rule above can ever reduce caution
   relative to the model's original proposed verdict.

#### 3.2.5. Cache and run log — **[L], not built**
Section headers exist in `BRIEFING.md`'s gate table (11:55 "cached replay") but no
`fixtures/`, `cache.py`, or `runlog.py` exists in this repo yet. Every run is live. **Gap 1.**

### 3.3. Data contracts [S]
```python
Request  { project: str, size: str, area_answer: "yes"|"no"|"not sure" }
Source   { id, url, host, text, mode: "extract"|"snippet",
           date: str | None, date_type: "revision"|"published"|"undated" }
Claim    { text (<=200 chars, not enforced <=12 words as BRIEFING.md's word-count spec says —
           **Gap 6**, only a character cap is enforced in code today),
           source_id, quote, states_exemption: bool }
Proposal { verdict, claims: list[Claim], next_action, project_type_supported: bool }
Card     { verdict, next_action, claims: list[VerifiedClaim], override_reason: str | None }
```
`VerifiedClaim` adds `verified: bool` and the resolved `Source` object. There is no
`origin: "live"|"cached"` field threaded through `Card` itself yet — `origin` is only a
sibling key in the dict `pipeline.run()` returns, and it is hardcoded to `"live"` always.

## 4. Data Stores
**None.** No database, no fixture store, no run log. This is a stateless request/response
tool today. **[L]** a fixture store for cache replay (Section 3.2.5) is the only planned
addition, and only if Phase D of `checklist.md` gets to it before Freeze.

## 5. External Integrations / APIs
| Service | Purpose | Method | Failure handling today |
|---|---|---|---|
| Tavily | Search (3 calls) + extract (1 call) | `tavily-python` 0.8.5 over REST | Search: none — an exception propagates. Extract: caught, falls back to snippets. |
| Claude API | Evidence synthesis | `anthropic` 2.20.0 over REST | One retry on bad JSON/truncation; after that, falls through to a refusal-shaped card via `rules.decide`'s empty-claims path, **but this path has not been exercised live yet** — only the clean-success path has. |

**Verified this session, live:** ~4 Tavily credits and 1 Claude call were spent proving the
fence case end to end. No measurement yet of total credits per run across the deck, area
"not sure", or nonsense-input cases — those haven't been run live.

## 6. Deployment & Infrastructure
**Cloud provider:** none; runs on the laptop, same as the original Machine Verdict Card
design. **CI/CD:** none; no GitHub Actions workflow exists in this repo. **Monitoring:**
none — no run log, no metrics. **Demo resilience:** not yet in place — no saved fixture, no
recorded backup video, no hotspot test performed this session.

## 7. Security Considerations
**Authentication:** both API keys read from `.env` via `python-dotenv`; confirmed this
session to be `set` without ever displaying their values, and confirmed git-ignored
(`git check-ignore -v .env` and `git status --porcelain --ignored` both checked live).
**Authorization:** none; single local user, no login.
**Encryption:** TLS to both APIs by virtue of the SDKs' default base URLs; local files
(`.env`, the repo) are not encrypted by the app itself.

| Threat | Control | Status |
|---|---|---|
| Prompt injection from seattle.gov page text | System prompt labels source text as data; no `tools` passed to Claude, so it cannot act on an injected instruction even if it tried | [S], design-level only — no adversarial test has been run against it this session |
| Lookalike domain (e.g. a "seattle.gov.something.com") | `include_domains=["seattle.gov"]` restricts Tavily's search itself, plus an exact-hostname check in ranking | [S], verified live: all 3 returned sources this session were exactly `www.seattle.gov` |
| Key leakage | `.env` git-ignored, values never printed; `secret_scan.py` run twice this session, both times the only finding was `.env` itself (expected, not staged) | [S] |
| Script/markdown injection in the UI | Streamlit's `st.table`/`st.write` escape by default; no `unsafe_allow_html` used anywhere in `app.py` (confirmed by reading the file, not by a lint rule) | [S] |
| Unverified model claim shown as fact | Quote-existence check in `rules.py`, caution-only verdict rules | [S], with the known limit in Gap 5 above — existence of a quote is not the same as the quote supporting the claim |

A verified quote can still be irrelevant to the specific property or situation. The footer
says "Decision support only. Confirm with SDCI." — that line is the actual safety control
for this residual risk, not a technical one.

## 8. Development & Testing Environment
**Local setup, exactly as run this session:**
```
git clone --depth 1 https://github.com/lakshyaag-tavily/tavily-hackathon-starter.git seattle-permit-check
cd seattle-permit-check && git remote remove origin   # don't push to the starter's repo
uv sync
cp ../.env .env   # or: cp .env.example .env and fill in TAVILY_API_KEY, ANTHROPIC_API_KEY
uv run pytest test_rules.py -q
streamlit run app.py
```
**Testing:** `pytest`, 12 tests, all in `test_rules.py`, all pure (no network), all passing.
**No test exists yet for `pipeline.py` itself** — the only proof it works is the one live
run captured in Section 2 and `checklist.md` item C.6. There is no `tests/test_pipeline.py`
with replayed fixtures (that pattern exists in the original Machine Verdict Card
`ARCHITECTURE.md` as `[L]`, and this repo hasn't reached it either).
**Code quality:** no linter configured (`ruff` is listed as `[L]` in the original design,
not added here).

## 9. Honesty check — gaps and unverified claims, listed deliberately
This section exists because "production grade" is a claim this document must earn, not
assert. Every item below is something this app does **not** yet do, or has been checked
only once:

1. **No cache/replay.** `origin` is hardcoded `"live"`. BRIEFING.md's own gate at 11:55
   requires "cached replay" to exist — it does not yet.
2. **No refusal path proven live.** The nonsense-input case ("build a helipad") and the
   no-Tavily/no-Claude failure paths have been tested only in `pipeline.py`'s logic (the
   unsupported-project-type branch is straightforward code, not yet exercised end to end),
   not run live this session.
3. **No per-call timeout on the Claude request or the overall pipeline.** Only Tavily's
   extract call has a `timeout=4.0`.
4. **JSON-by-prompt, not schema-validated structured output.** Weaker contract than the
   original spec called for.
5. **`states_exemption` is model-reported, not code-verified.** The quote check proves the
   quote exists; it does not prove the quote means what the model claims it means.
6. **Claim word-count limit not enforced** (only a 200-character cap is).
7. **One live measurement, not a distribution.** 5.0 seconds, one run, one input (fence).
   BRIEFING.md's "worst of 5 run times, proposed limit 30s" has not been measured.
8. **Streamlit UI not opened in a browser yet.** `app.py` has not been smoke-tested
   (`checklist.md` item C.8).
9. **No CI, no linter, no commit yet in this repo** under the owner's ownership — `git log`
   still shows only the upstream starter's last commit; nothing has been committed here.
10. **Streamlit bind address not restricted to localhost** — a real gap before any demo on
    shared Wi-Fi.

Everything **not** listed above and stated as fact in Sections 1–7 was either read directly
from a file in this repo this session, or produced by a command whose output appears earlier
in this conversation (the live pipeline run, the test run, the secret scan, the git checks).

## 10. Project Identification
**Project name:** Seattle Permit Check
**Track:** City Hall Decoded (Seattle Build Day)
**Repository URL:** none yet — local only; no remote has been created (owner approval
required before any `git remote add` or `git push`, per standing instruction)
**Primary contact:** Daniyal
**Date of last update:** 2026-12-12

## 11. Glossary / Acronyms
- **API:** application programming interface.
- **Caution order:** the fixed ranking `CHECK WITH THE CITY` > `PERMIT NEEDED` >
  `USUALLY NO PERMIT`; code may only move a verdict up this order, never down.
- **Fixture:** a stored run used for offline replay. Not yet implemented here (see Gap 1).
- **Origin:** whether a card came from a live run or a cache replay. Currently always `live`.
- **SDCI:** Seattle Department of Construction and Inspections.
- **SDK:** software development kit.
- **Slice:** a small, complete build increment (per `BRIEFING.md`'s clock).
- **states_exemption:** a boolean the model reports per claim, meaning "this quote itself
  says the project is exempt from a permit." Not independently verified by code (Gap 5).
- **Verified claim:** a model-proposed claim whose quote was found, normalized, as a
  contiguous substring of its cited source's text. Verification proves the quote exists in
  the source — it does not prove the quote supports the claim's meaning.
