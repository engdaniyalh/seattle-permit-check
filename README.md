# Seattle Permit Check

Does my fence or deck need a permit? Checked against seattle.gov, with a verified
quote and a link for every claim.

Built for Seattle Build Day, track **City Hall Decoded**. `BRIEFING.md` is the
controlling spec; `ARCHITECTURE.md` describes how it's built, `lock_sheet.md` is
the Min 0-20 lock decision.

## Setup

```bash
uv sync
cp .env.example .env   # add TAVILY_API_KEY and ANTHROPIC_API_KEY
uv run pytest test_rules.py -q
uv run streamlit run app.py
```

`.streamlit/config.toml` binds the server to `localhost` only.

## What's live, cached, and simulated

- **Nothing is simulated.** Every search and extract call hits real seattle.gov
  pages through Tavily; every synthesis call hits the real Claude API.
- **Live** is the normal path: a card labeled with no "cached" note came from a
  real run just now.
- **Cached** only happens if a Tavily or Claude call fails mid-run. The app then
  replays a successful run saved earlier **today** for the identical input
  (project, size, area answer) and labels the card `cached (<original time>)`.
  If no matching fixture from today exists, it shows the refusal card
  (`CHECK WITH THE CITY`) instead — never a traceback, never an invented answer.
- Fixtures live in `fixtures/` (git-ignored — they hold scraped seattle.gov
  text, which stays local rather than republished in this repo).

## How it decides

1. Three seattle.gov-only searches, ranked and deduped, top 3 extracted.
2. Claude sees only that extracted text (no tools, no outside knowledge) and
   proposes a verdict with ranked, quoted claims.
3. Code — not the model — verifies every quote exists verbatim inside a single
   extracted chunk (never spanning a chunk boundary), then applies the rules:
   - Size: fence over 6 ft, deck 18 in or more, or an unparseable size forces
     `CHECK WITH THE CITY`.
   - Area: answering "yes" or "not sure" to the critical-area question forces
     `CHECK WITH THE CITY`.
   - Elevated placement: answering "yes" or "not sure" to whether it's on a
     roof, over a basement or other story, or on a retaining wall or bulkhead
     forces `CHECK WITH THE CITY` — regardless of size.
   - A `USUALLY NO PERMIT` verdict needs its **top** surviving claim to carry a
     verified quote that actually contains an exemption phrase ("don't need a
     permit", "do not need a permit", or "not require a permit"), from an
     official source that names the project type.
   - Any model verdict outside the three allowed values becomes
     `CHECK WITH THE CITY`.
   - Code can only move a verdict toward more caution
     (`CHECK WITH THE CITY` > `PERMIT NEEDED` > `USUALLY NO PERMIT`), never away
     from it.
4. A source dated more than 2 years ago shows a warning on the card.

Size input is parsed strictly: `"0"`, negative values, compound sizes like
`"5 ft 6 in"`, and dimension pairs like `"10 x 12 ft"` are all treated as
unparseable and fall into the same `CHECK WITH THE CITY` path as any other
size the app can't confidently read — never guessed at.

## Accessibility

- Verdicts show a plain-English label plus an icon (✅ / ⛔ / ⚠️) — color is
  never the only signal.
- Every input has a visible label.
- Checks render as stacked text blocks (not a table), with short descriptive
  link text (e.g. "seattle.gov: fences") instead of a raw URL.
- Quoted source text is left exactly as seattle.gov wrote it — no translation.
- Verified by keyboard-only navigation (natural tab order, visible focus
  ring) and at 200% zoom (reflows to a single column, no clipped text).

## Swapping to a different city or project type

Everything city/project-specific lives in `pipeline.py` (`ALLOWED_DOMAINS`,
`SUPPORTED_PROJECTS`, the search angles) and `rules.py` (the size thresholds,
the exemption phrases, the verdict enum). There's no separate `config.py` by
design — the owner's own file list for this build kept it to `app.py`,
`pipeline.py`, `rules.py`, `test_rules.py`, `cache.py`.

## Risk notice

This is decision support, not a permit determination. **Confirm with Seattle
SDCI** before starting work. A verified quote proves the text exists in an
official source — not that it's the only rule that applies to your specific
property.

## Credit

Started from the official Tavily Build Day starter
([lakshyaag-tavily/tavily-hackathon-starter](https://github.com/lakshyaag-tavily/tavily-hackathon-starter),
MIT), trimmed to 4 runtime dependencies (`anthropic`, `tavily-python`,
`streamlit`, `python-dotenv`).
