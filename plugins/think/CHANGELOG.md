# Changelog — think plugin

## Unreleased

## 0.8.0 - 2026-12-27

**Removed - `smart` (breaking):** the skill is gone, and `smart!!` and `/think:smart` no longer do anything. Ask in plain words
instead: "before you start, ask me the questions that would change the result most: who uses it and how, what material is at
hand, what form it takes, what to avoid, by when".

**Changed - `ideate` and `advise` no longer name `smart`.** The closing line of `ideate` offers `think!!` and `run!!`.
The README and the plugin descriptions follow; the keywords `goal-shaping` and `ifr` are gone.

**Removed - the section "When NOT to use" of `ideate`:** the skill starts only when it is called by name, so it no longer argues
with the call. It still builds nothing.

## 0.7.0 - 2026-12-26

**Changed - `ideate` no longer names `gauntlet`,** a skill the `magic` plugin has removed. Its closing line offers `think!!`,
`run!!` and `smart!!`; a blind comparison with a named example is sent to `critic!!`.

**Changed - `interview`:** the Contract section stands first in the skill, and the description ends at its
two triggers; it no longer lists the neighbouring skills it is not.

**Fixed - `advise`:** every option comes with a fact for it and a fact against it, in the brief and in Explained. Called with
a list of questions, it works the first, names the others as not worked, and stops.

**Fixed - `ideate`:** one of the winners is recommended, with the reason. When the call does not say which problem is meant,
it asks and stops. Of ideas that solve the problem equally well the smaller ranks higher, and the answer says why a smaller
one lost. The output has no middle dots, and `critic` is asked for a review of the ideas against the rubric, as a step of the
run; flaws it leaves open go into the selection and do not end the run.

**Fixed - `interview`:** short answers, repetition, a "don't know" or a remark off the subject no longer end the interview; the
expert is asked in another way, and then whether to stop. The takeaway is the expert's or the slot stays unfilled. `show state`
shows what is covered, what is missing and the next question, without the interviewer's own notes. The document has no middle
dots. The part that set the skill apart from its neighbours is gone.

**Fixed - `reflect`:** a correction that may hold once or always becomes a standing rule with its value, and the doubt is
marked. The skill says "extract" where it said "distil", also in the heading of its answer. Text and template agree.

**Changed - `smart` goes on when you asked for the goal and the run in one message:** it prints the goal and starts the run at
once, and stops there only when a question about the goal is open. The start line is one command, `run!!`, with the goal
written out, ready to paste; it adds no demand from the watch-outs. When the same message also asked for the run, neither the
start line nor "nothing built" is printed. The description and the README say so too.

**Changed - separators:** the skill texts and this changelog use commas, slashes or hyphens where they had middle dots. No rule
changes.

**Changed - older entries of this changelog:** an internal task id and a path in a private repo are gone; every fact is kept.

## 0.6.2 - 2026-11-05

**Fixed - `advise` step 4 line rejoined.** A line break inside step 4 had split off "5." so it read as a second
step 5; the line is rejoined. Nothing else in `think` changes.

## 0.6.1 - 2026-11-05

**Changed - `advise` text reflowed.** The skill's paragraphs are now one line each. The plain-language summary
(`### Explained`) is restated as a shape with one part per line, its decision line marked optional, and the stop
states are separated by semicolons. Nothing else in `think` changes.

## 0.6.0 — 2026-09-28

**Changed — `advise!!` prints a short form and keeps the full brief in a file.** When a run did an experiment (one
check, or a build-and-run), the whole brief is written to the evidence record and the console shows only
`### Advise` (the stop state), `### Record` (the file's path), `### You Asked` and `### Explained`. A run with no
experiment still prints the whole brief and writes no file. The stop state is still the first thing printed, so a
driver reads it unchanged, and nothing is lost — every field is in the record. Guards: a static check for the
record/console split, and a mechanical check that the record carries every field and matches the console.

## 0.5.2 — 2026-09-28

**Changed — `advise!!` brief ends on its own.** The brief now re-prints the question as `### You Asked` immediately
before `### Explained`, so the last two fields read "what you asked / the plain answer" without scrolling back to the
top. Nothing else is removed or reordered; the stop state is still the first field. Guard: a static check that the
re-print sits right before `### Explained`.

## 0.5.1 — 2026-09-23

**Changed — `advise!!` brief reads without a second pass.** The brief's headings are now Title Case with a blank line
between fields (`### Advise` … `### Owner Decides`), and the brief closes with `### Explained`: about 200 words for the
owner — the answer in one sentence, each option named and judged as the fields do, what the run found with its
numbers, the recommendation and its main catch, and one line per owner decision — rechecked against the fields before
printing. The stop state is still the first field, so a driver reads it unchanged. The experiment steps are unchanged.
Guards: static checks for Title Case headings, `### Explained` last and blank-line separation; blind readability and
faithfulness judging plus two mechanical checks (numbers, owner decisions) on archived runs.

## 0.5.0 — 2026-09-20

**Added — `advise!!` / `think:advise`, a grounded-decision front door.** Turns ONE owed decision the agent cannot answer — or a bare lean stated in passing — into a recommendation grounded in a real experiment, then briefs the owner and STOPS. The explicit invocation IS the decision to experiment: state the task and measurable criteria → sweep precedent+facts only to avoid re-deciding → name at least two candidates → run the **cheapest decisive check first** (if one check on a handful of real cases picks the winner, that is the experiment; otherwise build every candidate and run them on real + adversarial + negative-control cases, arms isolated) → weigh drawbacks/consequences → verify the conclusion (an independent `critic` break after a full build-and-run) → brief in one of five stop states, the owner deciding. It never escalates an untested premise. Composes its non-experiment modes (precedent → a decision-record search, candidates → `ideate`, break → `critic`) with declared inline fallbacks so it works in a `think`-only install. Self-triggers from its description — no macro block. Acceptance is a replay harness over real decision episodes, run in isolation and judged blind.

## 0.4.2 — 2026-09-20

**Changed — `reflect!!` KB step is opt-in; body distilled to pure directives.** After the playbook,
reflect emits a short menu — (a) integrate now (find homes + propose diffs), (b) just point me where,
(c) make it reusable (instruction / prompt / new-skill brief), or nothing — instead of always emitting
the full knowledge-base reconciliation; the homes + diffs render only under (a). Separately, the
SKILL.md body was stripped of justification/explanatory prose (relocated to the design doc) so it reads
as pure instructions. Guard: harness `G18` (opt-in menu, negative-control-proven); 17 guards total.

## 0.4.1 — 2026-09-20

**Changed — `reflect!!` output sharpened.** The distilled instruction is now an **atomic numbered
playbook** — distinct, deduplicated, imperative rules, one per line, highest-value first (a
correction-dense session yields roughly fifteen to thirty) — replacing the earlier single-paragraph
form that hid the distinct moves a future run needs. Knowledge-base reconciliation now routes **by
kind**: working-method lessons to the operator's method / notes store, project-scoped rules to the
project's rule / decision docs — both discovered generically, no hardcoded path, self-contained. The
change was grounded by a two-arm experiment and reverses the earlier "personal memory excluded"
premise (a working-method lesson belongs with method notes, not code-style rules). Guards: harness
`G16` (atomic playbook) + `G17` (two-kind routing), negative-control-proven; `G3` (explicit sibling
negative-routing) retired — routing is carried by the description's positive-exclusion. No trigger or
behavioural-contract change; description unchanged.

## 0.4.0 — 2026-09-20

**Added — `reflect!!` skill.** A new `think` skill that distils the operator's *working method* from the
current dialogue's corrections into a reusable instruction, then proposes reconciling it with the
project's knowledge base. It mines seven fields (original task, what was corrected, what dissatisfied,
why the vector changed, decisions made, formulations approved, mistakes-never-repeat), grounds every
line in the dialogue (invents nothing — says "none observed" when a field has no signal), discovers the
project's rule/convention docs generically (no hardcoded path, no cross-plugin dependency), reconciles
by merge / de-duplicate / "superseded — because", and **proposes-then-writes-nothing until the operator
confirms** (standalone instruction when the project keeps no KB). Runs in the main agent on the live
dialogue; description-triggered, no macro (like `refresh!!` / `session!!`). Console-safe flush-left
output. Authored via `skill-creator` → `skill-doctor`; the lane owns the eval (Tier-0 exit-coded harness
15/15, negative-control-proven + Tier-1 non-comparative blind panel, both PASS). Retrieval-sweep
composition (for KB discovery) is operator-composed at the prompt, never shipped in the skill body.

## 0.3.0 — 2026-09-03

**Changed — macro references migrated to the `!!` ontology.** `smart` and `ideate` reference the magic
plugin's operator macros as downstream targets; those references now use the `!!` names —
`think!`→`think!!`, `auror!`→`run!!`, `gauntlet!`→`gauntlet!!` — across `description` triggers, bodies,
`references/output-format.md`, and the plugin manifest. Each skill's **own** trigger also migrates for full
`!!` uniformity: `smart!`→`smart!!`, `ideate!`→`ideate!!` (behavior unchanged). Guard: `smart`'s `S12`
compose-check rebased onto the new names.

## 0.2.2 — 2026-08-28

**Fix (`ideate`) — console-safe output format (backport of smart's 0.2.1 fix).** `ideate`'s Phase-2 output
block used the same fixed-width aligned-column layout (`Problem:  …   Rubric:`) that deformed for `smart` —
long real-world values broke on console word-wrap and couldn't be copied without reflow. Reshaped to
**flush-left `###`-per-field markdown** (Problem, Rubric, Field, Top-N, Usage); exact template in
`references/output-format.md`. Harness guard `S16` (no aligned columns) + `S15` extended to the reference.
Both `think` skills now emit console-safe output.

## 0.2.1 — 2026-08-13

**Fix (`smart`) — console-safe output format.** The Phase-2 sharpened-goal block used a fixed-width
aligned-column layout (padded `Field:` labels, right-floated `[Measurable ✓]` tags, `•` hanging indents)
that **deformed on console word-wrap** — long real-world values couldn't be copied from terminal output
without manual reflow. Reshaped to **flush-left markdown**: one `###` heading per field, values on their own
lines, tags inline as a lead-in, sub-points as flush-left `-` bullets. Exact template moved to
`references/output-format.md` (keeps `SKILL.md` ≤60). Harness guard `S16` locks the format (no aligned
columns); `S15` extended to cover the reference.

## 0.2.0 — 2026-08-12

**New skill: `smart` — front-door goal-shaper (the kit's IFR builder).** Turns a vague goal into a
think-deep-ready statement carrying the two properties a run needs — **Measurable** (a success signal a gate
can evaluate) and **Convergent** (a reachable stop, not "as good as possible") — with light Specific/Relevant
(anti-drift) + Achievable (feasibility) checks, and **Time-bound reinterpreted as convergence, never a clock**.
It **names** the measure and **defers** operationalization: authors **no** executable `Done-when`
(think-deep's) and **no** acceptance/quality bar (critic's). Emits the sharpened-goal block and **STOPs**
(feeder — runs inline, never spawns); standalone (no cross-kit dependency). Reframes goal-shaping as
**IFR-building** — a sharpened goal (objective + measurable signal + convergent stop) *is* a checkable Ideal
Final Result. Frontmatter-owned trigger (`smart!` / `/think:smart`), no macro. README in
the private companion repo; static + behavioral eval (`G1`–`G8`, negative-control-proven; ≤60 line budget).
The general (any-goal) front door — sibling to `critic` (the specialized quality-bar case).

## 0.1.0 — 2026-08-12

**New plugin: `think` — divergent front-doors.** Ships its first skill, **`ideate`** — the divergent
front-end of the kit. For a problem it generates 5–15 genuinely diverse candidate ideas (each forced from
a **distinct lens**), adversarially reviews them against a **pinned merit rubric** (composing the `magic`
plugin's `critic` as the judge — never a bespoke inline scorer), and selects **comparatively**
(refute-each-then-rank ≤8 ideas, pairwise tournament larger) to return the **top N** (default 3, `N=1` on
request) with the rationale each survived on + its main risk — then **STOPS**, feeding the winners to
`think!` / `auror!` / `gauntlet!` / `smart!`.

- The **mirror twin of `gauntlet`**: `ideate` diverges (many ideas → select the best against a rubric);
  `gauntlet` converges (one target → build it to a blind-vs-reference bar). Distinct on four axes:
  ideas-not-builds, rubric-not-external-reference, diverge-not-converge, run-not-print.
- **Depth-safe runner-feeder** — fans out at depth-0, STOPs at top-N; degrades to inline generation +
  judging when itself a subagent (never nest-spawns).
- **Frontmatter-owned trigger** (`ideate!` / `/think:ideate`), explicit-only — no operator macro.
- **Standalone** — no cross-kit dependency; the only skill it composes is `magic:critic`. Carries a small
  generic lens catalog (`references/lens-catalog.md`).
- Static + behavioral eval package (deterministic harness, negative-control-proven; golden set `I1`–`I7`).
