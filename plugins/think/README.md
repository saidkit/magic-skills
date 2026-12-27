# Think — front-door thinking skills for Claude Code

Front-door skills that run *before* you commit to how you'll build. Where the `magic` plugin keeps a long session honest about what it knows and already decided, `think` helps you **get the target right in the first place** — generate and select among real options, draw out what an expert knows, or ground a decision.

| Skill            | Does                                                                                          | Then |
| ---------------- | --------------------------------------------------------------------------------------------- | ---- |
| `/think:ideate`  | Generate 5–15 genuinely diverse candidate ideas, adversarially select the best against a pinned merit rubric   | Returns the top-N, STOPS |
| `/think:interview` | Interview an expert with journalist-grade drilling, ground every claim, emit a structured raw-material doc | Returns the doc, STOPS |
| `/think:reflect` | Extract a working method from a dialogue into an atomic playbook; opt-in knowledge-base menu | Emits the playbook, STOPS |
| `/think:advise` | Turn ONE owed decision into a recommendation grounded in a real **experiment**, then brief the owner | Emits the brief in one stop state, STOPS |

These are **feeders** — they shape the work (or, for `advise`, ground a decision) and STOP. `ideate` **composes** `critic` as its judge and hands its winners to `think!!` / `run!!`. Each emits plain text.

## Install

```bash
claude plugin marketplace add saidkit/magic-skills
claude plugin install think@magickit
```

Or in an active session: `/plugin marketplace add saidkit/magic-skills` → `/plugin install think@magickit` → `/reload-plugins`.

`ideate` and `advise` lean on `critic`, which ships in the `magic` plugin — install that too:

```bash
claude plugin install magic@magickit
```

## Triggers

- `ideate!! <problem>` or `/think:ideate <problem>` — explore + adversarially select ideas.
- `interview!! <topic>` or `/think:interview <topic>` — extract an expert's knowledge onto the page.
- `reflect!! ` or `/think:reflect` — extract a working method into a reusable playbook.
- `advise!! <question>` or `/think:advise <question>` — ground ONE owed decision by experiment, then brief.

Explicit only; neither fires by accident.
