# Render forms — projecting a pinned contract into portable prose

critic's Phase 3 can **render** the already-pinned `Done-when` as a human-readable prompt for
future composition (hand to a teammate, paste into a fresh session, file as a reusable bar). This
is a **projection of the pinned contract, never authored from prose** — the discipline was applied
at authoring; terseness is only a rendering choice. Default is **terse**; `as full prompt` spells
out the standard for a zero-context reader.

## Terse (default) — the floor pointer + the bar + the stop

Keep three beats: **what**, the **sharp standard** (name the file, trust the reader to open it),
the **stop**. Drop the enumeration — a human infers it. Write plain sentences, as one person asks
another, at most 100 words: no labels, no header line. A review asks
for findings, not repairs, unless the operator wants repairs.

**T target (objective / conformance) — e.g. a generated spec corpus:**
```
Review <target> against <STANDARD-FILE>, the current version (<how that is known>). Go rule by
rule, try to break it, and look hardest at <the money/data paths>. <Cheap check> has to pass too,
but passing it proves nothing by itself. Tell me what is wrong, worst first, with the line, and
change nothing. Stop when no serious fault is open and a fresh pass finds nothing new. Stop at once
if a pass finds worse faults than the one before, and after three passes in any case; then give me
what is left.
```

**C target (subjective / perceptual) — task, build, bar:**
```
Make <deliverable> as good as <anchor>. Build it <how, one item at a time, each with a harsh
critic>. Then have it judged blind against <reference>, each as a whole. Stop when ours holds up in
K of N looks, and do not polish past that; after three rounds stop anyway and give me what is left.
```

## Full (`as full prompt`) — enumerated, for a zero-context reader

Same three beats, but the **standard is spelled out** (the reconciliations, the id rules, the
forbidden forms) so a reader with none of the project's context can execute it without opening
another file. Use when handing off outside the team. (This is the long form — it reads like a
job spec because it carries what the terse form points at.)

## Rules for any render

- **Never invent the bar in prose.** Render only what Phase 1/2 pinned; if a beat is missing,
  the contract is incomplete — go back, don't paper over it in prose.
- **Terse points, full enumerates** — same contract, two audiences (a teammate who can open the
  standard file, a stranger who can't).
- **The stop is non-negotiable in both** — a rendered prompt without a bounded stop is the
  absolute-score non-termination trap the whole skill exists to prevent.
- **A render is an export, not a run** — emitting prose is a terminal exit (`as prompt`), never a
  substitute for driving the contract through the loop.
