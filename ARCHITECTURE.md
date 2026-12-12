# Architecture Overview

Seattle Permit Check: evidence-verified permit guidance for a Seattle homeowner or
small contractor. 

**Status:** Gates 1-3 complete, accessibility slice done, elevated-placement
rule added, and all of it re-verified live (UI in a real browser, error/cache
fallback, 5 demo inputs, 3 consecutive clean runs). Freeze (second pass).
**Precedence:** `BRIEFING.md` controls the sprint (scope, clock, cut rules, verdict
rules). This file describes how the software is built, and lags the code — update
it when the code changes, not before. **[S]** = built this sprint. **[L]** = later,
not built. A claim here with no `[S]`/`[L]` marker is current and verified; see
Section 9 for exactly what "verified" means.

**Design invariants**

1. The model proposes; code decides (`rules.decide`, `rules.py`).
2. Code may only move a verdict toward more caution, never away from it.
   Caution order: `CHECK WITH THE CITY` > `PERMIT NEEDED` > `USUALLY NO PERMIT`.
3. No claim is displayed without a verified quote and a source link.
4. Cached or snippet-only data is always labeled. **Built and live-verified**: a
   Tavily/Claude failure replays today's saved fixture labeled `cached (<time>)`,
   or falls through to a refusal card — proven by forcing a live failure this
   session (Section 9).
5. The app never files a permit, submits anything to the city, or writes to a
   system of record. It is read-only guidance.

## 1. Project Structure

Actual layout, `wc -l`'d this session:

```
seattle-permit-check/
├── app.py            # [S] Streamlit UI only; no business logic — 156 lines
├── pipeline.py        # [S] search, rank, extract, Claude call, error/cache fallback — 259 lines
├── rules.py            # [S] pure quote verification + verdict rules, no network — 218 lines
├── cache.py             # [S] fixture save/replay, no network — 81 lines
├── test_rules.py      # [S] 35 unit tests, no network — 276 lines, all passing
├── BRIEFING.md         # owner's controlling spec for this challenge
├── lock_sheet.md       # Min 0-20 lock decision, score (15/16), run-time evidence
├── README.md           # setup, live/cached labeling, decision rules, risk notice
├── LICENSE              # MIT, inherited from the Tavily starter repo this was cloned from
├── .streamlit/config.toml  # binds the server to localhost only
├── .env.example         # variable names only, no values
├── .env                 # TAVILY_API_KEY, ANTHROPIC_API_KEY — git-ignored, confirmed
├── .gitignore           # also excludes fixtures/ (scraped seattle.gov text stays local)
├── pyproject.toml       # 4 runtime deps + pytest
├── uv.lock
└── fixtures/            # [S] git-ignored; saved live runs for same-day cache replay
```

**Not present:** `retrieve.py`, `rank.py`, `verify.py`, `config.py` as separate
modules — inlined in `pipeline.py` and `rules.py` per the owner's own file list
("Build in app.py, pipeline.py, rules.py, test_rules.py only" — `cache.py` added
in Gate 3 on explicit instruction). No `runlog.py`, no `tests/test_pipeline.py`
with replayed fixtures, no CI workflow, no linter config.

**Dependency rule:** `app.py` → `pipeline.run()` → `rules.decide()` (pure),
`cache.save`/`cache.load_if_today` (pure-ish, local disk only), and the two
external clients (`TavilyClient`, `Anthropic`). `rules.py` and `cache.py` import
nothing from `pipeline.py` or `app.py` — verified by inspection, not by an
import-linter; no CI gate enforces this.

## 2. High-Level System Diagram

```
                    +---------------- laptop -----------------+
                    |                                          |
[Homeowner/       | [Streamlit UI] --> [pipeline.run()]        |
 contractor]       |  (app.py)             |                   |
  / judge          |                       |                   |
                    |     +-----------------+-----------+       |
                    |     |                 |           |       |
                    | [search/rank/   [Claude call,  [rules.decide|
                    |  extract]       20s timeout,     (pure)]  |
                    |                 effort low]              |
                    |     |                 |                  |
                    |     +--------on error--+                 |
                    |              |                            |
                    |        [cache.py: replay today's          |
                    |         fixture, or CHECK card]            |
                    +--------|--------------|-------------------+
                           |                 |
                     [Tavily API]      [Claude API]
                           |
                [seattle.gov pages only] (untrusted content, see Sec. 7)
```

**Request flow, as coded (`pipeline.run`)**

```
Request(project, size, area_answer, elevated_answer)
  -> if project not in {fence, deck}: CHECK immediately, no API calls         [S]
  -> try:
       SEARCH   3 angle queries, parallel, include_domains=["seattle.gov"]    [S]
       RANK     dedupe by URL, sort (official host, project named, score)   [S]
       EXTRACT  one call, top 3 URLs, query names project+size, 4.0s timeout,
                falls back to the search snippet on failure                   [S]
       REASON   Claude, sources only, no tools, 20s timeout, effort=low,
                JSON contract, 1 retry                                        [S]
       VERIFY   quote normalized (incl. curly quotes) + matched within a
                single real Tavily chunk, 6-word minimum                      [S]
       DECIDE   rules.py's rules, in order, caution-only override            [S]
       SAVE     fixture for this exact input (fixtures/<hash>.json)          [S]
  -> except Exception:                                                        [S]
       REPLAY   today's saved fixture for this exact input, labeled "cached"
                with its original time -- or a CHECK card if none exists.
                No traceback surfaces. This path's own card is never saved.   [S]
```

**Live-verified this session** (not merely coded — actually run):

- Fence 6ft/no/no: `USUALLY NO PERMIT`, 3 consecutive clean runs re-run after
  the elevated-placement rule was added, worst case 4.6s (4.6s, 4.4s, 4.2s),
  claims verified every time.
- Deck 30in/no/no: `PERMIT NEEDED`.
- Fence 6ft/not-sure/no: `CHECK WITH THE CITY` (area-answer override).
- Deck 12in/no/yes (on a roof): the live run's own retrieved evidence named
  roof decks directly as needing a permit, so the model proposed
  `PERMIT NEEDED` itself — the elevated-placement override (which only fires
  on a `USUALLY NO PERMIT` proposal) never needed to act here. Confirms the
  new input changes which sources get weighed, not just a rule parameter.
- "Build a helipad": `CHECK WITH THE CITY`, 0 claims, **0.00s elapsed — zero API
  calls**, confirmed.
- A forced Tavily failure with a same-day fixture present: replays the cached
  card correctly, `origin=cached`, original `saved_at` shown.
- A forced Tavily failure with no matching fixture: falls through to a CHECK
  card, no exception reached the caller.
- An error-path CHECK card is never written to `fixtures/`.
- `parse_size` edge cases run live via `uv run pytest`, not just reasoned
  about: `"0"`, `"-3 ft"`, `"5 ft 6 in"`, `"10 x 12 ft"` all return `None`
  (ambiguous) and all fall into the existing unparseable-size → CHECK path.

**What is still not true of this flow, stated plainly:** total request latency
has no enforced ceiling beyond the Claude call's 20s and the extract's 4.0s —
nothing bounds the two Tavily search calls themselves or the full round trip.
Measured totals this session ranged 3.4s-8.5s; BRIEFING.md's "worst of 5" column
only has 3 clean-run data points so far, not 5.

## 3. Core Components

### 3.1. Frontend

**Name:** Permit Check UI [S]
**Description:** one Streamlit page. A demo-preset dropdown (outside the form,
writing into the form widgets' own `session_state` keys via `on_change` — see
the code comment in `app.py` for why: a widget's `value=` argument is only
honored on first render), a form (project type, size, critical-area answer,
elevated-placement answer), a verdict heading (icon + plain-English label), a
next-action line, per-claim quote/source cards with real
`<a href="https://...">` links using short descriptive text, a stale-source
(>2yr) warning, a raw queries/sources expander, a fixed footer.
**Technologies:** Python 3.11+ (tested on 3.14.5), Streamlit ≥1.40 (installed:
1.68.0).
**Deployment:** local only, bound to `localhost` via `.streamlit/config.toml`.
**Live-verified in an actual browser this session:** preset selection
correctly populates the form (after fixing a real bug — the presets silently
failed to apply before the `session_state` + `on_change` fix), the Check button
runs the pipeline and shows the card, source links are real clickable
`https://` anchors (confirmed via DOM query) with descriptive text (not raw
URLs), and the result survives an unrelated rerun (opening the expander)
without disappearing.
**Accessibility, live-verified:** verdict color is never the only signal (icon

+ word label); every input has a real accessible name (confirmed via an
  accessibility-tree snapshot, not just visual inspection); checks render as
  stacked `st.markdown` blocks, not a table; keyboard-only use works (natural
  DOM tab order, no disruptive `tabindex`, visible focus ring on the Check
  button, confirmed by screenshot); a simulated 200% zoom (400×406 viewport)
  reflows to one column with no clipped or overlapping text; quoted source text
  is never translated.

### 3.2. Backend

These are functions in one process, not network services.

#### 3.2.1. Pipeline [S]

`pipeline.run(Request) -> dict{card, sources, origin, queries}`, `origin` is
`"live"` or `"cached"`. The whole live path is wrapped in one `try/except` that
routes any Tavily or Claude exception to `cache.py`. No per-stage deadline
beyond Claude's 20s timeout and extract's 4.0s timeout.

#### 3.2.2. Retriever and ranker [S, inlined in pipeline.py]

- **Search:** `search_depth="basic"`, `auto_parameters=False`, `max_results=5`,
  `chunks_per_source=3`, `include_domains=["seattle.gov"]`,
  `include_published_date=True`, `include_usage=True`. Three angle queries run
  via `ThreadPoolExecutor(max_workers=3)`. `chunks_per_source` and
  `include_published_date` are not named parameters of the installed Tavily SDK
  (0.8.5) — they pass through `**kwargs`; this session's live runs show them
  taking effect (multi-chunk responses, real `published_date` values), which is
  stronger evidence than the earlier preflight check alone.
- **Rank:** `(official_host, project_named_in_text, tavily_score)` descending,
  by exact parsed hostname against `{"seattle.gov", "www.seattle.gov"}`.
- **Extract:** top 3 URLs, one call, `extract_depth="basic"`,
  `query=f"{project} permit requirements {size}"`, `chunks_per_source=3`,
  `timeout=4.0`. On any exception, falls back per-URL to the search result's
  own `content` snippet, `mode="snippet"`.
- **Chunk marker:** Tavily's real `extract()` response joins sections with the
  literal string `" [...] "` — confirmed live this session by inspecting an
  actual response, not assumed. `rules.chunks()` splits on it; a quote is only
  verified if it is found inside one segment.
- **Date:** a regex for "last updated / revised" text, else Tavily's
  `published_date`, else `None` + `date_type="undated"`. Live runs this
  session: `published_date` present on some sources, `undated` on others; the
  revision-date regex path remains untested against a real match.

#### 3.2.3. Synthesizer [S]

`claude-sonnet-5-5`, `max_tokens=4096`, `timeout=20.0`,
`output_config={"effort": "low"}` — **the real parameter shape, confirmed live
this session**: a top-level `effort` kwarg returns `400 Extra inputs are not permitted`; `output_config.effort` is accepted and returns `stop_reason=end_turn`.
No `tools` parameter (the model cannot call Tavily or anything else). System
prompt labels source text as data, not instructions. One retry on invalid JSON
or `stop_reason == "max_tokens"`, else the pipeline falls through to a
refusal-style card via `rules.decide`'s empty-claims path. This is still
prompt-instructed JSON parsed with a regex (`pipeline.py:_parse_response`), not
schema-validated structured output — the owner's final instruction this
session explicitly said not to add a JSON schema unless all gates pass early;
gates did pass early, but Freeze's own task list (3 clean runs, docs, secret
scan, commit) doesn't include it, so it stays as `[L]`. See Gap 4, Section 9.

#### 3.2.4. Verifier and rules engine [S]

Pure functions in `rules.py`, no network, 35 unit tests, all passing.
**Quote check:** translate curly apostrophes/quotes to straight ones, strip
markdown-ish characters, collapse whitespace, lowercase; require the quote
(6+ words) as a normalized substring of **one chunk** of the cited source
(never spanning the real `" [...] "` marker).
**Size parsing (`parse_size`):** a single `(number, unit)` match only. Zero,
negative values, compound sizes ("5 ft 6 in"), and dimension pairs
("10 x 12 ft") all return `None` — the same "unparseable" value used for
nonsense text — rather than guessing which number in a confusing string is
the real one.
**Rules, applied in order:**

1. An out-of-enum model verdict is treated as `CHECK WITH THE CITY` before
   anything else runs.
2. No surviving verified claim, the top claim dropped, or the project type
   unsupported → `CHECK WITH THE CITY`.
3. Size threshold: fence size parses to more than 6 ft, deck parses to 18 in
   or more, or the size string doesn't parse at all → `CHECK WITH THE CITY`.
4. Area answer "yes" or "not sure" → `CHECK WITH THE CITY`.
5. Elevated-placement answer (roof, over a basement/other story, or on a
   retaining wall or bulkhead) "yes" or "not sure" → `CHECK WITH THE CITY`,
   independent of and in addition to the size and area rules — added this
   pass, same pattern as rule 4, tested with a 12 in deck (under the deck size
   threshold) that is still forced to CHECK because it's on a roof.
6. `USUALLY NO PERMIT` requires its **top** surviving claim to have
   `states_exemption=True` (model-reported), come from a `seattle.gov` host,
   from a source whose text names the project type, **and** have a quote
   containing one of `"don't need a permit"`, `"do not need a permit"`,
   `"not require a permit"` (normalized). Any one missing → CHECK. This is
   tighter than Slice 1's version but is still ultimately a phrase-match proxy,
   not a semantic verification that the quote means what the model claims —
   stated honestly in Gap 5, Section 9.
7. Final guard: the decided verdict can never be less cautious than the
   model's original proposed verdict.

#### 3.2.5. Cache and run log [S cache, L run log]

`cache.py`: `fixtures/<sha256(project|size|area|elevated_answer)>.json`,
written only on a successful (non-error) live run, read back only when (a) a
Tavily/Claude error occurs in the current request and (b) a fixture exists for
the identical input **saved today** (UTC date match). The cache key picked up
`elevated_answer` this pass; the 3 fixtures saved under the old 3-field key
were deleted rather than left as orphaned, unreachable files. No run log
(`runlog.py`) exists — no per-request JSONL of timings/credits/stop-reasons.

### 3.3. Data contracts [S]

```python
Request  { project: str, size: str, area_answer: "yes"|"no"|"not sure",
           elevated_answer: "yes"|"no"|"not sure" }
Source   { id, url, host, text, mode: "extract"|"snippet",
           date: str | None, date_type: "revision"|"published"|"undated" }
Claim    { text (<=200 chars enforced in code; the 12-word limit from
           BRIEFING.md's Claude contract is NOT enforced — Gap 6),
           source_id, quote, states_exemption: bool }
Proposal { verdict, claims: list[Claim], next_action, project_type_supported: bool }
Card     { verdict, next_action, claims: list[VerifiedClaim], override_reason: str | None }
```

`origin` (`"live"`/`"cached"`) and `cached_at` live as sibling keys in the dict
`pipeline.run()` returns, not on `Card` itself.

## 4. Data Stores

**Fixture store only** [S]: JSON files in `fixtures/` (git-ignored), one per
distinct normalized input, overwritten on each new successful live run for
that input. No database, no run log. **[L]** a run log for latency/credit
evidence across many runs — BRIEFING.md's "worst of 5" currently has 3 data
points, gathered by hand this session, not logged automatically.

## 5. External Integrations / APIs


| Service    | Purpose                             | Method                                       | Failure handling                                                                                                                                                                                         |
| ------------ | ------------------------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Tavily     | Search (3 calls) + extract (1 call) | `tavily-python` 0.8.5 over REST              | Search: any exception routes to the cache/CHECK fallback (Section 2). Extract: caught locally first, falls back to snippets; an extract exception that still propagates also reaches the outer fallback. |
| Claude API | Evidence synthesis                  | `anthropic` 2.20.0 over REST, `timeout=20.0` | One retry on bad JSON/truncation inside `synthesize()`; any raised exception (timeout, rate limit, auth) reaches the outer cache/CHECK fallback.                                                         |

**Verified this session, live, across all testing:** roughly 10 live pipeline
runs (4 demo cases, 3 clean Freeze runs, 2 forced-failure tests that still hit
Tavily/Claude before the simulated failure point, plus earlier Slice 1/Gate 2
runs) — no hard credit count was logged; BRIEFING.md estimates ~4 Tavily
credits per live run.

## 6. Deployment & Infrastructure

**Cloud provider:** none; runs on the laptop. **CI/CD:** none; no GitHub
Actions workflow exists in this repo. **Monitoring:** none — no run log, no
metrics beyond what this document records by hand. **Demo resilience:**
same-day fixture cache now exists and is proven live (Section 2); no recorded
backup video yet, no hotspot test performed this session.

## 7. Security Considerations

**Authentication:** both API keys read from `.env` via `python-dotenv`;
confirmed `set` without ever displaying their values; confirmed git-ignored.
**Authorization:** none; single local user, no login.
**Encryption:** TLS to both APIs by virtue of the SDKs' default base URLs;
local files are not encrypted by the app itself.


| Threat                                                   | Control                                                                                                                                                            | Status                                                                                     |
| ---------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| Prompt injection from seattle.gov page text              | System prompt labels source text as data; no `tools` passed to Claude                                                                                              | [S], design-level; no adversarial test run against it                                      |
| Lookalike domain                                         | `include_domains=["seattle.gov"]` restricts Tavily's search itself, plus an exact-hostname check in ranking and in the exemption rule                              | [S], verified live: every returned source this session was exactly `www.seattle.gov`       |
| Key leakage                                              | `.env` git-ignored, values never printed; secret scan run on every commit this session, 0 findings outside `.env` itself                                           | [S]                                                                                        |
| Script/markdown injection in the UI                      | Streamlit's `st.markdown`/`st.write` default escaping; no `unsafe_allow_html` anywhere in `app.py`; source links rendered only when the URL starts with `https://` | [S]                                                                                        |
| Unverified or weakly-evidenced model claim shown as fact | Quote-existence-within-one-chunk check, required exemption phrase + project-naming + official-host check on the top claim, caution-only verdict rules              | [S], strengthened in Gate 2; still a phrase-match proxy, not semantic verification (Gap 5) |
| App reachable from the local network during a demo       | `.streamlit/config.toml` binds to `localhost`                                                                                                                      | [S], fixed this session (was a stated gap before Gate 1)                                   |
| Republishing scraped vendor text                         | `fixtures/` git-ignored                                                                                                                                            | [S]                                                                                        |

A verified quote can still be irrelevant to the specific property or
situation. The footer — "Decision support only. Confirm with SDCI." — is the
actual safety control for that residual risk, not a technical one.

## 8. Development & Testing Environment

**Local setup:**

```
uv sync
cp .env.example .env   # add TAVILY_API_KEY, ANTHROPIC_API_KEY
uv run pytest test_rules.py -q
uv run streamlit run app.py
```

**Testing:** `pytest`, 35 tests, all in `test_rules.py`, all pure (no network),
all passing. **`pipeline.py` and `cache.py` still have no automated test** —
their correctness is demonstrated by the live runs recorded in this document
and `checklist.md`, not by a `tests/test_pipeline.py` with replayed fixtures.
**Code quality:** no linter configured.

## 9. Honesty check — gaps and unverified claims, listed deliberately

Updated from Slice 1's version. Items resolved this session are marked
**RESOLVED**; the rest are real, current gaps.

1. ~~No cache/replay.~~ **RESOLVED** — `cache.py` built, live-verified both the
   replay-hit and replay-miss-falls-to-CHECK paths, error cards confirmed never
   saved.
2. ~~No refusal path proven live.~~ **RESOLVED** — the helipad case and both
   forced-failure cases were run live this session.
3. ~~No timeout on the Claude call.~~ **RESOLVED** — `timeout=20.0`, confirmed
   accepted by the live API. The two Tavily search calls and the overall
   request still have no enforced ceiling beyond extract's own 4.0s.
4. **Still open:** JSON-by-prompt, not schema-validated structured output.
   Weaker contract than BRIEFING.md's original Claude-contract spec. Left
   alone deliberately per the owner's Freeze-scope instruction.
5. **Still open, but stronger:** `states_exemption` is still model-reported,
   not code-verified for meaning. Gate 2 added a required-phrase check and a
   source-names-the-project check on top of it, which substantially narrows
   the room for a wrong claim to pass — but a quote containing one of the
   three phrases could still, in principle, be about a different fact pattern
   than the one being asked about.
6. **Still open:** the BRIEFING.md 12-word claim-length limit is not enforced
   (only a 200-character cap is) — left alone on the owner's explicit
   instruction not to add it unless gates pass early, and Freeze's own task
   list didn't include it either.
7. **Improved, still partial:** 3 consecutive clean-run timings re-run after
   the elevated-placement rule (4.2s-4.6s, fence case), plus several more data
   points from earlier gates (3.4s-8.5s range). BRIEFING.md's "worst of 5"
   column has 3 of 5 data points, gathered by hand, not by an automated run
   log.
8. ~~Streamlit UI not opened in a browser.~~ **RESOLVED** — full interactive
   browser test in Gate 1, including the preset-selection bug found and fixed
   as a direct result of that testing.
9. **Still open:** no CI, no linter. Commit history is local and sequential
   (`f7ead07` → `7029342` → `3475bd5` → `e84aeb1` → `2347ed0`) under the
   owner's own clean orphan history (the upstream starter's history was
   deliberately not carried over — see the Section 10 note). GitHub currently
   reflects `2347ed0`, owner-approved; anything after that is pending fresh
   approval per the owner's standing instruction on git pushes.
10. ~~Streamlit bind address not restricted.~~ **RESOLVED** —
    `.streamlit/config.toml` sets `address = "localhost"`.
11. ~~Verdict shown by color alone; raw URLs as link text.~~ **RESOLVED** —
    icon + word label on every verdict; descriptive link text
    (`_descriptive_link_text`); keyboard and 200% zoom use verified live.
12. ~~No handling for placement (roof/over-story/retaining wall) that can
    override a size-based no-permit answer.~~ **RESOLVED** — the
    elevated-placement question and its CHECK override, tested with a 12 in
    deck on a roof that would otherwise pass the size gate.
13. **Still open:** cache staleness. `cache.load_if_today` only checks that a
    fixture was saved on the same UTC date — not how many hours old it is.
    On a live Tavily/Claude failure, a fixture saved early that morning could
    still be replayed late that afternoon. The card's `cached (<time>)` label
    is always shown and is never hidden as live, but there is no staleness
    threshold that lowers confidence or warns the user the fixture is old.
    Left open deliberately: it only matters on a live failure, 3 clean live
    runs exist as evidence that path isn't exercised in the demo, and fixing
    it this close to submission would risk the "never borrow submission time"
    rule for a low-probability edge case.

Everything **not** listed above and stated as fact in Sections 1-8 was either
read directly from a file in this repo this session, or produced by a command
whose output appears in this conversation (the live pipeline runs, the test
runs, the secret scans, the git/browser checks).

## 10. Project Identification

**Project name:** Seattle Permit Check
**Track:** City Hall Decoded (Seattle Build Day)
**Repository URL:** [github.com/engdaniyalh/seattle-permit-check](https://github.com/engdaniyalh/seattle-permit-check)
(public; a fresh orphan commit, not the upstream starter's shallow-clone
history, which failed to push and wasn't wanted in a public repo anyway.
Currently at `2347ed0`, pushed with explicit owner approval; each push since
Gate 1 has been approved individually, per the owner's standing instruction.)
**Primary contact:** Daniyal
**Date of last update:** 2026-12-12

## 11. Glossary / Acronyms

- **API:** application programming interface.
- **Caution order:** the fixed ranking `CHECK WITH THE CITY` > `PERMIT NEEDED`
  > `USUALLY NO PERMIT`; code may only move a verdict up this order.
  >
- **Chunk marker:** the literal `" [...] "` string Tavily's real `extract()`
  response uses to join sections — confirmed by inspecting a live response.
- **Fixture:** a stored run used for same-day offline replay.
- **Origin:** whether a card came from a live run (`"live"`) or a cache replay
  (`"cached"`).
- **SDCI:** Seattle Department of Construction and Inspections.
- **SDK:** software development kit.
- **Slice / Gate:** a small, complete build increment, per the owner's clock.
- **states_exemption:** a boolean the model reports per claim, meaning "this
  quote itself says the project is exempt from a permit." Not independently
  verified for meaning by code (Gap 5), though Gate 2 added required-phrase
  and source-naming checks around it.
- **Verified claim:** a model-proposed claim whose quote was found, normalized,
  as a contiguous substring within one real extraction chunk of its cited
  source. Verification proves the quote exists in the source — it does not by
  itself prove the quote supports the claim's meaning.
