# The lane's run commands: plain targets, no build step. Run from this folder. They need the private docs/ link.
# The gate commands are named once, in the lane's stack ADR (Commands).

# The scan for internal names is the installed said plugin's script. SAID_PLUGIN names another copy of that plugin: the
# folder that holds its skills/, for a machine or a CI job where the plugin is not installed.
SAID_PLUGIN ?=
FIND_SAID = import json, sys; found = [p for p in json.load(sys.stdin) if p["id"].startswith("said@")]; \
	found.sort(key=lambda p: not p.get("enabled")); print((found[0].get("readFromFolder") or found[0]["installPath"]) if found else "")

# The checkout under test is this one, also in a linked worktree.
MAGIC_SKILLS_ROOT ?= $(CURDIR)
export MAGIC_SKILLS_ROOT

.PHONY: help test test-all validate scan check

help:
	@echo "make test UNIT=<plugin>/<unit>   one unit's checks (UNIT=lane for the lane's own)"
	@echo "make test-all                    every unit's checks"
	@echo "make validate                    claude plugin validate --strict for each plugin under plugins/"
	@echo "make scan                        the shipped text against docs/qa/self-contained.txt, by the said plugin's script"
	@echo "                                 (SAID_PLUGIN=<folder> where the plugin is not installed)"
	@echo "make check                       validate, scan, then test-all"

# A unit's checks are its harness.sh, or a package of unittest where it has been moved to one.
test:
	@if [ -z "$(UNIT)" ]; then \
		echo "usage: make test UNIT=<plugin>/<unit>   (for example UNIT=magic/ruled; UNIT=lane for the lane's own checks)" >&2; \
		exit 2; \
	fi; \
	d="docs/evaluation/$(UNIT)"; \
	if [ -f "$$d/harness.sh" ]; then bash "$$d/harness.sh"; \
	elif [ -f "$$d/__init__.py" ]; then python3 -B -m unittest discover -s "$$d" -t docs/evaluation; \
	else echo "make: no harness.sh and no unittest package in $$d" >&2; exit 2; fi

test-all:
	@n=0; bad=""; for f in docs/evaluation/*/harness.sh docs/evaluation/*/*/harness.sh \
			docs/evaluation/*/__init__.py docs/evaluation/*/*/__init__.py; do \
		[ -f "$$f" ] || continue; u="$${f#docs/evaluation/}"; u="$${u%/*}"; n=$$((n + 1)); \
		echo "== $$u"; $(MAKE) --no-print-directory test UNIT="$$u" || bad="$$bad $$u"; \
	done; \
	[ $$n -gt 0 ] || { echo "make test-all: no unit with checks under docs/evaluation" >&2; exit 2; }; \
	[ -z "$$bad" ] || { echo "failed:$$bad" >&2; exit 1; }; echo "$$n units ok"

validate:
	@set -e; for p in plugins/*/; do \
		claude plugin validate --strict "./$${p%/}"; \
	done

scan:
	@said="$(SAID_PLUGIN)"; [ -n "$$said" ] || said="$$(claude plugin list --json | python3 -c '$(FIND_SAID)')"; \
	script="$$said/skills/review-qa/self_contained.py"; \
	if [ ! -f "$$script" ]; then \
		echo "make scan: the said plugin's self_contained.py was not found (looked for $$script). Install the plugin, or add SAID_PLUGIN=<the folder that holds its skills/>" >&2; \
		exit 2; \
	fi; \
	echo "python3 -B $$script --root . --patterns docs/qa/self-contained.txt"; \
	python3 -B "$$script" --root . --patterns docs/qa/self-contained.txt

check:
	$(MAKE) validate
	$(MAKE) scan
	$(MAKE) test-all
