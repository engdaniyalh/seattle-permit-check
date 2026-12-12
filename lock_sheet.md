# Lock sheet — Seattle Permit Check

**Challenge (verbatim):** see `BRIEFING.md` (pasted by owner, replaces AX5000 scenario), track "City Hall Decoded".

Reveal: UNKNOWN — not stated by owner; the bespoke clock table in BRIEFING.md gates is used directly instead of the Reveal+N formula.
Lock 10:15 · Build starts (implied, not stated) · E2E (fence) 11:15 · Depth-equivalent (deck/refusal/cache) 11:55 · Freeze 12:15 · Video 12:35 · Submit 12:45 · Cutoff 1:00 PM — confirmed by owner in chat.

**Core verb:** check (can I start without a permit)
**Artifact (max 5 words):** Permit verdict card

**User + decision:** Seattle homeowner or small contractor deciding whether to start a fence or deck build without a permit.

**Frozen input:** Fence, 6 ft, not in a critical area → expect `USUALLY NO PERMIT`
**Backup:** Deck, 30 in above ground → expect `PERMIT NEEDED`

**Judge promise:** A judge can verify the top-ranked check against its linked seattle.gov source, with date or "undated", in under 5 seconds.

**Lock score:** 15 / 16 (full breakdown: `python3` command run this turn). Only axis below 2: demo reliability — the 4 demo inputs are specified but none has been run live yet.
**Decision: BUILD.** (12+ threshold met)

**Worst of 3 clean runs (Freeze, re-run after roof/over-story input added):** 4.6 s (limit 30 s) — fence 6ft/no/no, 3/3 `USUALLY NO PERMIT` (4.6s, 4.4s, 4.2s), claims verified each run.
**Decider initials / time:** ______ (owner to fill)

## Pivot from Machine Verdict Card (ARCHITECTURE.md structure retained)
- Domain noun: fault code → permit check
- Inputs: fault text → project type, size, critical-area answer
- Search angles: Beckhoff pages → `seattle.gov` permit pages (3 angles given in BRIEFING.md)
- Allowed domains: `infosys.beckhoff.com`/`download.beckhoff.com` → `seattle.gov`
- Verdict enum: `RESTART_AND_LOG`/`INSPECT_BEFORE_RESTART`/`ESCALATE_TO_ENGINEERING` → `USUALLY NO PERMIT`/`PERMIT NEEDED`/`CHECK WITH THE CITY`, caution order CHECK > NEEDED > NO PERMIT
- Dropped fault-code-specific rules (names_fault_code, P-0-0150/0180, FA49/F707) — replaced by BRIEFING.md's 4 code-owned rules
- Footer: "Decision support only. Follow site lockout/tagout." → "Decision support only. Confirm with SDCI."

## Open questions (owner to answer in chat — not resolved here)
1. ~~Actual official submission due time~~ — **confirmed 1:00 PM by owner.**
2. ~~Use the `tavily-hackathon-starter` repo or build directly in `.venv`?~~ — **owner chose the starter repo** (trimmed to 4 deps, `origin` removed).
3. Actual reveal time, for the progress log — BRIEFING.md's own absolute clock table is being used as-is instead of recomputing from reveal.
