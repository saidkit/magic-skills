---
name: ideate
description: >
  Divergent front-end for a problem/question: generate 5–15 genuinely diverse candidate ideas (each from a distinct lens), adversarially review them against a pinned merit rubric (composing `critic`), and return the top N (default 3, `N=1` on request) with the rationale each survived on + its main risk — then STOP, feeding the winners to think!! / run!! / smart!!. Diverge → judge → select; it explores options, it never builds them.
  Activates ONLY on an explicit `/think:ideate <problem>` or `ideate!! <problem>` invocation AND NOTHING ELSE.
---

# Ideate — divergent generation + adversarial selection

Explore the solution space *before* committing: **diverge → adversarially judge → select top-N**. The missing front-door — every other skill assumes the target is already chosen. Compose the judge (`critic`), never hand-roll it; **run** the loop and return the winners; then **STOP** — selection is not execution.

## Invocation & parameters
`/think:ideate <problem>` or `ideate!! <problem>` — `<problem>` = a question, goal, decision. Optional trailing param:

| Param | Effect |
|---|---|
| *(none)* | top **N = 3**, field auto-sized 5–15 by complexity |
| `N=1` / `top 1` | return the single best idea |
| `N=<k>` | return the top k |

## Contract — holds every run
- **Diverge, don't vary.** Each candidate from a **distinct lens** (`references/lens-catalog.md`); make the lens explicit so near-duplicates are visible and pruned. Free-form "15 ideas" collapses to one idea × 15 (mode collapse) and the review becomes theater.
- **Pin the rubric first (the anchor).** Ideas have no external reference, so the **merit rubric IS the anchor** — author it *before* judging or the tournament is vibes (unpinned-anchor drift).
- **Compose `critic` as the judge; author no bespoke scorer.** The merit rubric is the pinned **standard** — yours to author (from the catalog + critic's *pin-the-standard-first* discipline); the adversarial **review** of each idea against it is **driven by `Skill(magic:critic)`** (review mode, refute-first — or its refute-first library inline when a subagent / large field). You add only the divergence + the comparative ranking; hand-rolling the review is the #1 emulation failure.
- **Comparative selection.** Refute-each-then-rank (≤8 ideas) or pairwise tournament (larger field) — never independent absolute 1–10 scores (they rank top-1 unreliably).
- **Depth-0, then STOP.** Return the top-N + rationale; do NOT continue into building/executing. As a subagent (can't spawn), generate + judge **inline**; never nest-spawn.

## Phase 0 — Frame + pin the rubric
Restate the problem in one line; if the call does not say which problem is meant, ask which and stop, never pick one yourself. Pin the **merit rubric** — the axes an idea is judged on (feasibility, fit-to-intent, impact, novelty, effort/risk), weighted to the problem (see `references/lens-catalog.md`; apply `critic`'s *pin-the-standard-first* discipline). This rubric is the **standard** the judging holds every idea to. Choose the divergence lenses, the field size (5–15, by complexity), and **N** (default 3).

## Phase 1 — Diverge
Generate one idea per lens/angle to the target count — a multi-modal sweep. At depth-0 you may fan out one generator per lens; inline otherwise. **Tag each idea with its lens.** Prune obvious near-duplicates so the field is genuinely varied; record how many were pruned.

## Phase 2 — Judge + select + hand off
**Judge via `critic`.** Invoke `Skill(magic:critic)` in **review mode**, as a step of this run that asks in words for a review: the target is the field of ideas, the pinned rubric is the internal standard (no outside reference to compare with), and the findings come back in the reply (refute-first — each idea's fatal flaw / worst-fit axis), with nothing edited and no file written. Whatever critic returns, flaws still open included, goes into the selection below: it does not end this run and is not escalated. As a subagent or for a large field, apply critic's refute-first review discipline inline. **critic is the judge — author no scorer.** Then select **comparatively** — refute-each-then-rank (≤8) or pairwise tournament (larger) — ranking by what survives the refutation; of ideas that solve the problem equally well, the smaller ranks higher. Emit the **top N**, each with *why it survived* (rubric fit) and *its main risk*; **recommend one** with the reason, also when several combine; say why any clearly smaller idea lost; then STOP.

**Emit as flush-left markdown** — one `###` heading per field (Problem, Rubric, Field, Top N, Take this one, Usage), each value on its own line(s), the lens-tagged Field as flush-left `-` bullets, the Top-N as a flush-left numbered list (`1. <idea> — survives: …; risk: …`). **Never** align columns, pad, or right-float — fixed-width layout deforms on console word-wrap and won't copy without reflow. Exact shape: `references/output-format.md`.

## Boundary
**Ideas** not builds, **rubric** not external-reference, **diverge** not converge. `ideate` explores options; it does not build the chosen one. No blind-vs-exemplar judging here — there is no exemplar; the rubric is the anchor.

## When NOT to use
Target already chosen → `think!!` / `run!!` (build it) or `smart!!` (sharpen it). A single-answer question with no solution space to explore. Judging that needs an external-reference blind A/B → that is `critic!!`, not this.
