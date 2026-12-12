# Build Briefing: Seattle Permit Check (replaces the AX5000 briefing)

**Track:** City Hall Decoded. **User:** a Seattle homeowner or small contractor. **Decision:** can I start this fence or deck without a permit?
**Submit by 12:45.** Confirm the official due time with the host; 1:00 PM is assumed.
`ARCHITECTURE.md` still applies for structure. This file wins any conflict.

## Judging (1 to 5 each; ties go to local impact)
Local impact · It works · Real Claude + Tavily · Demo clarity

## Scope
Input: project type (fence, deck), size in feet or inches, "In an environmentally critical or flood-prone area?" (yes / no / not sure).

Output card: verdict, up to 4 checks with verified quote and seattle.gov link, date or `undated`, next step, footer "Decision support only. Confirm with SDCI."

Verdicts: `PERMIT NEEDED` · `USUALLY NO PERMIT` · `CHECK WITH THE CITY`
Caution order: CHECK > NEEDED > NO PERMIT. Code may only move toward caution.

## Pipeline
input -> 3 Tavily searches (`include_domains=["seattle.gov"]`, basic) -> extract top 3 -> Claude structured output -> code verifies quotes -> rules -> card

Angles: `Seattle {project} permit requirements` · `Seattle do you need a permit {project} exempt` · `Seattle {project} environmentally critical area permit`

Claude: `claude-sonnet-5-5`, effort low, `max_tokens=4096`, read the `text` block, check `stop_reason`. Evidence only.

## Rules in code
1. Quote must be 6+ words, found in the cited source after normalizing case, spaces and markdown. Else drop the claim.
2. No surviving claims, top claim dropped, or unsupported project type: CHECK.
3. Area answer "yes" or "not sure": `USUALLY NO PERMIT` becomes CHECK.
4. `USUALLY NO PERMIT` needs a verified quote stating the exemption, from an official page about that project.

## Demo inputs (verify live before recording)
- Fence, 6 ft, not in a critical area: expect USUALLY NO PERMIT
- Deck, 30 in above ground: expect PERMIT NEEDED
- Same fence, area "not sure": expect CHECK
- "Build a helipad": expect CHECK, no invented claim

## Clock
| By | Done when |
|---|---|
| 10:15 | Scope locked, plan approved |
| 11:15 | Fence input runs end to end; fixture saved |
| 11:55 | Deck, refusal, cached replay |
| 12:15 | 3 clean runs, freeze, README, secret scan, push |
| 12:35 | Video recorded (2 minutes or less) |
| 12:45 | Form submitted |

Not end to end by 11:15: one search plus one extract, fence only.

## Stack
Start from github.com/lakshyaag-tavily/tavily-hackathon-starter (optional, MIT). `uv sync`, `uv add streamlit`. Keys in `.env`, never committed.

## Submission form
Team and members · LinkedIn links · track · Tavily skills used (Search, Extract) · repo URL · 2 to 3 sentences · video · OK to share

Draft sentences: "Seattle Permit Check tells you whether your fence or deck needs a permit, with the city's own words and a link for every check. Code verifies each quote, and when the evidence or your site is uncertain it sends you to the city instead of guessing."

## Claude Code prompt
```
Read BRIEFING.md and ARCHITECTURE.md. BRIEFING.md wins conflicts.
Build in app.py, pipeline.py, rules.py, test_rules.py only. Use the starter
repo's anthropic and tavily-python setup plus Streamlit. Slice 1: fence input
end to end with quote check and card. Verify SDK parameter names against the
installed packages. Never print or commit keys. Never label cached data live.
Show a short plan, then build after my approval.
```
