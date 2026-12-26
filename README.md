# MagicKit — operator macros for Claude Code

Ten small skills in the `magic` plugin that keep a long Claude Code session honest about **what it knows**, **what it already decided**, and **what it still owes you**. Stack-agnostic, no project files, no configuration. The four you will use first are in the table below. Home: **https://saidkit.dev**

Long sessions rot in predictable ways: constraints from turn 12 stop being applied by turn 60, the model proposes a default the project already rejected in an ADR, and the plan drifts from what was actually agreed. These skills are the interrupts for that.

| Skill               | Does                                                                          | Then |
| ------------------- | ------------------------------------------------------------------------------ | ---- |
| `/magic:refresh`    | Context refresh — surfaces what went stale or buried, plus 3–5 next actions    | STOP |
| `/magic:audit`      | Full scope/status audit end-to-end — status ledger, blockers, remaining path    | STOP |
| `/magic:session`    | Writes a handoff doc so a fresh session can pick the work up cold               | Confirms first |
| `/magic:think-deep` | Plans a complex task into steps, self-checks after each, keeps a live protocol  | Confirms first |

`refresh!!` and `audit!!` **stop on purpose**. They are diagnostics, not drivers — you read the output and decide. Pair them with the `resume!!` macro when you want them to keep going.

## Install

```bash
claude plugin marketplace add saidkit/magic-skills
claude plugin install magic@magickit
claude plugin install think@magickit
```

Or in an active session: `/plugin marketplace add saidkit/magic-skills` → `/plugin install magic@magickit` → `/reload-plugins`.

## Then: add the macros

The plugin is half the kit. The other half is a block of **operator macros** you paste into your `CLAUDE.md` — they give you `refresh!!` / `audit!!` / `session!!` as inline shorthand, and define the autonomy verbs (`proceed!!`, `resume!!`) that the skills refer to.

**→ [guides/operator-macros.md](guides/operator-macros.md)** — how to install the macro block (it lives in `guides/CLAUDE.md`; paste it into `~/.claude/CLAUDE.md`).

Skipping this is fine; you just invoke the skills by their full `/magic:<name>` form and lose the `resume!!` chaining.

## Typical use

```
# mid-session, the thread has drifted
refresh!!                 → refresh, 3–5 next actions, stop
resume!!                  → refresh, then work the list autonomously

# planning a long task, or after an interruption
audit!!                   → full ledger: done / in flight / blocked / remaining

# out of context budget
session!!                  → handoff doc for a fresh session

# a task big enough that step 4 will forget what step 1 decided
think!!                   → plan, confirm, then step-by-step with self-checks
run!!                     → same, but runs the plan through without waiting
```

## What's in this repo

```
magic-skills/                            (marketplace-of-one)
├── .claude-plugin/marketplace.json      marketplace: magickit
├── plugins/magic/                       the plugin
│   ├── .claude-plugin/plugin.json
│   ├── skills/                          refresh, audit, session, think-deep and six more
│   └── README.md
├── guides/
│   ├── CLAUDE.md                        the paste-in macro block
│   └── operator-macros.md               how to install it
├── LICENSE                              MIT
└── README.md
```

## Related

[**SAID**](https://github.com/saidkit/said-skills) — the Scope → Act → Inspect → Debrief feature workflow. MagicKit is independent of it, but `session` was built against SAID's artifact layout (`docs/working/<feature>/`, ADRs, task logs) and is sharper on a SAID project. (Precedent/decision-record search now ships in SAID as `said:precedent`.)

## Contributing

Validate before opening a PR:

```bash
claude plugin validate .
claude plugin validate --strict ./plugins/magic
claude plugin validate --strict ./plugins/think
```

## License

MIT — see [LICENSE](LICENSE).
