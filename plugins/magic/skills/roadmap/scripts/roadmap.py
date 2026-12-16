#!/usr/bin/env python3
"""roadmap.py - read and change one roadmap file in the todo list profile of todo-md/2.

Operations: new, next, add, state, move, check, fix, archive. The caller gives the words; this script writes the
ids, authors, stamps, boxes and indents. Only the lines of an operation change; every other byte stays. After every
write the file is checked and every finding printed. A write that would add an error the file did not have is
refused and the file is left as it was. It reads the file through the bundled todo_md package, uses the standard
library only, and never commits.

Exit codes: 0 done (or `check` found no error), 1 refused (or `check` found an error), 2 a usage or read error.
"""
import argparse
import collections
import datetime
import os
import sys
import time

sys.dont_write_bytecode = True  # the skill folder stays as installed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import todo_md  # noqa: E402

STATE_CHARS = {"open": " ", "started": "+", "done": "X"}


class Refused(Exception):
    pass


class Unreadable(Exception):
    pass


def today():
    return os.environ.get("ROADMAP_TODAY") or datetime.date.today().isoformat()


def lead(s):
    i = 0
    while i < len(s) and s[i] == " ":
        i += 1
    return i


def author_word(name):
    word = todo_md.AUTHOR_LEAD + (name or todo_md.AGENT)
    if not todo_md.is_author(word):
        raise Refused("`%s` is no author name: a letter, then letters, digits, `-` or `_`" % name)
    return word


# ---------------------------------------------------------------- the file

class Doc(object):
    """One file's lines as written: each keeps its `\\r`; the last is '' when the file ends with a newline."""

    def __init__(self, path, lines=None, bom=False):
        self.path, self.bom = path, bom
        if lines is None:
            try:
                with open(path, encoding="utf-8", newline="") as fh:
                    raw = fh.read()
            except (OSError, UnicodeDecodeError) as e:
                raise Unreadable("%s: %s" % (path, e)) from None
            self.bom = raw.startswith("﻿")
            lines = (raw[1:] if self.bom else raw).split("\n")
        self.lines = lines
        self.cr = "\r" if sum(ln.endswith("\r") for ln in lines) * 2 > len(lines) else ""
        self.result = todo_md.read(self.text(), "todo")

    def text(self):
        return ("﻿" if self.bom else "") + "\n".join(self.lines)

    def with_lines(self, lines):
        return Doc(self.path, lines, self.bom)

    def body(self, n):
        """Line `n` (1-based) without its `\\r`."""
        return self.lines[n - 1].rstrip("\r")

    @property
    def entries(self):
        return self.result["entries"]

    def errors(self):
        return collections.Counter(f["code"] for f in self.result["findings"] if f["severity"] != "warn")

    def require_format(self):
        if self.result["format"] != todo_md.FORMAT:
            raise Refused("%s is not a %s file (format: %s); no conversion is offered" % (self.path, todo_md.FORMAT, self.result["format"]))

    def ids(self):
        return {w for ln in self.lines for w in todo_md.words_of(ln) if todo_md.is_id(w)}

    def name_of(self, e):
        return todo_md.item_id_of(e["text"]) or e["id"] or "line %d" % e["line"]

    def find(self, ref):
        """The one entry `ref` names: its `@` id, or the item id its text opens with."""
        if ref.startswith("@"):
            hits = [e for e in self.entries if e["id"] == ref]
        else:
            hits = [e for e in self.entries if todo_md.item_id_of(e["text"]) == ref]
        if not hits:
            raise Refused("no entry is named `%s`" % ref)
        if len(hits) > 1:
            raise Refused("`%s` names %d entries, on lines %s; name one by its @ id" % (ref, len(hits), ", ".join(str(e["line"]) for e in hits)))
        return hits[0]

    def span(self, e):
        """(first, last) line of entry `e` with everything nested under it."""
        n, indent, last = e["line"], lead(self.body(e["line"])), e["line"]
        k = n + 1
        while k <= len(self.lines):
            s = self.body(k)
            if s.strip() and lead(s) <= indent:
                break
            if s.strip():
                last = k
            k += 1
        return n, last

    def inside(self, e):
        first, last = self.span(e)
        return [x for x in self.entries if first < x["line"] <= last]

    def headings(self):
        """[(line, level, title)] of the H1 and H2 headings."""
        out = []
        for sec in self.result["sections"]:
            if sec["title"] or sec.get("line"):
                if self.body(sec["line"]).startswith("# "):
                    out.append((sec["line"], 1, sec["title"]))
            for sub in sec.get("subsections", []):
                out.append((sub["line"], 2, sub["title"]))
        return sorted(set(out))

    def section_end(self, name):
        """The line after which an entry lands at the end of section `name` (`H1`, `H2` or `H1/H2`)."""
        heads = self.headings()
        if name:
            parts = name.split("/", 1)
            if len(parts) == 2:
                h1 = [h for h in heads if h[1] == 1 and h[2] == parts[0]]
                hits = [h for h in heads if h[1] == 2 and h[2] == parts[1] and h1 and h[0] > h1[0][0]
                        and not any(x[1] == 1 and h1[0][0] < x[0] < h[0] for x in heads)]
            else:
                hits = [h for h in heads if h[2] == name]
            if not hits:
                raise Refused("no section is named `%s`; the sections: %s" % (name, ", ".join(h[2] for h in heads) or "none"))
            if len(hits) > 1:
                raise Refused("`%s` names %d sections; name it as `<section>/<subsection>`" % (name, len(hits)))
            start = hits[0][0]
        elif heads:
            start = heads[-1][0]
        else:
            start = 0
        stop = next((h[0] for h in heads if h[0] > start), len(self.lines) + 1)
        last = start
        for k in range(start + 1, stop):
            if self.body(k).strip():
                last = k
        if start == 0 and self.result["format"]:
            last = max(last, self.front_end())
        return last, (self.body(start)[2:].strip() if start else "the file")

    def front_end(self):
        if self.lines and self.body(1) == "---":
            for k in range(2, len(self.lines) + 1):
                if self.body(k) == "---":
                    return k
        return 0

    def place(self, after=None, under=None, section=None):
        """(the line after which new lines go, their indent, where in words)."""
        if after or under:
            e = self.find(after or under)
            indent = lead(self.body(e["line"])) + (2 if under else 0)
            return self.span(e)[1], indent, "%s %s" % ("under" if under else "after", self.name_of(e))
        last, title = self.section_end(section)
        return last, 0, "at the end of %s" % title


def new_ids(taken, count):
    ms, out = int(time.time() * 1000), []
    while len(out) < count:
        ident = "@%d" % ms
        if ident not in taken and len(ident) == todo_md.ID_DIGITS + 1:
            taken.add(ident)
            out.append(ident)
        ms += 1
    return out


def entry_line(indent, char, text, author, ident, priority=""):
    words = ["[%s]" % today()] + (["[#%s]" % priority] if priority else []) + [text, author, ident]
    return " " * indent + "- [%s] " % char + " ".join(words)


def check_text(text):
    if not text.strip() or "\n" in text or "\r" in text:
        raise Refused("an entry's text is one non-empty line")
    return " ".join(text.split())


# ---------------------------------------------------------------- one line

def split_line(ln):
    cr = "\r" if ln.endswith("\r") else ""
    return (ln[:-1] if cr else ln), cr


def set_box(ln, char):
    body, cr = split_line(ln)
    bx = todo_md.box_of(body)
    return body[:bx[3]] + char + body[bx[3] + 1:] + cr


def set_tail(ln, author=None, ident=None):
    """The line with its author (and id when given) written at the end of its text; other bytes kept."""
    body, cr = split_line(ln)
    bx = todo_md.box_of(body)
    pre, text = body[:bx[4]], body[bx[4]:]
    old_id, old_au = todo_md.trailing_id(text), todo_md.trailing_author(text)
    tail = [author or old_au] + [ident or old_id]
    core = todo_md.without_tail(text)
    return pre + " ".join([w for w in [core] + tail if w]) + cr


def fix_line(ln, author):
    """(the box line with `[x]` as `[X]` and a missing author written, whether it still needs an id)."""
    body, cr = split_line(ln)
    bx = todo_md.box_of(body)
    if bx is None:
        return ln, False
    text, out = bx[2], ln
    if bx[1] == "x":
        out = set_box(out, "X")
    words = todo_md.words_of(text)
    need_author = not any(todo_md.author_start(w) for w in words)
    need_id = not any(todo_md.id_start(w) for w in words)
    if need_author:
        out = set_tail(out, author)
    return out, need_id


# ---------------------------------------------------------------- writing

def write(doc, lines, done, dry_run, extra=None):
    """Check the new lines against the old file, then write them; refuse when an error is new."""
    new = doc.with_lines(lines)
    grown = new.errors() - doc.errors()
    if grown:
        bad = [f for f in new.result["findings"] if f["code"] in grown]
        raise Refused("the write would add %s; the file is left as it was\n%s" % (", ".join(sorted(grown)), findings_text(new.path, bad)))
    if extra:
        extra_doc, extra_old = extra
        grown = extra_doc.errors() - extra_old
        if grown:
            raise Refused("the archive file would get %s" % ", ".join(sorted(grown)))
    if dry_run:
        print("dry run, nothing written:")
        print(new.text())
        return new
    if extra:
        save(extra[0])
    save(new)
    print("%s: %s" % (doc.path, done))
    report(new)
    return new


def save(doc):
    path = doc.path
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(doc.text())
    if os.path.exists(path):
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)


def findings_text(path, findings):
    return "\n".join("%s:%d: %s %s: %s" % (path, f["line"], "warning" if f["severity"] == "warn" else "error", f["code"], f["message"])
                     for f in findings)


def report(doc):
    fs = doc.result["findings"]
    errors = sum(1 for f in fs if f["severity"] != "warn")
    print("check: %d errors, %d warnings" % (errors, len(fs) - errors))
    if fs:
        print(findings_text(doc.path, fs))
    return errors


# ---------------------------------------------------------------- operations

def op_check(a):
    doc = Doc(a.file)
    return 1 if report(doc) else 0


def op_next(a):
    doc = Doc(a.file)
    doc.require_format()
    for title, state in (("started", "wip"), ("open", "open")):
        group = [e for e in doc.entries if e["state"] == state]
        print("%s (%d):" % (title, len(group)))
        for e in group:
            print("  %d: %s" % (e["line"], doc.body(e["line"])))
            for s in e["sub_bullets"]:
                print("  %d: %s" % (s["line"], doc.body(s["line"])))
    return 0


def op_add(a):
    doc = Doc(a.file)
    doc.require_format()
    texts = [check_text(t) for t in a.text]
    if a.note and len(texts) > 1:
        raise Refused("--note goes with one --text")
    if a.priority and a.priority not in todo_md.PRIORITY_LETTERS:
        raise Refused("a priority is A, B or C")
    at, indent, where = doc.place(a.after, a.under, a.section)
    au = author_word(a.author)
    new = []
    for text, ident in zip(texts, new_ids(doc.ids(), len(texts))):
        new.append(entry_line(indent, " ", text, au, ident, a.priority or "") + doc.cr)
        new.extend(" " * (indent + 2) + "- " + check_text(n) + doc.cr for n in a.note)
    lines = doc.lines[:at] + new + doc.lines[at:]
    write(doc, lines, "%d added %s, from line %d" % (len(texts), where, at + 1), a.dry_run)
    return 0


def op_state(a):
    doc = Doc(a.file)
    doc.require_format()
    e = doc.find(a.ref)
    n = e["line"]
    lines = list(doc.lines)
    lines[n - 1] = set_tail(set_box(lines[n - 1], STATE_CHARS[a.state]), author_word(a.author))
    notes = []
    if a.evidence:
        if a.state != "done":
            raise Refused("evidence goes with `done`")
        notes.append(" " * (lead(doc.body(n)) + 2) + "- done: [%s] %s" % (today(), check_text(a.evidence)) + doc.cr)
    lines = lines[:n] + notes + lines[n:]
    told = ["%s set to %s" % (doc.name_of(e), a.state)]
    if a.state == "done":
        still = [x for x in doc.inside(e) if x["state"] != "done"]
        if still:
            told.append("it was closed over open entries: %s" % ", ".join("%s (line %d)" % (doc.name_of(x), x["line"]) for x in still))
        parent = parent_of(doc, e)
        if parent and parent["state"] != "done" and all(x["state"] == "done" or x is e for x in doc.inside(parent)):
            told.append("every entry under %s (line %d) is now closed; it can be closed, and is left open" % (doc.name_of(parent), parent["line"]))
    write(doc, lines, "; ".join(told), a.dry_run)
    return 0


def parent_of(doc, e):
    indent = lead(doc.body(e["line"]))
    best = None
    for x in doc.entries:
        if x["line"] < e["line"] and lead(doc.body(x["line"])) < indent and doc.span(x)[1] >= e["line"]:
            best = x
    return best


def op_move(a):
    doc = Doc(a.file)
    doc.require_format()
    e = doc.find(a.ref)
    first, last = doc.span(e)
    target = a.after or a.under
    if target:
        t = doc.find(target)
        if first <= t["line"] <= last:
            raise Refused("%s cannot move under or after itself" % doc.name_of(e))
    block = doc.lines[first - 1:last]
    rest = doc.with_lines(doc.lines[:first - 1] + doc.lines[last:])
    at, indent, where = rest.place(a.after, a.under, a.section)
    delta = indent - lead(doc.body(first))
    moved = []
    for ln in block:
        if not ln.strip():
            moved.append(ln)
        elif delta >= 0:
            moved.append(" " * delta + ln)
        elif ln[:-delta].strip(" "):
            raise Refused("line %s cannot lose %d columns of indent" % (ln.strip(), -delta))
        else:
            moved.append(ln[-delta:])
    lines = rest.lines[:at] + moved + rest.lines[at:]
    write(doc, lines, "%s (%d lines) moved %s" % (doc.name_of(e), len(block), where), a.dry_run)
    return 0


def op_fix(a):
    doc = Doc(a.file)
    doc.require_format()
    au = author_word(a.author)
    lines, fixed, want_ids = list(doc.lines), [], []
    for e in doc.entries:
        out, need_id = fix_line(lines[e["line"] - 1], au)
        if out != lines[e["line"] - 1] or need_id:
            lines[e["line"] - 1] = out
            fixed.append(e["line"])
            if need_id:
                want_ids.append(e["line"])
    for n, ident in zip(want_ids, new_ids(doc.ids(), len(want_ids))):
        lines[n - 1] = set_tail(lines[n - 1], None, ident)
    if not fixed:
        print("%s: nothing a script can fill" % doc.path)
        report(doc)
        return 0
    write(doc, lines, "%d lines filled in (ids, authors, `[X]`); every other finding is left for a person" % len(fixed), a.dry_run)
    return 0


def op_archive(a):
    doc = Doc(a.file)
    doc.require_format()
    if a.refs:
        targets = [doc.find(r) for r in a.refs]
    else:
        targets = [e for e in doc.entries if e["state"] == "done" and lead(doc.body(e["line"])) == 0]
    if not targets:
        print("%s: no closed entry to archive" % doc.path)
        return 0
    spans = sorted({doc.span(e) for e in targets})
    for e in targets:
        if e["state"] != "done":
            raise Refused("%s (line %d) is not closed" % (doc.name_of(e), e["line"]))
        still = [x for x in doc.inside(e) if x["state"] != "done"]
        if still:
            raise Refused("%s has an open box under it: %s; nothing is archived" % (
                doc.name_of(e), ", ".join("%s (line %d)" % (doc.name_of(x), x["line"]) for x in still)))
    for (f1, l1), (f2, l2) in zip(spans, spans[1:]):
        if f2 <= l1:
            raise Refused("two named entries overlap (lines %d and %d); name the outer one" % (f1, f2))
    moved, keep, k = [], [], 1
    for first, last in spans:
        keep.extend(doc.lines[k - 1:first - 1])
        cut = lead(doc.body(first))
        moved.extend(ln[cut:] if ln.strip() else ln for ln in doc.lines[first - 1:last])
        k = last + 1
    keep.extend(doc.lines[k - 1:])
    stem, ext = os.path.splitext(doc.path)
    apath = stem + "-archive" + (ext or ".md")
    heading = "# Archived %s" % today()
    if os.path.exists(apath):
        old = Doc(apath)
        old.require_format()
        alines, old_errors = list(old.lines), old.errors()
    else:
        alines, old_errors = ["---", "format: todo-md/2", "---", ""], collections.Counter()
        alines = [ln + doc.cr for ln in alines[:-1]] + [""]
    while alines and alines[-1] == "":
        alines.pop()
    heads = [ln.rstrip("\r") for ln in alines if ln.startswith("# ")]
    if not heads or heads[-1] != heading:
        alines.append(heading + doc.cr)
    alines.extend(ln if ln.endswith("\r") or not doc.cr else ln + doc.cr for ln in moved)
    alines.append("")
    archive_doc = Doc(apath, alines, False)
    write(doc, keep, "%d entries (%d lines) moved to %s under `%s`" % (len(spans), len(moved), apath, heading), a.dry_run,
          extra=(archive_doc, old_errors))
    return 0


def op_new(a):
    if os.path.exists(a.file):
        raise Refused("%s exists; `new` writes only a new file" % a.file)
    try:
        with open(a.draft, encoding="utf-8") as fh:
            draft = fh.read().split("\n")
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable("%s: %s" % (a.draft, e)) from None
    if not draft or draft[0].strip() != "---":
        draft = ["---", "format: %s" % todo_md.FORMAT, "---"] + draft
    if draft[-1] != "":
        draft.append("")
    au = author_word(a.author)
    lines, want = [], []
    for ln in draft:
        bx = todo_md.box_of(ln)
        if bx is not None and not todo_md.find_stamp(bx[2]):
            ln = ln[:bx[4]] + "[%s] " % today() + ln[bx[4]:]
        if bx is not None:
            ln, need_id = fix_line(ln, au)
            if need_id:
                want.append(len(lines))
        lines.append(ln)
    for i, ident in zip(want, new_ids(set(), len(want))):
        lines[i] = set_tail(lines[i], None, ident)
    empty = Doc(a.file, ["---", "format: %s" % todo_md.FORMAT, "---", ""])
    write(empty, lines, "created", a.dry_run)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="roadmap.py", description="Read and change one todo-md/2 roadmap file.")
    sub = p.add_subparsers(dest="op")
    for name in ("check", "next"):
        sub.add_parser(name).add_argument("file")
    s = sub.add_parser("add")
    s.add_argument("file")
    s.add_argument("--text", action="append", required=True)
    s.add_argument("--note", action="append", default=[])
    s.add_argument("--priority")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--after")
    g.add_argument("--under")
    g.add_argument("--section")
    s = sub.add_parser("state")
    s.add_argument("file")
    s.add_argument("ref")
    s.add_argument("state", choices=sorted(STATE_CHARS))
    s.add_argument("--evidence")
    s = sub.add_parser("move")
    s.add_argument("file")
    s.add_argument("ref")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--after")
    g.add_argument("--under")
    g.add_argument("--section")
    s = sub.add_parser("fix")
    s.add_argument("file")
    s = sub.add_parser("archive")
    s.add_argument("file")
    s.add_argument("refs", nargs="*")
    s = sub.add_parser("new")
    s.add_argument("file")
    s.add_argument("--from", dest="draft", required=True)
    for name, sp in sub.choices.items():
        if name not in ("check", "next"):
            sp.add_argument("--author", help="who asked for this write; `agent` when no person did")
            sp.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    if not a.op:
        p.print_usage(sys.stderr)
        return 2
    try:
        return globals()["op_" + a.op](a)
    except Refused as e:
        print("refused: %s" % e)
        return 1
    except Unreadable as e:
        print("not readable: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
