#!/usr/bin/env python3
"""Rulings lists: print them, check them, and find the operator's words in a session transcript.

  rulings.py list <list|folder>        print every entry line of one list, with file and line
  rulings.py pending [<list|folder>]   print every `pending` line, with file and line
  rulings.py check [<list|folder>]     check entry lines, links and arrows; ends with one result line
  rulings.py home <home>               exit 0 when a home opens, 1 when it does not
  rulings.py find ...                  read a session transcript (see `find --help`)
  rulings.py unverified <document> ... fill a ruling document with words the lookup cannot confirm, and mark it so
  rulings.py edit <list|folder> <id> --text <words> ...  change a ruling in its line and its document, or in neither

Options for every command: --root <dir>. Paths written in a list resolve from the root, else from the list's
own folder. The root defaults to the git root of the current folder, else the current folder; no git is needed.
With no target, `pending` and `check` read the lists under the current folder. Symbolic links are not followed
while walking; a named target is read wherever it points. A folder holding `.rulings-ignore` is skipped, with
everything under it, and each skipped folder is printed; a path named on the command line is still read.

A list is a file named `rulings.md` whose first line starting with `- ` is an entry; a title and a format line
may come before it. One entry per line:

  - WR-<unix-seconds>[-n] - <who>, <status>: <ruling> [<evidence>]

and, once marked, ` -> <home>[, <home>]` on `landed` or ` -> <WR-id>` on `superseded`. A bracket that ends the
ruling is its evidence: every item is a path (an optional `:12`, `:12-18` or `:12 to :18`, an optional `#anchor`;
a backticked path may carry a label) and every path must open. A bracket inside the text is text. An entry the
grammar does not read (a broken id, no status, an arrow not written ` -> `, an evidence item that is not a path,
or a bulleted line that starts like an entry) is MALFORMED and fails the check. Any other bullet or numbered line of a
file named `rulings.md` is a hand-written line: `list` and `check` show it with what is wrong and the id it would take.
"""
import argparse
import json
import os
import subprocess
import tempfile
import sys
import time

LIST_NAME = "rulings.md"
IGNORE_MARK = ".rulings-ignore"
STATUSES = ("pending", "landed", "rejected", "superseded")
TEXT_LIMIT = 160
TITLE_LIMIT = 50
POINT_LIMIT = 100
PROPOSAL_LIMIT = 500  # a longer question is written as points
SECTION_WORDS = (("If it turns out wrong", 12), ("Not settled", 10))
QUESTION_WORDS = 12
EDIT_PART = "The edit"  # quotes the messages that ordered a change of the ruling
DOC_PARTS = ("The question", "The operator's ask", "The operator's message", EDIT_PART, "The ruling", "Evidence",
             "If it turns out wrong", "Not settled")
ROLE_WORDS = ("operator", "pm", "assistant", "user")  # <who> names a person; these name a role
DOC_TAG = "-ruling-"


class Malformed(Exception):
    pass


# --- root and discovery ---------------------------------------------------------------------------------

def root_dir(explicit):
    if explicit:
        return os.path.realpath(explicit)
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return os.path.realpath(r.stdout.strip())
    except OSError:
        pass
    return os.path.realpath(os.getcwd())


def read_lines(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return [ln[:-1] if ln.endswith("\r") else ln for ln in f.read().split("\n")]
    except OSError:
        return None


def entry_like(line):
    """A bulleted line that reads as an attempted entry: `-` then, after spaces, `WR` in any case."""
    if not line.startswith("-"):
        return False
    rest = line[1:].lstrip(" \t")
    return rest[:2].upper() == "WR"


def is_list(path):
    if os.path.basename(path) != LIST_NAME:
        return False
    lines = read_lines(path)
    if not lines:
        return False
    for ln in lines:
        if ln.startswith("-"):
            return entry_like(ln)
    return False


def hand_bullet(line):
    """(the bullet, the text after it) of a top-level bullet or numbered line that is no attempted entry, else None."""
    if entry_like(line):
        return None
    k = 1 if line[:1] in ("-", "*", "+") else 0
    if not k:
        while line[k:k + 1].isascii() and line[k:k + 1].isdigit():
            k += 1
        k = k + 1 if k and line[k:k + 1] in (".", ")") else 0
    return (line[:k], line[k:].strip()) if k and line[k:k + 1] in (" ", "\t") and line[k:].strip() else None


def has_hand_lines(path):
    return os.path.basename(path) == LIST_NAME and any(hand_bullet(ln) for ln in read_lines(path) or [])


def is_shown(path):
    """A list, or a file named as one that holds hand-written lines."""
    return is_list(path) or has_hand_lines(path)


def walk(top, honour_top_marker, pick=is_list):
    """Lists under top and the folders skipped by a marker. Symbolic links are not followed."""
    lists, skipped = [], []
    for d, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        if IGNORE_MARK in files and (honour_top_marker or d != top):
            skipped.append(d)
            dirs[:] = []
            continue
        if LIST_NAME in files:
            p = os.path.join(d, LIST_NAME)
            if not os.path.islink(p) and pick(p):
                lists.append(p)
    return lists, skipped


def select(target, pick=is_list):
    """(lists, skipped) for a named target or, with none, the current folder's tree."""
    if target is None:
        return walk(os.getcwd(), True, pick)
    if os.path.isdir(target):
        return walk(target, False, pick)
    if os.path.isfile(target):
        return ([target] if pick(target) else []), []
    return [], []


def shown(path):
    """A path as printed: relative to the current folder when below it."""
    cwd = os.path.realpath(os.getcwd())
    real = os.path.realpath(path) if os.path.exists(path) else path
    for base, p in ((cwd, real), (os.path.abspath(os.getcwd()), os.path.abspath(path))):
        if p == base:
            return "."
        if p.startswith(base + os.sep):
            return p[len(base) + 1:]
    return path


# --- the line grammar -----------------------------------------------------------------------------------

def parse_id(s):
    """`WR-<10 digits>[-<digits>]` at the start of s -> (id, rest), else None."""
    if not s.startswith("WR-") or len(s) < 13 or not (s[3:13].isascii() and s[3:13].isdigit()):
        return None
    j = 13
    if s[j:j + 1] == "-" and s[j + 1:j + 2].isdigit() and s[j + 1:j + 2].isascii():
        k = j + 1
        while k < len(s) and s[k].isascii() and s[k].isdigit():
            k += 1
        j = k
    if j < len(s) and s[j] not in " \t":
        return None
    return s[:j], s[j:]


def strip_lines(item):
    """Drop a line suffix: `:12`, `:12-18`, `:12 to :18`."""
    for sep in (" to :", " to "):
        k = item.find(sep)
        if k >= 0 and item[k + len(sep):].strip().isdigit():
            item = item[:k]
            break
    i = item.rfind(":")
    if i > 0:
        tail = item[i + 1:]
        parts = tail.split("-", 1)
        if all(p.isdigit() for p in parts):
            item = item[:i]
    return item.strip()


def path_of(item):
    """The path an evidence item or home names (line suffix and `#anchor` dropped), or None when the item is broken:
    empty, an unclosed backtick, or only dots and slashes."""
    item = item.strip()
    if item.startswith("`"):
        k = item.find("`", 1)
        if k <= 1:
            return None
        item = item[1:k]
    elif "`" in item:
        return None
    p = strip_lines(item).split("#", 1)[0].strip()
    if not p or not p.strip("./") or p.startswith("-"):
        return None
    return p


def final_bracket(text):
    """(text without it, [paths]) when the text ends in a bracket; (text, []) when it does not.
    The final bracket is the evidence: every item must be a path, else the entry is MALFORMED."""
    t = text.rstrip()
    if not t.endswith("]"):
        return text, []
    depth, k = 0, len(t) - 1
    while k >= 0:
        if t[k] == "]":
            depth += 1
        elif t[k] == "[":
            depth -= 1
            if depth == 0:
                break
        k -= 1
    if k < 0:
        raise Malformed("the final ']' has no '['")
    inner = t[k + 1:-1]
    if "[" in inner or "]" in inner:
        raise Malformed("a bracket inside the evidence bracket")
    items = inner.replace(";", ",").split(",")
    paths = []
    for x in items:
        p = path_of(x)
        if p is None:
            raise Malformed("the evidence item '%s' is not a path" % x.strip())
        paths.append(p)
    return t[:k].rstrip(), paths


def home_path(home):
    """The file a home names: a path with an optional `#anchor` or a section mark (U+00A7) and a section."""
    h = home.strip()
    k = h.find(" \u00a7")
    if k >= 0:
        h = h[:k]
    return path_of(h)


def parse_entry(line):
    """A list line -> dict for an entry, None for a non-entry line; raise Malformed for a broken entry."""
    if not line.startswith("- WR-"):
        if entry_like(line):
            raise Malformed("an entry starts with '- WR-'")
        return None
    body = line[2:].rstrip()
    p = parse_id(body)
    if not p:
        raise Malformed("the id is not WR-<10 digits>[-n]")
    rid, rest = p
    if not rest.startswith(" - "):
        raise Malformed("no ' - ' after the id")
    rest = rest[3:]
    cut = None
    for st in STATUSES:
        k = rest.find(", " + st + ": ")
        if k > 0 and (cut is None or k < cut[0]):
            cut = (k, st)
    if cut is None:
        raise Malformed("no ', <status>: ' with a status of " + ", ".join(STATUSES))
    who = rest[:cut[0]].strip()
    status = cut[1]
    text = rest[cut[0] + len(status) + 4:]
    if not who:
        raise Malformed("no who")
    arrow = None
    if status in ("landed", "superseded"):
        k = text.rfind(" -> ")
        if k >= 0:
            arrow, text = text[k + 4:].strip(), text[:k]
        elif any(a in text for a in ("->", "=>", "\u2192")):
            raise Malformed("a mark's arrow is written ' -> '")
    text, links = final_bracket(text)
    if not text.strip():
        raise Malformed("no ruling text")
    return {"id": rid, "who": who, "status": status, "text": text.strip(), "arrow": arrow, "links": links}


def rows(lists):
    """(list, n, line, entry | None | Malformed) for every entry-shaped or bulleted line after the first entry."""
    out = []
    for p in lists:
        started = False
        for n, ln in enumerate(read_lines(p) or [], 1):
            if not started:
                if not ln.startswith("-"):
                    continue
                started = True
            if not ln.strip():
                continue
            try:
                out.append((p, n, ln, parse_entry(ln)))
            except Malformed as e:
                out.append((p, n, ln, e))
    return out


def bases(root, list_path):
    """Where a path written in a list resolves from: the root, then the list's own folder. Nothing above."""
    return [root, os.path.dirname(os.path.abspath(list_path))]


def inside(root, full):
    """True when a path, normalised without following symlinks, lies under the root."""
    r, f = os.path.normpath(os.path.abspath(root)), os.path.normpath(os.path.abspath(full))
    return f == r or f.startswith(r.rstrip(os.sep) + os.sep)


def resolve(root, list_path, path):
    """The normalised path a written path opens, from the root or the list's folder, else None. Confinement and
    existence are judged on the same normalised path; an absolute path, or one that leaves the root, never opens."""
    if os.path.isabs(path):
        return None
    own = os.path.dirname(os.path.abspath(list_path))
    for b in bases(root, list_path):
        n = os.path.normpath(os.path.abspath(os.path.join(b, path)))
        if (inside(root, n) or inside(own, n)) and os.path.exists(n):
            return n
    return None


def opens(root, list_path, path):
    return resolve(root, list_path, path) is not None


def in_folder(root, list_path, link):
    folder = os.path.realpath(os.path.dirname(list_path))
    for base in bases(root, list_path):
        full = os.path.join(base, link)
        if os.path.exists(full):
            return os.path.dirname(os.path.realpath(full)) == folder
    return False


UNASKED = "Stated by the operator, unasked."
NO_MESSAGE = "Not available: the lookup did not find it."  # in place of a quote of a message that was not found
ASK_PART = "The operator's ask"  # the operator asked, the assistant proposed, the operator ruled
ATTRIBUTION_PARTS = ("The question", ASK_PART, "The operator's message", EDIT_PART)
# Rulings recorded before 2026-10-02 (UTC) predate the rule that a document's two attribution parts hold only quotes;
# they are not rewritten for it, so text outside those quotes only warns. Later rulings FAIL on it.
ATTRIBUTION_FROM = 1790899200


def heading2(ln):
    """The text of a level-2 heading as markdown renders it (up to three leading spaces, closing hashes), else None."""
    s = ln[len(ln) - len(ln.lstrip(" ")):] if len(ln) - len(ln.lstrip(" ")) <= 3 else None
    if s is None or not s.startswith("##") or s.startswith("###") or s[2:3] not in (" ", "\t"):
        return None
    return s[3:].strip().rstrip("#").strip()


POINTS_FOLLOW = "The proposal follows as points; "
NOT_PRINTABLE = POINTS_FOLLOW + "no session record prints it whole."
PRINTS_WHOLE = (POINTS_FOLLOW + "`rulings.py find ", "` prints it whole.")
POINTS = "{{points}}"  # where the agent writes the points


def points_line(s, unverified):
    """True for the fixed line under a long question: its proposal follows as points, and the lookup that prints it. In
    a document whose quote is not verified, the line may say that none does."""
    if s == NOT_PRINTABLE:
        return unverified
    a, b = PRINTS_WHOLE
    if not (s.startswith(a) and s.endswith(b)):
        return False
    args = s[len(a):-len(b)].split(" ")
    return args[0::2] in (["--at", "--session"], ["--at", "--session", "--question"]) and len(args) % 2 == 0 \
        and all(v and all(c.isascii() and (c.isalnum() or c in "-_.") for c in v) for v in args[1::2]) \
        and (parse_id(args[1]) or (None, " "))[1] == ""


def attribution_errors(path):
    """Text written outside the block quotes of the attribution parts, or one of the first two missing. The unasked line is
    allowed, and so is a long question's shape: the fixed line, then its points, nothing after them."""
    out, cur, seen, quoted = [], None, set(), set()
    points = None  # points read under the fixed line
    lines = read_lines(path) or []
    head = lines[:next((k for k, ln in enumerate(lines) if heading2(ln) is not None), len(lines))]
    unverified = QUOTE_BULLET + " not verified" in head
    for ln in lines:
        h = heading2(ln)
        if h is not None:
            cur = h
            seen.add(h)
            continue
        s = ln.strip()
        if cur == "The question" and s:
            if points is None and points_line(s, unverified):
                points = 0
                continue
            head, dot, text = s.partition(". ")
            if points is not None and dot and head == str(points + 1) and 0 < len(text.strip()) <= POINT_LIMIT:
                points += 1
                quoted.add(cur)
                continue
            if points is not None:
                out.append("The question holds a line that is not its next point of at most %d characters: %s"
                           % (POINT_LIMIT, s[:60]))
                continue
        if cur in ATTRIBUTION_PARTS and ln.lstrip(" \t").startswith(">"):
            quoted.add(cur)
            continue
        if not s or cur not in ATTRIBUTION_PARTS:
            continue
        if cur == "The question" and s == UNASKED:
            quoted.add(cur)
            continue
        if cur == "The operator's message" and s == NO_MESSAGE and unverified:
            quoted.add(cur)
            continue
        out.append("%s holds text outside a quote: %s" % (cur, s[:60]))
    if points == 0:
        out.append("The question says that points follow and holds none")
    if "The operator's message" not in seen:
        out.append("The operator's message is missing")
    if "The question" not in seen and ASK_PART not in seen:
        out.append("The question (or The operator's ask) is missing")
    for part in sorted(seen & set(ATTRIBUTION_PARTS) - quoted):
        out.append("%s has no quote" % part)
    return out


def id_seconds(rid):
    """The unix seconds of a ruling id (WR-<seconds>[-n])."""
    return int(rid[3:].split("-", 1)[0])


def unfilled(path):
    """The first fill placeholder left outside the block quotes of a document, else None."""
    for ln in read_lines(path) or []:
        if ln.lstrip().startswith(">"):
            continue
        for ph in PLACEHOLDERS + (POINTS,):
            if ph in ln:
                return ph
    return None


def sections(lines):
    """{heading text: [lines]} for the `## ` sections of a ruling document."""
    out, cur = {}, None
    for ln in lines:
        if ln.startswith("## "):
            cur = ln[3:].strip()
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return out


def outside_code(text):
    """text with its `code spans` removed."""
    parts = text.split("`")
    return "".join(parts[0::2])


def is_path_token(tok):
    tok = tok.strip().strip("`").strip()
    return bool(tok) and not any(c.isspace() for c in tok)


def restated(text, path):
    """The line has the form of a restatement: over a title's cap and within a point's, it holds the one point of its
    ruling document, whose heading is a title of its own."""
    lines = read_lines(path) or []
    points = [ln.partition(". ")[2].strip() for ln in sections(lines).get("The ruling", []) if ln.strip()]
    heading = next((ln.split(": ", 1)[1].strip() for ln in lines if ln.startswith("# Ruling ") and ": " in ln), "")
    return TITLE_LIMIT < len(text) <= POINT_LIMIT and 0 < len(heading) <= TITLE_LIMIT and len(points) == 1 \
        and points[0].rstrip(".") == text.strip().rstrip(".")


def terse_warnings(path):
    """Warnings for the parts of a ruling document the assistant writes: title, points, Evidence, the last two parts."""
    lines = read_lines(path) or []
    out = []
    for ln in lines:
        if ln.startswith("# Ruling ") and ": " in ln:
            title = ln.split(": ", 1)[1].strip()
            if len(title) > TITLE_LIMIT:
                out.append("the title is %d characters, over %d" % (len(title), TITLE_LIMIT))
            break
    secs = sections(lines)
    for name in secs:
        if name not in DOC_PARTS:
            out.append("a section outside the document shape: %s" % name[:40])
    for ln in lines:
        if ln.startswith("## "):
            break
        low = ln.lower()
        if ln.startswith("- ") and ("this session" in low or "in session" in low.split(":", 1)[-1] and not ln.startswith("- Ruled by:")):
            out.append("the header names the session: %s" % ln[:60])
        if ln.startswith("- Question:") and len(ln.split()) - 2 > QUESTION_WORDS:
            out.append("the Question bullet is %d words, over %d" % (len(ln.split()) - 2, QUESTION_WORDS))
    for ln in secs.get("The ruling", []):
        head, dot, rest = ln.partition(". ")
        if not dot or not head.isdigit() or not head.isascii():
            if ln.strip():
                out.append("The ruling holds a line that is not a numbered point: %s" % ln.strip()[:50])
            continue
        if len(rest.strip()) > POINT_LIMIT:
            out.append("ruling point %s is %d characters, over %d" % (head, len(rest.strip()), POINT_LIMIT))
        bare = outside_code(rest)
        k = bare.find("(")
        if k >= 0 and bare.find(")", k) > k:
            out.append("ruling point %s holds a parenthetical" % head)
    for ln in secs.get("Evidence", []):
        s = ln.strip()
        if not s or s.startswith(">"):
            continue
        if s.startswith("- "):
            s = s[2:]
        toks = []
        for chunk in s.split(","):
            toks.extend(chunk.split(" and "))
        if not all(is_path_token(x) for x in toks):
            out.append("an Evidence line is not paths only: %s" % s[:60])
    for name, cap in SECTION_WORDS:
        body = [x for x in secs.get(name, []) if x.strip()]
        if len(body) > 1:
            out.append("'%s' is more than one line" % name)
        n = sum(len(x.split()) for x in body)
        if n > cap:
            out.append("'%s' is %d words, over %d" % (name, n, cap))
    return out


# --- the transcript lookup ------------------------------------------------------------------------------

SENT_BY_HAND = ("typed", "queued")  # labels of a person's prompt; none is needed
HOST_KEY, HOST_KEY_SINCE = "turnAttributionKey", (2, 1, 319)  # on what a host itself sends; first version seen to store it
SCRIPT_SENT = "a prompt a script sent"
LATER_FROM = 101  # first suffix of a later-counted message beside older ones
QUESTION_TOOL = "AskUserQuestion"
TOOL_OUTPUT = "tool output"


class Refused(Exception):
    """A refusal: why, and the next step to take."""
    def __init__(self, why, step):
        super().__init__("%s; next: %s" % (why, step))


QUOTE_UNVERIFIED = "write the words with `rulings.py unverified`, which marks them as not verified"


def project_key(path):
    return "".join(c if c.isalnum() or c == "-" else "-" for c in path)


def real_home():
    """The running user's home folder from the system user database; the environment cannot move it."""
    import pwd
    return pwd.getpwuid(os.getuid()).pw_dir


def store_root():
    """Claude Code's transcript store: <home>/.claude/projects. CLAUDE_CONFIG_DIR and HOME are ignored, so a
    relocated config folder is not supported and the environment cannot point the lookup at another store."""
    return os.path.join(real_home(), ".claude", "projects")


def in_store(path):
    """True when a path, symlinks resolved, lies inside Claude Code's transcript store."""
    s, p = os.path.realpath(store_root()), os.path.realpath(path)
    return p.startswith(s.rstrip(os.sep) + os.sep)


def project_dir(explicit, root, session=None):
    """The store folder of this project: the one named (it must lie in the store), else the nearest folder for the
    working folder, the root or one of their parents; with a session id, the nearest such folder holding it."""
    base, tried = store_root(), []
    for start in (os.path.abspath(os.getcwd()), os.path.realpath(os.getcwd()), root):
        p = start
        while p and p not in tried:
            tried.append(p)
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
    never = {os.path.realpath(real_home()), os.path.realpath(os.sep)}  # too wide to be one project
    never_keys = {project_key(p) for p in never} | {project_key(real_home()), project_key(os.sep)}
    if explicit:
        if os.path.isdir(explicit) and os.path.basename(os.path.realpath(explicit)) in never_keys:
            raise Refused("%s is the home folder's or the root's store folder, not a project's" % explicit,
                          "run from the project's folder and leave --project-dir out")
        if not in_store(explicit):
            raise Refused("%s is outside Claude Code's transcript store (%s); only the store is read"
                          % (explicit, store_root()), "name this project's folder in that store")
        if os.path.isdir(explicit) and os.path.basename(os.path.realpath(explicit)) not in {project_key(p) for p in tried}:
            raise Refused("%s is not this project's folder in Claude Code's store" % explicit,
                          "run from that project's folder, or leave --project-dir out")
        return explicit
    tried = [p for p in tried if os.path.realpath(p) not in never]
    found = [os.path.join(base, project_key(p)) for p in tried if os.path.isdir(os.path.join(base, project_key(p)))]
    if session:
        held = [d for d in found if os.path.isfile(os.path.join(d, session + ".jsonl"))]
        if held:
            return held[0]
    if found:
        return found[0]
    if os.path.realpath(os.getcwd()) in never:
        raise Refused("the home folder or the root is not a project", "run from the project's folder")
    return os.path.join(base, project_key(os.path.abspath(os.getcwd())))


def epoch(ts):
    import datetime
    try:
        d = datetime.datetime.strptime((ts or "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return int(d.replace(tzinfo=datetime.timezone.utc).timestamp())


def iso_of(seconds):
    import datetime
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(path):
    out = []
    for ln in read_lines(path) or []:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


PASTE = "<pasted_content"


def paste_blocks(text, as_before=False):
    """[(start, content start, content end, end)] of the pasted blocks of a text. A block opens at a tag that carries
    an id and closes only at the closing tag with the same id; one with no such tag runs to the end. A tag with no id
    is text, and so is any tag inside a block or inside the citations a host appends. `as_before`: the blocks as they
    were read when the ids already written were counted (a tag with no id opened one too)."""
    out, i = [], 0
    while True:
        k = text.find(PASTE, i)
        if k < 0:
            return out
        c = -1 if as_before else text.find(CITATIONS, i, k)
        e = text.find(CITATIONS_END, c) if c >= 0 else -1
        if e >= 0:
            i = e
            continue
        g = text.find(">", k)
        head = text[k:g + 1] if g >= 0 else ""
        q = head.find('id="')
        pid = head[q + 4:head.find('"', q + 4)] if q >= 0 and head.find('"', q + 4) > 0 else None
        if not pid and not as_before:
            i = k + len(PASTE)
            continue
        close = '</pasted_content id="%s">' % pid if pid else None
        e = text.find(close, g + 1) if (close and g >= 0) else -1
        if e < 0:
            return out + [(k, g + 1 if g >= 0 else len(text), len(text), len(text))]
        i = e + len(close)
        out.append((k, g + 1, e, i))


def outside_pastes(text, as_before=False):
    """The text, same length, with every pasted block blanked out by NULs: what a tag or an opening line is looked for
    in, since a tag inside a paste is text."""
    out, i = [], 0
    for start, _, _, end in paste_blocks(text, as_before):
        out.append(text[i:start] + "\0" * (end - start))
        i = end
    return "".join(out) + text[i:]


def without_paste_tags(text):
    """The text with the tags of its pasted blocks dropped, and the line break each tag stands on; the content stays."""
    out, i = [], 0
    for start, a, b, end in paste_blocks(text):
        inner = text[a:b]
        inner = inner[1:] if inner.startswith("\n") else inner
        out.append(text[i:start] + (inner[:-1] if b < end and inner.endswith("\n") else inner))
        i = end
    return "".join(out) + text[i:]


def message_text(row):
    """The text of a row's message, or None when it holds a tool result or no text."""
    c = (row.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if not isinstance(c, list):
        return None
    parts = []
    for x in c:
        if not isinstance(x, dict):
            continue
        if x.get("type") == "tool_result":
            return None
        if x.get("type") == "text":
            parts.append(x.get("text") or "")
    return "\n".join(parts) if parts else None


SKILL_COMMANDS = ("/magic:ruled", "/ruled")  # this skill's own slash commands


def own_command_args(text):
    """The arguments of this skill's own slash command row, paste tags included, else None (any other command row is
    refused)."""
    bare = outside_pastes(text)
    open_, close = "<command-name>", "</command-name>"
    i = bare.find(open_)
    j = bare.find(close, i + len(open_)) if i >= 0 else -1
    if j < 0 or bare.count(open_) != 1 or bare[i + len(open_):j].strip() not in SKILL_COMMANDS:
        return None
    a, b = "<command-args>", "</command-args>"
    k = bare.find(a)
    if k < 0 or bare.count(a) != 1:
        return None
    m = bare.find(b, k + len(a))
    m = m if m >= 0 else text.rfind(b, k + len(a))  # an unclosed paste runs over the closing tag
    return text[k + len(a):m].strip() if m >= 0 else None


def tool_text(row):
    """The text of a row's tool results, or None when it holds none."""
    out, c = [], (row.get("message") or {}).get("content")
    for x in c if isinstance(c, list) else []:
        if isinstance(x, dict) and x.get("type") == "tool_result":
            inner = x.get("content")
            out.extend([inner] if isinstance(inner, str) else
                       [y.get("text") or "" for y in inner or [] if isinstance(y, dict) and y.get("type") == "text"])
    return "\n".join(out) if out else None


def by_script(row):
    """True for a prompt the record marks as a script's: a script entry point, or an SDK source and no entry point."""
    entry = row.get("entrypoint")
    return entry.startswith("sdk") if isinstance(entry, str) and entry else row.get("promptSource") == "sdk"


def lacks_host_key(row):
    """True for a prompt sent through the SDK under a host's entry point without the key a host's own messages carry: a
    program started inside a host session inherits that entry point. A row of an older version, or of none, says
    nothing, and neither does one a fork of the session copied: the copy loses the key."""
    entry = row.get("entrypoint")
    if row.get("type") != "user" or row.get("promptSource") != "sdk" or not (isinstance(entry, str) and entry) \
            or by_script(row) or row.get(HOST_KEY) or isinstance(row.get("forkedFrom"), dict):
        return False
    version = str(row.get("version") or "").split("-")[0].split(".")
    return all(x.isascii() and x.isdigit() for x in version) and tuple(int(x) for x in version) >= HOST_KEY_SINCE


def names_an_agent(text):
    """True when a message opens with a host's line: a bracket that says an agent sent it, not the user."""
    line = text.lstrip().split("\n", 1)[0].lower()
    if not line.startswith("["):
        return False
    for words in ("not the user", "not by the user", "not from the user"):
        k = line.find(words)
        while k > 0:  # a thread title in the line may hold the words too
            if line[k + len(words):].lstrip(" .!").startswith("]") and "agent" in line[:k]:
                return True
            k = line.find(words, k + 1)
    return False


# tool rows stored as the user's, known by their opening
TOOL_OPENINGS = (("<bash-", "a shell command or its output"), ("<local-command-", "a local command's output"),
                 ("<task-notification>", "a notification"))


def opening_mark(text):
    """What a row is by the way it opens, when it is not a message: an interrupt notice, a shell or local-command row,
    a notification; else None."""
    t = text.strip()
    if t.startswith("[Request interrupted by user") and t.endswith("]") and "\n" not in t:
        return "an interrupt notice"
    return next((what for start, what in TOOL_OPENINGS if t.startswith(start)), None)


def is_command(text):
    return "<command-name>" in text and text.lstrip().startswith(("<command-message>", "<command-name>"))


def queued_message(row):
    """The attachment of a row that holds a message queued while the assistant worked, else None."""
    a = row.get("attachment")
    return a if row.get("type") == "attachment" and isinstance(a, dict) and a.get("type") == "queued_command" else None


CITATIONS, CITATIONS_END = "<assistant_citations>", "</assistant_citations>"


def split_citations(text):
    """(the message, [the quoted excerpts], whether it holds words of its own) of the operator's text: his pastes
    without their tags and, for a comment on quoted replies, each `[<id>]` marker followed by his comment on that quote
    when it carries one."""
    bare = outside_pastes(text)
    i = bare.find(CITATIONS)
    head, quotes = text, []
    end = bare.find(CITATIONS_END, i) if i >= 0 else -1
    body = text[i + len(CITATIONS):end if end >= 0 else len(text)] if i >= 0 else ""
    if "[" in body and "]" in body:  # else the tag is only named, and is text
        head = text[:i].rstrip()
        tail = text[end + len(CITATIONS_END):].strip() if end >= 0 else ""
        if tail:  # words typed after the citations block are the operator's too
            head = "%s\n%s" % (head, tail) if head else tail
        try:
            items = json.loads(body[body.index("["):body.rindex("]") + 1])
        except ValueError:
            items = []
        for x in items if isinstance(items, list) else []:
            c = x.get("citation") if isinstance(x, dict) else None
            if not isinstance(c, dict) or not isinstance(x.get("id"), str):
                continue
            mark = "[%s]" % x["id"]
            if isinstance(c.get("text"), str):
                quotes.append("%s %s" % (mark, c["text"].strip()))
            if isinstance(c.get("comment"), str) and c["comment"].strip():
                k = outside_pastes(head).find(mark)
                k = k + len(mark) if k >= 0 else -1
                head = "%s %s%s" % (head[:k], c["comment"].strip(), head[k:]) if k >= 0 \
                    else "%s\n%s %s" % (head, mark, c["comment"].strip())
    own = any(not (w.startswith("[") and w.endswith("]")) for w in outside_pastes(head).split())
    message = without_paste_tags(head)
    return message, quotes, own and bool(message.strip())


def not_the_operators(row, text, queued=None):
    """Why a row's text is not the operator's, by a mark in the record or the host's opening line; None when nothing
    marks it. A missing label is no mark, and nothing inside a paste is one."""
    held = queued or row
    origin = held.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else origin
    if row.get("isSidechain"):
        return "part of a subagent's exchange"
    if row.get("isCompactSummary"):
        return "a summary of the conversation"
    if kind == "peer":
        return "a message from another session"
    if kind == "task-notification" or (queued and held.get("commandMode") == "task-notification"):
        return "a notification"
    if kind not in (None, "human"):
        return "a message of another origin"
    if row.get("isMeta") or held.get("isMeta") or row.get("promptSource") == "system" \
            or (queued and held.get("commandMode") != "prompt"):
        return "text the tool added"
    by_hand = kind == "human" and row.get("promptSource") in SENT_BY_HAND
    if (by_script(row) or lacks_host_key(row)) and not by_hand:
        return SCRIPT_SENT
    bare = outside_pastes(text)
    if names_an_agent(bare):
        return "a message an agent sent, as its first line says"
    if is_command(bare):
        return None if own_command_args(text) else "a command, not a message"
    return None if by_hand else opening_mark(bare)


def read_message(row):
    """(the operator's text, None), (another's text, why it is not the operator's) or (None, None) for a row with no
    message. A typed slash command counts only when it is this skill's own; its arguments are the message. The tags of
    pastes and citations are still in the text: split_citations takes them out."""
    queued = queued_message(row)
    if queued:
        t = message_text({"message": {"content": queued.get("prompt")}})
    elif row.get("type") == "user":
        t = message_text(row)
        if t is None:
            t = tool_text(row)
            return t, None if t is None else TOOL_OUTPUT
    else:
        return None, None
    if t is None:
        return None, None
    why = not_the_operators(row, t, queued)
    if why:
        return t, why
    return own_command_args(t) if is_command(outside_pastes(t)) else t, None


def operator_text(row):
    """The operator's own text in a row, else None."""
    t, why = read_message(row)
    return None if why else t


def counted_before(row):
    """True for a row the lookup counted when it still asked for a label: a person's prompt labelled so, this skill's
    command, or an SDK prompt of an SDK turn whose entry point is not a script's. Ids were written for these, so they
    keep their numbers in a second."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
        return False
    origin, source, t = row.get("origin"), row.get("promptSource"), message_text(row)
    human = isinstance(origin, dict) and origin.get("kind") == "human"
    hosted = source == "sdk" and row.get("turnOrigin") == "sdk" and bool(row.get("entrypoint")) and not by_script(row)
    if t is None or not (human or (hosted and origin is None)):
        return False
    if "<command-name>" in t:
        if "pasted_content" in t or not is_command(t) or not (hosted or source in SENT_BY_HAND + (None,)):
            return False
        t = own_command_args(t)
        if not t:
            return False
    elif not (hosted or source in SENT_BY_HAND):
        return False
    return "pasted_content" not in outside_pastes(t, as_before=True)


def dialog_answer(row, by_uuid):
    """(question block, picked) for an answer to the question tool, else None."""
    res = row.get("toolUseResult")
    if row.get("type") != "user" or row.get("isSidechain") or not isinstance(res, dict):
        return None
    qs, ans = res.get("questions"), res.get("answers")
    if not isinstance(qs, list) or not isinstance(ans, dict) or not qs:
        return None
    src = by_uuid.get(str(row.get("sourceToolAssistantUUID")))
    content = ((src or {}).get("message") or {}).get("content") or []
    asks = {x.get("id") for x in content if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("name") == QUESTION_TOOL}
    answered = [x.get("tool_use_id") for x in ((row.get("message") or {}).get("content") or [])
                if isinstance(x, dict) and x.get("type") == "tool_result"]
    if not asks or not answered or not any(a in asks for a in answered):
        return None
    qlines, picks = [], []
    for q in qs:
        if not isinstance(q, dict):
            continue
        text = q.get("question") or ""
        qlines.append(text)
        for o in q.get("options") or []:
            if isinstance(o, dict):
                qlines.append("- " + (o.get("label") or "") + ((": " + o["description"]) if o.get("description") else ""))
        if text in ans:
            picks.append(str(ans[text]))
    if not picks:
        return None
    return "\n".join(qlines), "\n".join(picks)


HOOK_OPENING = "Stop hook feedback"  # a hook's row, which the assistant answers with a note
STATUS_OPENINGS = ("done", "committed", "pushed", "merged", "saved", "recorded", "noted", "fixed", "updated", "added",
                   "removed", "finished", "completed")
ASKING_WORDS = ("you", "your", "whether", "or", "if", "unless", "otherwise", "option", "options", "should", "could",
                "would", "will", "can", "may", "need", "want", "i'd", "i'll", "let's", "we", "next", "ahead", "approval",
                "propose", "proposal", "proposed", "recommend", "recommended", "recommendation", "suggest", "suggested",
                "suggestion", "reply", "answer", "choose", "pick", "decide", "approve", "confirm", "prefer")


def assistant_key(row):
    """The message id of a main assistant row that holds text (its row id when it has none), else None."""
    if row.get("type") != "assistant" or row.get("isSidechain") or row.get("isMeta") or not safe(message_text, row):
        return None
    return (row.get("message") or {}).get("id") or row.get("uuid")


def assistant_before(rows_, idx):
    """(message id, its first row, its text) of the assistant's messages before a row, the newest first; the text parts
    of one message are joined once."""
    seen = set()
    for i in range(idx - 1, -1, -1):
        key = assistant_key(rows_[i])
        if key is None or key in seen:
            continue
        seen.add(key)
        at = [j for j in range(i + 1) if assistant_key(rows_[j]) == key]
        yield key, at[0], "\n".join(dict.fromkeys(message_text(rows_[j]) for j in at))


def answers_a_hook(rows_, first):
    """True for the first assistant message after a hook's row."""
    for r in reversed(rows_[:first]):
        if assistant_key(r) is not None:
            return False
        t = safe(message_text, r) if r.get("type") == "user" and not r.get("isSidechain") else None
        if t is not None:
            return bool(r.get("isMeta")) and t.startswith(HOOK_OPENING)
    return False


def is_note(rows_, first, text):
    """True for an assistant message known as a note, never the question he answered: a work-log line, or one short
    line that asks and proposes nothing and either answers a hook or opens as a status. Anything else is no note."""
    t = text.strip()
    if "\n" in t:
        return False
    if t.startswith("worklog: "):
        return True
    words = "".join(c if c.isalnum() or c == "'" else " " for c in t.lower().replace("\u2019", "'")).split()
    if not words or len(t) > TEXT_LIMIT or "?" in t or ":" in t or any(w in ASKING_WORDS for w in words):
        return False
    return words[0] in STATUS_OPENINGS or answers_a_hook(rows_, first)


def in_brief(key, text):
    return '%s ("%s")' % (key, " ".join(text.split()[:8]))


def question_before(rows_, idx):
    """(message id, its first row, its text, [the later notes skipped]) of the assistant message the one at idx
    answers: the last one that is no note. The id is None when there is none."""
    skipped = []
    for key, first, text in assistant_before(rows_, idx):
        if not is_note(rows_, first, text):
            return key, first, text, skipped
        skipped.append(in_brief(key, text))
    return None, idx, "", skipped


def named_question(rows_, idx, name):
    """(message id, its first row, its text, []) of the assistant message named as the question; it stands before the
    answer."""
    shown_ids = []
    for key, first, text in assistant_before(rows_, idx):
        if key == name:
            return key, first, text, []
        if len(shown_ids) < 10:
            shown_ids.append(in_brief(key, text))
    raise Refused("no assistant message %s before the ruling" % name, "name one of the last, newest first: %s"
                  % ", ".join(shown_ids) if shown_ids else "leave --question out: the assistant wrote nothing before it")


def asking_sentence(text):
    """The last sentence of a text that ends in a question mark, else None. A line that starts in lower case goes on
    with the sentence before it; a full stop inside a sentence (an abbreviation, a number) does not end one."""
    last, start, k = None, 0, 0
    while k < len(text):
        ch, rest = text[k], text[k + 1:]
        if ch == "\n" and not rest[:1].islower():
            start = k + 1
        elif ch in ".!?" and (not rest or not (rest[0].isalnum() or rest[0] in "/=&.!?")):
            after = rest.lstrip()[:1]
            word = text[start:k].split()[-1:] or [""]
            if ch != "." or not (after.islower() or after.isdigit() or word[0].lstrip("(").lower() in ("e.g", "i.e", "vs")):
                end = k + 1
                while end < len(text) and text[end] in "*_)\"'`":
                    end += 1
                if ch == "?":
                    last = text[start:end].strip()
                start = k = end
                continue
        k += 1
    return last


def ask_row(rows_, idx, chosen, by_uuid):
    """The row of the typed operator message before the question chosen (before idx when only notes stand there), when
    that question asks nothing; None otherwise (a question, no text, or a dialog answer in that place)."""
    key, first, text, skipped = chosen
    if (key is None and not skipped) or "?" in text:
        return None
    for i in range(first - 1, -1, -1):
        r = rows_[i]
        if r.get("isSidechain") or r.get("isMeta"):
            continue
        if safe(operator_text, r) is not None:
            return i
        if safe(dialog_answer, r, by_uuid):
            return None
    return None


def candidates(path):
    """The operator's messages and dialog answers of a transcript, and, with `refused` set, the texts that are not
    the operator's."""
    rows_ = load(path)
    stem = os.path.basename(path)[:-len(".jsonl")]
    if any(isinstance(r.get("sessionId"), str) and r.get("sessionId") != stem for r in rows_):
        raise Refused("%s holds rows of another session; this transcript is not trusted" % os.path.basename(path),
                      "name another session that holds the message with --session, or " + QUOTE_UNVERIFIED)
    # an unlabelled transcript was never read, so holds no ids
    labelled = any("promptSource" in r for r in rows_ if r.get("type") == "user" and safe(message_text, r) is not None)
    by_uuid = {str(r.get("uuid")): r for r in rows_ if r.get("uuid")}
    out, script = [], False
    for i, r in enumerate(rows_):
        t, why = safe(read_message, r) or (None, None)
        if r.get(HOST_KEY) or r.get("type") == "user" and r.get("promptSource") in SENT_BY_HAND:
            script = False  # a person writes here now
        elif r.get("promptSource") == "sdk" and t is not None and why in (None, SCRIPT_SENT):
            script = lacks_host_key(r)
        if script and t is not None and not why and safe(queued_message, r) and not r["attachment"].get("origin"):
            why = SCRIPT_SENT  # a queued row never has the key: with no label, it is of whoever sent the prompt before it
        s = epoch(r.get("timestamp")) if isinstance(r.get("timestamp"), str) else None
        if s is None:
            continue
        base = {"seconds": s, "session": stem, "time": r.get("timestamp"), "transcript": path, "row": i,
                "uuid": r.get("uuid") if isinstance(r.get("uuid"), str) else None}
        before = labelled and bool(safe(counted_before, r))
        if t is not None and not why:
            t, quotes, own = split_citations(t)
            out.append(dict(base, provenance="typed", message=t, question=None, before=before, own=own,
                            source=(queued_message(r) or {}).get("source_uuid"), queued=queued_message(r) is not None,
                            later=(rows_, i, by_uuid, "\n\n".join(quotes))))  # read only for a message shown
            continue
        d = safe(dialog_answer, r, by_uuid)
        if d:
            out.append(dict(base, provenance="dialog", message=d[1], question=d[0], before=labelled))
        elif t is not None:
            out.append(dict(base, provenance="", message=t, question=None, before=before, refused=why))
    sent = [c for c in out if not c.get("queued") and not c.get("refused")]
    out = [c for c in out if not (c.get("queued") and any(  # a queued message that also has its own user row
        u["message"] == c["message"] and (u["seconds"] == c["seconds"] or u["uuid"] and u["uuid"] == c["source"])
        for u in sent))]
    begin = [c for c in out if c["before"]] or out  # when this transcript's operator rows begin
    start = min((c["time"] for c in begin), key=time_key, default="")
    for c in out:
        c["start"] = start
    return out


def complete(c, named=None):
    """Fill a typed message's question and ask row, kept lazy in candidates: each scans the rows before it. `named`:
    the assistant message the agent says he answered."""
    if named is not None and (not c.get("later") or c["later"][3]):
        raise Refused("%s carries its own question, so --question names no other" % c["id"], "leave --question out")
    if c.get("question") is None and c.get("later"):
        rows_, i, by_uuid, quotes = c["later"]
        chosen = named_question(rows_, i, named) if named is not None else \
            safe(question_before, rows_, i) or (None, i, "", [])
        c["question"] = quotes or chosen[2]
        c["ask_row"] = safe(ask_row, rows_, i, chosen, by_uuid)
        if not quotes:
            between = any(safe(operator_text, r) is not None or safe(dialog_answer, r, by_uuid)
                          for r in rows_[chosen[1] + 1:i]) if chosen[0] and chosen[3] else False
            c.update(named=named, question_id=chosen[0], skipped=chosen[3], between=between, long=len(chosen[2]) > PROPOSAL_LIMIT)
    return c


def question_note(c):
    """What the lookup says about the question it chose: its message id, the last notes it skipped, and whether the
    operator wrote in between, so that the agent confirms it."""
    skipped = c.get("skipped") or []
    n = len(skipped)
    notes = "%d later note%s skipped: %s" % (n, "" if n == 1 else "s", ", ".join(skipped[:3])) if n else ""
    if not c.get("question_id"):
        return "none (%s)" % notes if notes else None
    if c.get("between"):
        notes += "; the operator wrote in between: confirm that this is what he answered, or name it with --question"
    return c["question_id"] + (" (%s)" % notes if notes else "")


def safe(fn, *args):
    """fn(*args), or None for a row whose shape the harness does not write."""
    try:
        return fn(*args)
    except (AttributeError, TypeError, KeyError, ValueError):
        return None


def one_per_message(cands, prefer=None):
    """A row Claude Code copied into a forked or resumed session (same row id, time, provenance and text) is one
    message, credited to the named session when it holds a copy, else to the transcript whose operator rows begin
    first. Rows that differ in anything stay apart, so a planted look-alike makes the lookup refuse as ambiguous."""
    best, before = {}, set()
    for c in cands:
        if not c.get("uuid"):
            best[id(c)] = c
            continue
        k = (c["uuid"], c["time"], c["provenance"], c["message"])
        if c["before"]:
            before.add(k)
        rank = lambda x: (x["session"] != prefer, not x["before"], time_key(x.get("start", "")), x["session"])
        if k not in best or rank(c) < rank(best[k]):
            best[k] = c
    for k in before:
        best[k]["before"] = True
    keep = {id(c) for c in best.values()}
    return [c for c in cands if id(c) in keep]


def number(cands):
    """Give same-second operator messages their `-n` suffix, ordered by recorded time, then session, then row. The
    messages counted before are numbered on their own, one that is refused now included, so a written id keeps its
    message. A later-counted one beside them starts at LATER_FROM. The further rulings of a message take numbers of the
    same row (see ruling_id)."""
    by = {}
    for c in cands:
        if c["before"] or not c.get("refused"):
            by.setdefault(c["seconds"], []).append(c)
    for group in by.values():
        group.sort(key=lambda c: (time_key(c["time"]), c["session"], c.get("row", 0)))
        old = [c for c in group if c["before"]]
        for part, first in ((old, 1), ([c for c in group if not c["before"]], LATER_FROM if old else 1)):
            for n, c in enumerate(part, first):
                c["id"] = "WR-%d" % c["seconds"] if first == 1 and len(part) == 1 else "WR-%d-%d" % (c["seconds"], n)
                c["place"] = (n, len(part), first)
    return cands


def ruling_id(c, k):
    """The id of the k-th ruling of a message. The messages of a second come first in its row of suffixes, then their
    second rulings in the same order, then their third: a number names one message, and no two rulings share it."""
    n, size, first = c["place"]
    if k < 1 or (first == 1 and n + (k - 1) * size >= LATER_FROM):
        raise Refused("%s has no id for a ruling number %d" % (c["id"], k), "write the rulings of this message as the "
                      "points of one document")
    return "WR-%d" % c["seconds"] if k == size == first else "WR-%d-%d" % (c["seconds"], n + (k - 1) * size)


def at_id(found, value):
    """(the messages an id or a time names, the one message a further ruling's suffix belongs to). An id with no suffix
    names a message counted before when its second holds one; a plain time names every message of the second."""
    s, suf = parse_when(value)
    group = [c for c in found if c["seconds"] == s and "id" in c]
    old = [c for c in group if c["before"]] or group
    if suf is None:
        return (old if value.strip().startswith("WR-") else group), []
    exact = [c for c in group if c["id"] == "WR-%d-%d" % (s, suf)]
    later = [c for c in group if c["place"][2] == LATER_FROM and suf >= LATER_FROM]
    part = later or old
    return exact, [] if exact or suf < 1 else [
        c for c in part if (suf - c["place"][2]) % len(part) == c["place"][0] - c["place"][2]]


def refuse_not_the_operators(rows_, what, more="", step="ask the operator to send it as a message of his own"):
    """Refuse when the text looked for stands only in rows that are not the operator's, and say whose they are."""
    whys = sorted({c["refused"] for c in rows_ if c.get("refused")})
    if whys:
        raise Refused("the text %s is not the operator's: it is %s; only a message the operator sent is recorded%s"
                      % (what, ", and ".join(whys), more), step)


def refuse_no_words(c, name):
    """Refuse a message of quotes only: it shows what the operator pointed at, not what he decided."""
    if not c.get("own", True) or not c["message"].strip():
        raise Refused("%s is quoted text only, no words of the operator's" % name,
                      "ask the operator to type the ruling, or to comment on the quote")


def session_files(pdir, session, newest_only, since=None):
    if session and "${" in session:  # an unsubstituted session variable: no session named
        session = None
    if session:
        p = session if os.path.isfile(session) else os.path.join(pdir, session + ".jsonl")
        if not os.path.isfile(p):
            raise Refused("no transcript: %s" % session, "name a session of this project with --session, or leave it out "
                          "to read them all")
        if not in_store(p) or os.path.realpath(os.path.dirname(p)) != os.path.realpath(pdir):
            raise Refused("%s is not a transcript of this project in Claude Code's store" % session,
                          "name a session of this project by its id")
        return [p]
    if not os.path.isdir(pdir):
        raise Refused("no transcript: %s does not exist" % pdir, "pass --project-dir <the store folder that holds the "
                      "session>, or " + QUOTE_UNVERIFIED)
    if not in_store(pdir):
        raise Refused("%s is outside Claude Code's transcript store; only the store is read" % pdir,
                      "pass --project-dir <this project's folder in that store>")
    files = []
    for f in os.listdir(pdir):
        p = os.path.join(pdir, f)
        try:
            if f.endswith(".jsonl") and os.path.isfile(p) and in_store(p) \
                    and os.path.realpath(os.path.dirname(os.path.realpath(p))) == os.path.realpath(pdir):
                files.append((os.path.getmtime(p), p))
        except OSError:
            continue
    files = [p for _, p in sorted(files)]
    if not files:
        raise Refused("no transcript in %s" % pdir, "pass --project-dir <the store folder that holds the session>, or "
                      + QUOTE_UNVERIFIED)
    if newest_only:
        return files[-1:]
    if since is not None:
        return [p for p in files if os.path.getmtime(p) >= since]
    return files


def parse_when(value):
    """(seconds, suffix | None) from a WR-id, unix seconds, YYYY-MM-DD (UTC midnight) or YYYY-MM-DDTHH:MM[:SS]Z."""
    v = value.strip()
    if v.startswith("WR-"):
        p = parse_id(v)
        if not p or p[1]:
            raise Refused("not a ruling id: %s" % value, "write it as WR-<10 digits>, with an optional -<n>")
        sec, _, suf = p[0][3:].partition("-")
        return int(sec), (int(suf) if suf else None)
    if v.isascii() and v.isdigit() and len(v) == 10:
        return int(v), None
    s = epoch(v + "T00:00:00") if len(v) == 10 else epoch(v[:-1] + ":00") if len(v) == 17 and v.endswith("Z") \
        else epoch(v) if len(v) == 20 and v.endswith("Z") else None
    if s is None:
        raise Refused("not a time, id or date: %s" % value, "give a WR-id, unix seconds, YYYY-MM-DD or "
                      "YYYY-MM-DDTHH:MM[:SS]Z")
    return s, None


def quote(text):
    return "\n".join("> " + ln if ln else ">" for ln in text.splitlines()) or ">"


def show(c, ask=None):
    complete(c)
    print("id: %s" % c.get("id", "WR-%d" % c["seconds"]))
    print("session: %s" % c["session"])
    print("time: %s" % c["time"])
    print("provenance: %s" % c["provenance"])
    print("transcript: %s" % c["transcript"])
    if ask:
        print("ask: %s" % ask)
    if question_note(c):
        print("question: %s" % question_note(c))
    print("### question")
    print(quote(c["question"]) if c["question"] else "(none)")
    print("### message")
    print(quote(c["message"]))


PLACEHOLDERS = ("{{question}}", "{{message}}", "{{ask}}", "{{session}}", "{{provenance}}", "{{time}}", "{{id}}")
EDITED_BULLET = "- Edited:"  # one header bullet per change of the ruling
QUOTE_BULLET = "- Quote:"  # the header bullet that says whether a script found the operator's words


def with_quote_bullet(body, verified):
    """A skeleton whose header says whether its quote is verified: one bullet, below `- Provenance:` when there is
    one, else above the first bullet, else above the first part."""
    lines = body.split("\n")
    end = next((k for k, ln in enumerate(lines) if heading2(ln) is not None), len(lines))
    head = [ln for ln in lines[:end] if not ln.startswith(QUOTE_BULLET)]
    bullet = "%s %s" % (QUOTE_BULLET, "verified" if verified else "not verified")
    at = next((k + 1 for k, ln in enumerate(head) if ln.startswith("- Provenance:")), None)
    if at is None:
        at = next((k for k, ln in enumerate(head) if ln.startswith("- ")), None)
    head[len(head) if at is None else at:at] = [bullet] if at is not None else [bullet, ""]
    return "\n".join(head + lines[end:])


def question_as_points(c):
    """A long question in a document: the sentence that asks, the fixed line, and the place of its points."""
    asks = asking_sentence(c["question"])
    line = NOT_PRINTABLE
    if c.get("question_id"):
        named = " --question %s" % c["question_id"] if c.get("named") else ""
        line = "%s--at %s --session %s%s%s" % (PRINTS_WHOLE[0], c["id"], c["session"], named, PRINTS_WHOLE[1])
    return "%s%s\n\n%s" % (quote(asks) + "\n\n" if asks else "", line, POINTS)


def fill(doc, c, ask=None, verified=True):
    complete(c)
    try:
        with open(doc, encoding="utf-8") as f:
            body = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("cannot read %s: %s" % (doc, e), "write the document's skeleton there first")
    if "{{message}}" not in body:
        raise Refused("%s has no {{message}} placeholder" % doc,
                      "put {{message}} on its own line under \"## The operator's message\"")
    if ("{{ask}}" in body) != (ask is not None):
        if ask is None:
            raise Refused("%s has an {{ask}} placeholder and no ask was given" % doc, "pass --ask %s, or take the "
                          "placeholder out" % ("<id of the ask>" if verified else "<words of the ask>"))
        raise Refused("%s has no {{ask}} placeholder for the ask given" % doc,
                      "put {{ask}} on its own line under \"## The operator's ask\", or leave --ask out")
    if (c.get("named") or not verified) and c["question"] and "{{question}}" not in body:
        raise Refused("%s has no {{question}} placeholder for the question given" % doc,
                      "put {{question}} on its own line under \"## The question\"")
    body = with_quote_bullet(body, verified)
    long = bool(c["question"]) and c.get("long") and "{{question}}" in body
    values = {"{{question}}": question_as_points(c) if long else quote(c["question"] or "(no question shown)"),
              "{{message}}": quote(c["message"]), "{{ask}}": quote(ask["message"]) if ask else "",
              "{{session}}": c["session"],
              "{{provenance}}": c["provenance"], "{{time}}": c["time"],
              "{{id}}": c.get("id", "WR-%d" % c["seconds"])}
    out, i = [], 0
    while i < len(body):  # one pass: text put in is never scanned again
        hit = next((p for p in PLACEHOLDERS if body.startswith(p, i)), None)
        if hit:
            out.append(values[hit])
            i += len(hit)
        else:
            out.append(body[i])
            i += 1
    try:
        with open(doc, "w", encoding="utf-8") as f:
            f.write("".join(out))
    except OSError as e:
        raise Refused("cannot write %s: %s" % (doc, e), "make the file writable, then run the command again")
    print("filled: %s" % doc)
    if long:
        print("the question is a proposal of %d characters: replace %s with its numbered points, one line each, at most "
              "%d characters, no reasons" % (len(c["question"]), POINTS, POINT_LIMIT))


def time_key(ts):
    """A recorded time as (second, fraction digits padded to 9): a time with no fraction is .0, whatever its suffix."""
    head, _, rest = (ts or "").partition(".")
    digits = ""
    for ch in rest:
        if ch not in "0123456789":
            break
        digits += ch
    return head[:19], digits.ljust(9, "0")[:9]


def session_stem(session):
    """The session id a --session value names (an id or a transcript path), or None for none or an unsubstituted variable."""
    if not session or "${" in session:
        return None
    b = os.path.basename(session)
    return b[:-len(".jsonl")] if b.endswith(".jsonl") else b


def gather(root, args):
    """(every message read, numbered; the transcripts; how many were not read; the named session | None; the project's
    folder) for the options of a lookup."""
    stem = session_stem(args.session)
    pdir = project_dir(args.project_dir, root, stem)
    named = session_files(pdir, args.session, False) if stem else []
    try:
        files = session_files(pdir, None, False)  # every transcript: ids are numbered across the whole project
    except Refused:
        if not named:
            raise
        files = []
    real = {os.path.realpath(p) for p in files}
    files += [p for p in named if os.path.realpath(p) not in real]
    named = [next((f for f in files if os.path.realpath(f) == os.path.realpath(p)), p) for p in named]
    read = {}
    if named and args.since is None:  # the named session first; others only when they can hold the found second
        read[named[0]] = candidates(named[0])
        if args.at is not None:
            secs = [parse_when(args.at)[0]]
        else:
            held = [c for c in read[named[0]] if args.quote in c["message"]]
            secs = [c["seconds"] for c in held if not c.get("refused")]
        others = [p for p in files if p not in named]
        if not secs:  # only for a quote: with --at, secs is never empty
            names = [os.path.basename(p)[:-len(".jsonl")] for p in reversed(others)]  # newest first
            what = "holding the quote in session %s" % stem
            more = "; not read: %d other transcript(s)%s" % (
                len(names), ", newest first: " + ", ".join(names[:5]) + (", ..." if len(names) > 5 else "")
                if names else "")
            refuse_not_the_operators(held, what, more if names else "", "name the session that holds his own message "
                                     "with --session, or ask the operator to send it as a message of his own")
            raise Refused("no operator message %s%s" % (what, more), "name the session that holds it with --session, "
                          "or " + QUOTE_UNVERIFIED)
        files = named + [p for p in others if os.path.getmtime(p) >= min(secs)]
    found, unread = [], 0
    for p in files:
        try:
            found.extend(read[p] if p in read else candidates(p))
        except Refused:
            if stem and p in named:
                raise
            unread += 1  # an untrusted transcript is never read, and never guessed from
    return number(one_per_message(found, stem)), files, unread, stem, pdir


def one_message(args, found, unread, stem):
    """The one message of the operator's that --at or --quote names; anything else is refused."""
    theirs = [c for c in found if c.get("refused") and (stem is None or c["session"] == stem)]
    his = [c for c in found if not c.get("refused")]
    within = []
    if args.at is not None:
        s, suf = parse_when(args.at)
        hits, within = at_id(found, args.at)
        if within and stem and within[0]["session"] == stem:
            hits = [dict(within[0], id=args.at.strip())]  # a further ruling keeps its own id
        if stem:
            hits = [c for c in hits if c["session"] == stem]
        what = "at %s" % args.at
        if not hits and (suf is None or not any(c["seconds"] == s for c in his)):
            hits = [c for c in theirs if c["seconds"] == s]
    else:
        hits = [c for c in his if args.quote in c["message"] and (stem is None or c["session"] == stem)] \
            or [c for c in theirs if args.quote in c["message"]]
        what = "holding the quote" + (" in session %s" % stem if stem else "")
    whose, hits = hits, [c for c in hits if not c.get("refused")]
    if not hits:
        refuse_not_the_operators(whose, what)
        if args.at is not None and within and not stem:
            raise Refused("%s is a further ruling of the message %s, which is read only in its named session"
                          % (args.at, within[0]["id"]), "pass --session %s" % within[0]["session"])
        raise Refused("no operator message %s was found%s" % (what, (
            "; %d transcript(s) not read (they hold another session's rows)" % unread) if unread else ""),
                      ("look for the message by his words with --quote, or " if args.at is not None else
                       "copy fewer words, exactly as he wrote them, or ") + QUOTE_UNVERIFIED)
    if len(hits) > 1:
        raise Refused("%d operator messages %s: %s" % (len(hits), what, ", ".join(
            '%s ("%s")' % (c["id"], " ".join(c["message"].split()[:8])) for c in hits)), "name one with --at <id>")
    refuse_no_words(hits[0], hits[0]["id"])
    return hits[0]


def cmd_find(root, args):
    try:
        if args.since is not None and (args.question is not None or args.ruling is not None):
            raise Refused("--question and --ruling are about one message, and --since lists many",
                          "name the message with --at <id>")
        found, files, unread, stem, pdir = gather(root, args)
        his = [c for c in found if not c.get("refused")]
        if args.since is not None:
            if args.since == "session":
                start = None
                shown_session = stem
                if not stem:
                    newest = session_files(pdir, None, True)[0]
                    shown_session = os.path.basename(newest)[:-len(".jsonl")]
                window = [c for c in his if c["session"] == shown_session]
            else:
                start = parse_when(args.since)[0]
                window = [c for c in his if c["seconds"] >= start and (stem is None or c["session"] == stem)]
            for c in window:
                show(c)
                print("")
            print("window: from %s; transcripts read: %d%s; operator messages: %d"
                  % (iso_of(start) if start is not None else "the start of the session", len(files) - unread,
                     " (%d with another session's rows not read)" % unread if unread else "", len(window)))
            return 0
        hit = one_message(args, found, unread, stem)
        if args.ruling is not None:
            hit["id"] = ruling_id(hit, args.ruling)
        ask = None
        if args.ask is not None:
            if args.at is None:
                raise Refused("--ask needs --at", "name the ruling with --at <id> and not with --quote")
            asks = [c for part in at_id(found, args.ask) for c in part
                    if c["session"] == hit["session"] and not c.get("refused")]
            if len(asks) != 1:
                raise Refused("%d operator messages at %s in the ruling's session; the ask must be one" % (len(asks), args.ask),
                              "name the ask by its own id" if asks else "find the ask with --quote and pass its id")
            ask = asks[0]
            if ask["provenance"] == "dialog":
                raise Refused("the ask %s is a dialog answer, not a message that asked for a proposal" % ask["id"],
                              "leave --ask out, and quote the question or write the ruling as unasked")
            if time_key(ask["time"]) >= time_key(hit["time"]):
                raise Refused("the ask %s is not before the ruling %s" % (ask["id"], hit["id"]),
                              "name the earlier message that asked for the proposal")
        complete(hit, args.question)
        if args.fill:
            fill(args.fill, hit, ask)
        elif ask is not None:
            raise Refused("--ask fills a document", "pass --fill <document> too")
        named_ask = next((c["id"] for c in his if hit.get("ask_row") is not None and c["transcript"] == hit["transcript"]
                          and c["row"] == hit["ask_row"] and c["provenance"] == "typed"), None)
        show(hit, named_ask)
        return 0
    except Refused as e:
        print("refused: %s" % e)
        return 3


# --- words the lookup cannot confirm --------------------------------------------------------------------

ASSISTANT = "the assistant's own text"
SEARCHED_WORDS = 4  # fewer words are compared with a whole text, not looked for inside one


def now():
    return int(time.time())


def holds(text, words):
    """True when a recorded text is these words, or holds them when they are enough words to tell; spacing is ignored."""
    a, b = " ".join(words.split()), " ".join(text.split())
    return a == b or (len(a.split()) >= SEARCHED_WORDS and a in b)


def assistant_texts(path):
    """What the assistant wrote in a transcript: its replies, and the questions and options of its question dialogs."""
    out = []
    for r in load(path):
        if r.get("type") != "assistant":
            continue
        out.append(safe(message_text, r))
        for x in safe(lambda: list(r["message"]["content"])) or []:
            if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("name") == QUESTION_TOOL:
                for q in safe(lambda: list(x["input"]["questions"])) or []:
                    for part in [q] + (safe(lambda: list(q["options"])) or []):
                        out.extend(part.get(k) for k in ("question", "label", "description") if isinstance(part, dict))
    return [{"message": t, "refused": ASSISTANT} for t in out if isinstance(t, str) and t]


def recorded(root, args):
    """(the operator's messages and the texts that are not his, the assistant's texts, why the session record was not
    read | None): the named session only, else every transcript."""
    try:
        stem = session_stem(args.session)
        files = session_files(project_dir(args.project_dir, root, stem), args.session, False)
    except Refused as e:
        return [], [], str(e)
    found, theirs, why = [], [], None
    for p in files:
        try:
            found.extend(candidates(p))
            theirs.extend(assistant_texts(p))
        except Refused as e:
            why = str(e)
    return number(one_per_message(found, stem)), theirs, None if found else why


def own_words(given, name):
    """(the operator's words in a text given, the excerpts it comments on); refuse what is not his by its own marks,
    and quotes only."""
    text, why = read_message({"type": "user", "message": {"content": given}})
    refuse_not_the_operators([{"refused": why}], name)
    words, quotes, own = split_citations(text)
    refuse_no_words({"message": words, "own": own}, "the text %s" % name)
    return words, quotes


def refuse_theirs(found, theirs, words, name, listed):
    """Refuse words that stand in the session record only in texts that are not the operator's. The words of a line
    already in a list were printed before, so tool output and the assistant's text say nothing about them."""
    hits = [c for c in found + theirs if holds(c["message"], words)]
    if all(c.get("refused") for c in hits):
        refuse_not_the_operators([c for c in hits if not (listed and c["refused"] in (TOOL_OUTPUT, ASSISTANT))], name)


def ids_under(root):
    """The ids of the lists under the root, a file whose first bullet is hand-written included."""
    wide = {os.path.realpath(real_home()), os.path.realpath(os.sep)}  # too wide to walk for a list
    lists = walk(root, True, os.path.isfile)[0] if os.path.realpath(root) not in wide else []
    return {m["id"] for _, _, _, m in rows(lists) if isinstance(m, dict)}


def taken_ids(root, doc, under=None):
    """The ids of the lists under the root and in the document's folder, and of the other documents beside it, whose
    lines may not be written yet. `under`: the root's ids, when already read."""
    folder = os.path.dirname(os.path.abspath(doc))
    out = {m["id"] for _, _, _, m in rows([os.path.join(folder, LIST_NAME)]) if isinstance(m, dict)}
    out |= ids_under(root) if under is None else under
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        if DOC_TAG in name and name.endswith(".md") and name != os.path.basename(doc):
            for ln in read_lines(os.path.join(folder, name)) or []:
                if heading2(ln) is not None:
                    break
                if ln.startswith("- Ruled by:"):
                    out |= {p[0] for p in map(parse_id, ln.replace(",", " ").split()) if p}
    return out


def free_id(seconds, taken):
    """`WR-<seconds>`, or with the suffix after the highest one taken; an id with no suffix is the first."""
    used = [parse_when(t)[1] or 1 for t in taken if id_seconds(t) == seconds]
    return "WR-%d-%d" % (seconds, max(used) + 1) if used else "WR-%d" % seconds


def cmd_unverified(root, args):
    """Fill a ruling document with the operator's words as the conversation shows them, marked as not verified. Needs no
    transcript; one that can be read is searched first, so words that are not his, or that `find` can quote, are
    refused."""
    try:
        given = [args.message, args.question, args.ask]
        if given.count("-") > 1:
            raise Refused("only one of --message, --question and --ask can be read from standard input (`-`)",
                          "pass the others as arguments")
        message, question, ask = [sys.stdin.read().strip("\n") if v == "-" else v for v in given]
        words, quotes = own_words(message, "given")
        ask = own_words(ask, "given as the ask")[0] if ask is not None else None
        written = args.at is not None and args.at.strip().startswith("WR-")  # the id of a line already in a list
        seconds = parse_when(args.at)[0] if args.at is not None else now()
        beside = os.path.join(os.path.dirname(os.path.abspath(args.document)), LIST_NAME)
        if written and args.at.strip() not in {m["id"] for _, _, _, m in rows([beside]) if isinstance(m, dict)}:
            raise Refused("%s is on no line of %s" % (args.at.strip(), shown(beside)),
                          "name the time instead, and the id is made from it")
        found, theirs, unread = recorded(root, args)
        his = [c for c in found if not c.get("refused") and holds(c["message"], words)]
        if written:
            hits, within = at_id(found, args.at)
            his += [c for c in hits or within if not c.get("refused") and all(c is not x for x in his)]
        if his and args.provenance != "stated-outside":
            raise Refused("the lookup finds the operator's message, so its quote can be verified: %s"
                          % ", ".join(c["id"] for c in his[:5]), "use `find --at <id> --fill %s`" % args.document)
        refuse_theirs(found, theirs, words, "given", written)
        if ask is not None:
            refuse_theirs(found, theirs, ask, "given as the ask", False)
        rid = args.at.strip() if written else free_id(
            seconds, taken_ids(root, args.document) | {c["id"] for c in found if c["seconds"] == seconds and "id" in c})
        stem = session_stem(args.session)
        c = {"id": rid, "seconds": seconds, "time": iso_of(seconds), "message": words,
             "session": "not recorded" if not (stem and found) else stem if his else "not recorded, not found in %s" % stem,
             "provenance": args.provenance or ("typed" if found else "stated-outside"),
             "question": without_paste_tags(question) if question else "\n\n".join(quotes)}
        c["long"] = bool(question) and args.provenance != "dialog" and len(c["question"]) > PROPOSAL_LIMIT
        fill(args.document, c, {"message": ask} if ask is not None else None, verified=False)
        for k in ("id", "session", "time", "provenance"):
            print("%s: %s" % (k, c[k]))
        print("quote: not verified (%s)" % (unread or "no message of the operator's in the %s holds these words"
                                            % ("session " + stem if stem else "transcripts of this project")))
        return 0  # the words are not printed: tool output is searched on the next run
    except Refused as e:
        print("refused: %s" % e)
        return 3


# --- a change the operator ordered ------------------------------------------------------------------------

EDIT_UNVERIFIED = "pass his words with --by-words, which quotes them as not verified"
TOPIC_WORDS = 5


def read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Refused("cannot read %s: %s" % (shown(path), e), "make it a readable UTF-8 file, then run the command again")


def write_both(first, second):
    """Write two files, (path, text) each, or neither: when the second write fails, the first is put back, or removed
    when it is new."""
    made = []

    def beside(path, data, mode):
        fd, tmp = tempfile.mkstemp(prefix=".edit-", dir=os.path.dirname(path))
        made.append(tmp)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        return tmp

    try:
        mode = os.stat(second[0]).st_mode & 0o7777
        old = None
        if os.path.exists(first[0]):
            mode_first = os.stat(first[0]).st_mode & 0o7777
            with open(first[0], "rb") as f:
                old = beside(first[0], f.read(), mode_first)
        new = [beside(p, text.encode("utf-8"), mode_first if p == first[0] and old else mode)
               for p, text in (first, second)]
        os.replace(new[0], first[0])
        try:
            os.replace(new[1], second[0])
        except OSError:
            if old:
                os.replace(old, first[0])
            else:
                os.remove(first[0])
            raise
    except OSError as e:
        raise Refused("cannot write (%s)" % e, "make the folder writable, then run the command again")
    finally:
        for tmp in made:
            if os.path.exists(tmp):
                os.remove(tmp)


def line_of(text, rid, name):
    """(index, line, entry) of the one line that holds an id."""
    hits = []
    for k, raw in enumerate(text.split("\n")):
        ln = raw.rstrip("\r").lstrip("\ufeff")
        try:
            m = parse_entry(ln)
        except Malformed:
            continue
        if m and m["id"] == rid:
            hits.append((k, ln, m))
    if len(hits) != 1:
        raise Refused("%s is on %d lines of %s" % (rid, len(hits), name), "give each ruling its own id first" if hits else
                      "take the id from `rulings.py list %s`" % name)
    return hits[0]


def line_parts(ln, m):
    """(up to the text, what the evidence bracket holds, the arrow and after) of a list line, as written."""
    k = ln.index(", %s: " % m["status"], 2 + len(m["id"])) + len(m["status"]) + 4
    head, rest = ln[:k], ln[k:]
    a = rest.rfind(" -> ") if m["arrow"] is not None else -1
    rest, tail = (rest[:a], rest[a:]) if a >= 0 else (rest, "")
    return head, rest.rstrip()[len(final_bracket(rest)[0]):].strip()[1:-1] if m["links"] else "", tail


def line_with(ln, m, text, link=None):
    """A list line with another text, and a document put first in its brackets; the rest is kept as it is."""
    head, evidence, tail = line_parts(ln, m)
    items = ", ".join(x for x in (link, evidence) if x)
    new = "%s%s%s%s" % (head, text, " [%s]" % items if items else "", tail)
    want = dict(m, text=text, links=([path_of(link)] if link else []) + m["links"])
    try:
        same = parse_entry(new) == want
    except Malformed:
        same = False
    if not same:
        raise Refused("with this text the line would not read as the same ruling: %s" % new,
                      "leave brackets at the end and ' -> ' out of the text")
    return new


def edited_document(old, text, points, bullet, words, name, heading=None):
    """(a ruling document with a new title and points, an edited bullet and one more quote, every other line kept;
    whether its ruling changes). The title is the text, unless a heading is given."""
    end = "\r" if "\r\n" in old else ""
    lines = old.split("\n")
    heads = [(k, heading2(ln.rstrip("\r"))) for k, ln in enumerate(lines)]
    heads = [(k, h) for k, h in heads if h is not None]
    top = heads[0][0] if heads else len(lines)
    title = [k for k in range(top) if lines[k].lstrip("\ufeff").startswith("# Ruling ") and ": " in lines[k]]
    part = [k for k, h in heads if h == "The ruling"]
    if len(title) != 1 or len(part) != 1:
        raise Refused("%s has no single `# Ruling <number>: <title>` and `## The ruling`" % name,
                      "bring it to the document shape with `rulings.py tidy`")
    a = part[0]
    b = next((k for k, _ in heads if k > a), len(lines))
    was = [ln.strip() for ln in lines[a + 1:b] if ln.strip()]
    loose = [x for x in was if not (x.partition(". ")[1] and x.partition(". ")[0].isascii() and x.partition(". ")[0].isdigit())]
    if loose:
        raise Refused("the ruling in %s holds a line that is not a numbered point, which the edit would drop: %s"
                      % (name, loose[0][:60]), "bring it to numbered points with `rulings.py tidy`")
    if points is None:
        if len(was) != 1 or not was[0].startswith("1. "):
            raise Refused("the ruling in %s holds %d lines, and one text would replace them all" % (name, len(was)),
                          "pass every point of the ruling as it now reads, one --point each")
        points = [text]
    now_points = ["%d. %s" % (n, p) for n, p in enumerate(points, 1)]
    new_title = lines[title[0]].split(": ", 1)[0] + ": " + (heading or text)
    asked = quote(words).split("\n")
    out = lines[:a + 1] + [x + end for x in [""] + now_points + ([""] if b < len(lines) else [])] + lines[b:]
    if b == len(lines):
        out.append("")
    edit = [k for k, h in heads if h == EDIT_PART and k < a]
    if edit:
        at = next(k for k, _ in heads if k > edit[-1])
        while not lines[at - 1].strip():
            at -= 1
        out[at:at] = [x + end for x in [""] + asked]
    else:
        out[a:a] = [x + end for x in ["## " + EDIT_PART, ""] + asked + [""]]
    out[title[0]] = new_title + end
    bullets = [k for k in range(top) if lines[k].startswith("- ")]
    at = bullets[-1] + 1 if bullets else title[0] + 1
    while bullets and at < top and lines[at].strip():
        at += 1  # a bullet that runs over more lines
    out[at:at] = [x + end for x in ([] if bullets else [""]) + [bullet]]
    return "\n".join(out), was != now_points or lines[title[0]].rstrip() != new_title


def ids_in(doc):
    """The ruling ids the header of a document names."""
    out = set()
    for ln in read_lines(doc) or []:
        if heading2(ln) is not None:
            break
        if ln.startswith("- Ruled by:"):
            out |= {p[0] for p in map(parse_id, ln.replace(",", " ").rstrip(". ").split()) if p}
    return out


def own_document(root, path, rid, links):
    """The link of a list line that is the ruling's own document, else None. A linked document of another ruling is
    evidence."""
    for link in links:
        if DOC_TAG not in os.path.basename(link):
            continue
        doc = resolve(root, path, link)
        if doc is None:
            raise Refused("the line links %s, which does not exist" % link, "correct the path in the line first")
        ids, here = ids_in(doc), in_folder(root, path, link)
        if rid in ids and not here:
            raise Refused("the ruling's document %s is not in the list's folder" % link,
                          "move it there and correct its path in the line first")
        if here and (rid in ids or not ids):
            return link
        if here and any(id_seconds(x) == id_seconds(rid) for x in ids):
            raise Refused("%s names %s, not %s" % (link, ", ".join(sorted(ids)), rid),
                          "make the id the same in the line and in its document first")
    return None


def message_of(root, rid, project):
    """The operator's message a ruling's id names, looked for in every transcript, else None."""
    try:
        found = gather(root, argparse.Namespace(session=None, project_dir=project, at=rid, quote=None, since=None))[0]
    except Refused:
        return None
    hits, within = at_id(found, rid)
    hits = [c for c in hits or within if not c.get("refused") and c.get("own", True)]
    if len(hits) == 1:
        complete(hits[0])
    return hits[0] if len(hits) == 1 else None


def new_document(folder, m, text, points, bullet, words, message, evidence, replaces):
    """(file name, text) of a document for a ruling that has none: with the question the lookup finds before his message,
    else in the unasked shape."""
    labels = []
    for name in os.listdir(folder):
        label = name.split("-", 2)[1:2] if DOC_TAG in name and name.endswith(".md") else []
        labels += [int(x) for x in label if x.isascii() and x.isdigit()]
    number = max(labels) + 1 if labels else 1
    slug = "".join(c if c.isascii() and c.isalnum() else " " for c in text.lower()).split()[:TOPIC_WORDS]
    seconds = id_seconds(m["id"])
    name = "%s-%d%s%s.md" % (iso_of(seconds)[2:10].replace("-", ""), number, DOC_TAG,
                             "-".join(slug) if len(slug) > 1 else "edited-ruling")
    asked = ""
    if message and message["question"]:
        asked = question_as_points(message) if message.get("long") else quote(message["question"])
    head = ["# Ruling %d: %s" % (number, text), "",
            "- Question: %s" % ("the one quoted below" if asked else "none, stated unasked"),
            "- Ruled by: %s, %s, %s, session %s" % (m["who"], message["time"] if message else iso_of(seconds), m["id"],
                                                    message["session"] if message else "not recorded"),
            "- Provenance: %s" % (message["provenance"] if message else "stated-outside"),
            "%s %s" % (QUOTE_BULLET, "verified" if message else "not verified"),
            "- Replaces: %s" % (", ".join(replaces) or "nothing"), "- Standing: final", bullet]
    parts = [("The question", asked or UNASKED),
             ("The operator's message", quote(message["message"]) if message else NO_MESSAGE),
             (EDIT_PART, quote(words)),
             ("The ruling", "\n".join("%d. %s" % (n, p) for n, p in enumerate(points or [text], 1))),
             ("Evidence", evidence or "None."), ("If it turns out wrong", "What was built on it is redone."),
             ("Not settled", "Nothing.")]
    return name, "\n".join(head) + "\n" + "".join("\n## %s\n\n%s\n" % part for part in parts)


def order_of(root, args, rid):
    """(the words that ordered the edit, how the header names them)."""
    if args.by is not None:
        look = argparse.Namespace(session=args.session, project_dir=args.project_dir, at=args.by, quote=None, since=None)
        if not args.by.strip().startswith("WR-"):
            raise Refused("--by takes the id of a message, not %s" % args.by, "find it with `rulings.py find --quote <his "
                          "words>` and pass the id it prints")
        try:
            found, _, unread, stem, _ = gather(root, look)
            c = one_message(look, found, unread, stem)
        except Refused as e:
            why, _, step = str(e).partition("; next: ")
            for find, edit in ((QUOTE_UNVERIFIED, EDIT_UNVERIFIED), ("with --at", "with --by"),
                               ("with --quote", "with `rulings.py find --quote`")):
                step = step.replace(find, edit)
            raise Refused(why, step)
        if c["seconds"] <= id_seconds(rid):
            raise Refused("the message %s is not later than the ruling %s" % (c["id"], rid),
                          "name the message in which he ordered the change")
        return c["message"], "by %s, quote verified" % c["id"]
    words = own_words(sys.stdin.read().strip("\n") if args.by_words == "-" else args.by_words, "given")[0]
    found, theirs, _ = recorded(root, args)
    his = [c for c in found if not c.get("refused") and holds(c["message"], words)]
    later = [c["id"] for c in his if c["seconds"] > id_seconds(rid)]
    if later:
        raise Refused("the lookup finds the operator's message, so its quote can be verified: %s" % ", ".join(later[:5]),
                      "pass --by <that id> and not --by-words")
    if his:
        raise Refused("he wrote these words in %s, which is not later than the ruling %s" % (his[-1]["id"], rid),
                      "give the words of the message in which he ordered the change")
    refuse_theirs(found, theirs, words, "given", False)
    return words, "quote not verified"


def cmd_edit(root, args):
    """Change a ruling as the operator ordered: the text of its line, the title and points of its document, a header
    bullet with the date and a quote of the order, all of them or none. The id stays."""
    try:
        rid = args.id.strip()
        parse_when(rid)
        path = os.path.realpath(os.path.join(args.target, LIST_NAME) if os.path.isdir(args.target) else args.target)
        if os.path.basename(path) != LIST_NAME or not os.path.isfile(path):
            raise Refused("%s is not a rulings list" % args.target, "name the %s, or its folder" % LIST_NAME)
        text, points = args.text.strip(), [p.strip() for p in args.point] if args.point else None
        heading = args.title.strip() if args.title is not None else None
        for what, value, cap in [("the text", text, POINT_LIMIT)] + [("a point", p, POINT_LIMIT) for p in points or []] \
                + ([("the title", heading, TITLE_LIMIT)] if heading is not None else []):
            if not value or breaks(value):
                raise Refused("%s must be one line with words in it" % what, "write it as one sentence")
            if len(value) > cap:
                raise Refused("%s is %d characters, over %d: %s" % (what, len(value), cap, value[:60]),
                              "shorten it, and give the ruling in full with --point, one per point")
        whole = read_text(path)
        k, ln, m = line_of(whole, rid, shown(path))
        if m["status"] == "superseded":
            raise Refused("%s is superseded%s" % (rid, " by " + m["arrow"] if m["arrow"] else ""), "edit the ruling that "
                          "replaced it")
        folder = os.path.dirname(path)
        own = own_document(root, path, rid, m["links"])
        long = len(text) > TITLE_LIMIT
        if long and not (own and points in (None, [text]) and restated(m["text"], resolve(root, path, own))):
            raise Refused("the text is %d characters, over %d: %s" % (len(text), TITLE_LIMIT, text[:60]),
                          "shorten it, and give the ruling in full with --point, one per point")
        if long != (heading is not None):
            raise Refused("a text over %d characters needs a --title for the document" % TITLE_LIMIT if long else
                          "--title goes only with a text over %d characters" % TITLE_LIMIT,
                          "pass --title with a heading of at most %d characters" % TITLE_LIMIT if long else "leave --title out")
        words, by = order_of(root, args, rid)
        bullet = "%s %s, %s" % (EDITED_BULLET, iso_of(now())[:10], by)
        message = None
        if own:
            doc, link = resolve(root, path, own), None
            if os.path.islink(doc) or not os.path.isfile(doc):
                raise Refused("%s is not a plain file" % own, "put the document itself in the list's folder")
            body, changed = edited_document(read_text(doc), text, points, bullet, words, own, heading)
        else:
            changed = points is not None
        if m["text"] == text and not changed:
            raise Refused("the ruling already reads so", "pass the ruling as it reads after the change")
        if not own:
            message = message_of(root, rid, args.project_dir)
            replaces = [e["id"] for _, _, _, e in rows([path]) if isinstance(e, dict) and e["status"] == "superseded"
                        and e["arrow"] == rid]
            name, body = new_document(folder, m, text, points, bullet, words, message, line_parts(ln, m)[1], replaces)
            doc = os.path.join(folder, name)
            near = [os.path.relpath(doc, root)] if inside(root, doc) else []
            link = next((x for x in near if path_of(x) == x and not any(c in x for c in ",;[]")), name)
        lines = whole.split("\n")
        lines[k] = lines[k].replace(ln, line_with(ln, m, text, link))
        write_both((doc, body), (path, "\n".join(lines)))
    except Refused as e:
        print("refused: %s; nothing is changed" % e)
        return 3
    print("edited: %s, %s:%d" % (rid, shown(path), k + 1))
    print("document: %s%s" % (shown(doc), "" if own else " (new)"))
    print("order: %s" % by)
    if not own:
        asked = message and message["question"]
        print("the new document says final and %s, and its ruling message is %s: correct what is wrong before anyone "
              "reads it" % ("quotes the question found before his message" if asked else "stated unasked",
                            "quoted from the session" if message else "not available: none was found"))
        if asked and message.get("long"):
            print("replace %s in it with the numbered points of the question, one line each, at most %d characters, no "
                  "reasons" % (POINTS, POINT_LIMIT))
    if m["status"] == "landed":
        print("the ruling has landed: %s may still state it as it was" % (m["arrow"] or "its home"))
    return 0


# --- commands -------------------------------------------------------------------------------------------

def date_in(line, latest):
    """The unix seconds of the first ISO date in a line, with its time when it carries one in UTC, else None. A date in
    a path, or after `latest` (a deadline), is not when the line was said."""
    def digits(shape, text):
        return len(text) == len(shape) and all(
            c.isascii() and c.isdigit() if x == "0" else c == x for x, c in zip(shape, text))
    for i in range(len(line) - 9):
        if not digits("0000-00-00", line[i:i + 10]) or i and (line[i - 1].isalnum() or line[i - 1] in "-/_"):
            continue
        rest = line[i + 10:]
        when = line[i:i + 10]
        if digits("T00:00:00", rest[:9]) and rest[9:10] in ("Z", "."):
            when += rest[:9] + "Z"
        elif digits("T00:00Z", rest[:7]):
            when += rest[:7]
        elif rest[:1] and (rest[0].isalnum() and rest[0] != "T" or rest[0] in "-/_"):
            continue
        try:
            seconds = parse_when(when)[0]
        except Refused:
            continue
        if 10 ** 9 <= seconds <= latest:
            return seconds
    return None


def hand_lines(root, files, at=None):
    """[(file, n, line, what is wrong, the id it would take)] for every hand-written line. The id's time is the date in
    the line, else `at`, else now; one already taken, or offered above, gets the next suffix."""
    latest = now()
    other = parse_when(at)[0] if at is not None else latest
    out, under = [], None
    read = [(p, [(n, ln) for n, ln in enumerate(read_lines(p) or [], 1) if hand_bullet(ln)]) for p in files]
    carried = [parse_id(hand_bullet(ln)[1]) for _, hand in read for _, ln in hand]
    offered = {own[0] for own in carried if own}  # an id a later line carries is not offered to an earlier one
    kept = set()
    for p, hand in read:
        if hand and under is None:
            under = ids_under(root)
        taken = taken_ids(root, p, under) if hand else set()
        listed = {m["id"] for _, _, _, m in rows([p]) if isinstance(m, dict)} | (under or set())
        for n, ln in hand:
            mark, text = hand_bullet(ln)
            own = parse_id(text)
            wrong = [] if mark == "-" else ["the bullet is not '- '"]
            if own:
                rid, text = own
                if rid in listed or rid in kept:
                    wrong.append("its id is on another line")
                    rid = free_id(id_seconds(rid), taken | offered)
                kept.add(rid)
            else:
                wrong.append("no WR id")
                when = date_in(text, latest)
                rid = free_id(other if when is None else when, taken | offered)
                text = " - " + text
            offered.add(rid)
            try:
                parse_entry("- %s%s" % (rid, text))
            except Malformed as e:
                wrong.append(str(e))
            out.append((p, n, ln, "; ".join(wrong), rid))
    return out


def cmd_list(root, target, at=None):
    files, _ = select(target, is_shown)
    if not files:
        print("warn: no rulings list for %s" % target, file=sys.stderr)
    try:
        hand = {(p, n): (wrong, rid) for p, n, _, wrong, rid in hand_lines(root, files, at)}
    except Refused as e:
        print("refused: %s" % e)
        return 3
    for p in files:
        entries = {n for _, n, _, _ in rows([p])}
        for n, ln in enumerate(read_lines(p) or [], 1):
            if (p, n) in hand:
                print("%s:%d  hand-written (%s; its id would be %s): %s" % ((shown(p), n) + hand[p, n] + (ln,)))
            elif n in entries:
                print("%s:%d  %s" % (shown(p), n, ln[2:]))
    return 0


def cmd_pending(target):
    lists, skipped = select(target)
    for s in skipped:
        print("skip: %s (%s)" % (shown(s), IGNORE_MARK), file=sys.stderr)
    for p, n, ln, m in rows(lists):
        if isinstance(m, dict) and m["status"] == "pending":
            print("%s:%d  %s" % (shown(p), n, ln[2:]))
    return 0


def cmd_check(root, target, at=None):
    files, skipped = select(target, is_shown)
    lists = [p for p in files if is_list(p)]
    try:
        hand = hand_lines(root, files, at)
    except Refused as e:
        print("refused: %s" % e)
        return 3
    by_hand = {(p, n) for p, n, _, _, _ in hand}
    errors, warns = [], []
    if target is not None and not lists:
        if os.path.isdir(target):
            if not files:
                warns.append("no rulings list for %s" % target)
        else:
            errors.append("%s is not a rulings list" % target)
    all_rows = rows(lists)
    seen = {}
    for p, n, ln, m in all_rows:
        if isinstance(m, dict):
            seen.setdefault(m["id"], []).append("%s:%d" % (shown(p), n))
    for rid, where in sorted(seen.items()):
        if len(where) > 1:
            errors.append("%s appears on more than one line: %s" % (rid, ", ".join(where)))
    for p, n, ln, m in all_rows:
        where = "%s:%d" % (shown(p), n)
        if isinstance(m, Malformed):
            errors.append("%s: MALFORMED entry (%s): %s" % (where, m, ln))
            continue
        if m is None:
            if (p, n) not in by_hand:
                warns.append("%s: not a ruling line: %s" % (where, ln))
            continue
        folder = os.path.dirname(p)
        for link in m["links"]:
            if not opens(root, p, link):
                errors.append("%s: links %s, which does not exist" % (where, link))
                continue
            full = resolve(root, p, link)
            if DOC_TAG in os.path.basename(link) and os.path.dirname(os.path.realpath(full)) == os.path.realpath(folder):
                for tw in terse_warnings(full):
                    warns.append("%s: %s: %s" % (where, link, tw))
                aes = attribution_errors(full)
                legacy = id_seconds(m["id"]) < ATTRIBUTION_FROM  # the ruling's own time, not the file or git, says how old
                for ae in aes:  # a document written before the rule only warns: it is not rewritten for it
                    (warns if legacy else errors).append("%s: %s: %s" % (where, link, ae))
                left = unfilled(full)
                if left:
                    errors.append("%s: %s still holds %s (a document that was never filled)" % (where, link, left))
        docs = [x for x in m["links"] if DOC_TAG in os.path.basename(x) and in_folder(root, p, x)]
        has_doc = bool(docs)
        if has_doc and len(m["text"]) > TITLE_LIMIT and not any(restated(m["text"], resolve(root, p, x)) for x in docs):
            warns.append("%s: the line title is %d characters, over %d" % (where, len(m["text"]), TITLE_LIMIT))
        if len(m["text"]) > TEXT_LIMIT and not has_doc:
            warns.append("%s: ruling text is %d characters and links no document" % (where, len(m["text"])))
        if m["who"].lower() in ROLE_WORDS:
            warns.append("%s: who '%s' is a role word, not a person" % (where, m["who"]))
        if m["status"] in ("pending", "rejected") and " -> " in m["text"] + " ":  # also an arrow at the end or before the evidence
            warns.append("%s: an arrow ' -> ' belongs only on a landed or superseded line" % where)
        if m["status"] == "landed":
            if not m["arrow"]:
                warns.append("%s: landed without an arrow" % where)
            else:
                for home in m["arrow"].split(","):
                    hp = home_path(home)
                    if hp is None or not opens(root, p, hp):
                        errors.append("%s: arrow to %s, which does not open" % (where, home.strip()))
        elif m["status"] == "superseded":
            if not m["arrow"]:
                warns.append("%s: superseded without an arrow" % where)
            elif m["arrow"] == m["id"]:
                errors.append("%s: superseded by itself" % where)
            elif m["arrow"] not in seen:
                errors.append("%s: superseded by %s, which is in no list read" % (where, m["arrow"]))
    nxt = {m["id"]: m["arrow"] for _, _, _, m in all_rows
           if isinstance(m, dict) and m["status"] == "superseded" and m["arrow"] and m["arrow"] != m["id"]}
    looped = set()
    for start in sorted(nxt):
        path, cur = [], start
        while cur in nxt and cur not in path:
            path.append(cur)
            cur = nxt[cur]
        if cur in path and not looped & set(path[path.index(cur):]):
            loop = path[path.index(cur):]
            looped |= set(loop)
            errors.append("superseded in a loop: %s" % " -> ".join(loop + [cur]))
    for p in files:
        if p not in lists and any(m is not None for _, _, _, m in rows([p])):
            warns.append("%s: its first bullet is hand-written, so its ruling lines are not checked" % shown(p))
    for p, n, ln, wrong, rid in hand:
        warns.append("%s:%d: not a ruling line (%s; its id would be %s): %s" % (shown(p), n, wrong, rid, ln))
    for e in errors:
        print("FAIL: " + e)
    for w in warns:
        print("warn: " + w)
    for s in skipped:
        print("skip: %s (%s)" % (shown(s), IGNORE_MARK))
    nl, nr, ns = len(lists), len(all_rows), len(skipped)
    print(f"rulings: {nl} list{'' if nl == 1 else 's'}, {nr} line{'' if nr == 1 else 's'}, "
          f"{len(errors)} FAIL, {len(warns)} warn" + (f", {ns} skipped" if ns else ""))
    return 1 if errors else 0


def cmd_home(root, home):
    hp = home_path(home)
    n = os.path.normpath(os.path.abspath(os.path.join(root, hp))) if hp is not None and not os.path.isabs(hp) else None
    if n is not None and inside(root, n) and os.path.exists(n):
        print("opens: %s" % hp)
        return 0
    print("does not open: %s; next: name a path from the root that exists, or pass --root <dir>" % home)
    return 1


def breaks(text):
    """True when a reader would show a text that is one line here as more than one."""
    return text.splitlines() not in ([], [text])


def kept_parts(text):
    """What a tidy may not change: every line of an attribution part, every quote-looking line anywhere, and the
    Ruled by / Provenance / Quote / Edited / Replaces / Standing bullets. Lines are compared exactly, end of line included."""
    out, cur = [], None
    for ln in text.split("\n"):
        h = heading2(ln)
        if h is not None:
            cur = h
            if h in ATTRIBUTION_PARTS:
                out.append(("heading", ln))
            continue
        if cur in ATTRIBUTION_PARTS or ln.lstrip().startswith(">"):
            out.append((cur, ln))
        elif ln.startswith(("- Ruled by:", "- Provenance:", "- Replaces:", "- Standing:", QUOTE_BULLET, EDITED_BULLET)):
            out.append(("header", ln))
    while out and out[-1][1].strip() == "" and out[-1][0] != "heading":  # trailing blank lines of the last part
        out.pop()
    return [(c, l) for c, l in out if l.strip() or c in ATTRIBUTION_PARTS]


def listed_in_folder(root, doc):
    """True when an entry line of the rulings.md in the document's own folder links it (its parsed links, not text)."""
    lst = os.path.join(os.path.dirname(os.path.abspath(doc)), LIST_NAME)
    want = os.path.realpath(doc)
    for ln in read_lines(lst) or []:
        try:
            m = parse_entry(ln)
        except Malformed:
            continue
        for link in (m or {}).get("links", []):
            full = resolve(root, lst, link)
            if full and os.path.realpath(full) == want:
                return True
    return False


def cmd_tidy(root, doc, draft):
    """Replace a ruling document with a form-only rewrite: refused unless its quotes and attribution are unchanged."""
    def refuse(why, step, code=1):
        print("tidy: refused -- %s; the document is unchanged; next: %s" % (why, step))
        return code
    def place(path):
        folder, name = os.path.split(os.path.abspath(path))
        return os.path.join(os.path.realpath(folder), name)
    if place(draft) != place(doc) + ".tidy":
        return refuse("the draft must be named %s.tidy" % shown(doc), "rename the draft")
    if DOC_TAG not in os.path.basename(doc):
        return refuse("%s is not a ruling document" % shown(doc),
                      "name a document called <yymmdd>-<number>%s<topic>.md" % DOC_TAG)
    if os.path.islink(doc) or os.path.islink(draft) or not os.path.isfile(doc) or not os.path.isfile(draft):
        return refuse("the document and its draft must be plain files, not links",
                      "write both as files at those two paths")
    if not listed_in_folder(root, doc):
        return refuse("no rulings.md in the document's folder links %s" % shown(doc),
                      "put the document's path first in the brackets of its line, then run tidy again")
    try:
        with open(doc, "rb") as f:
            old = f.read().decode("utf-8")
        with open(draft, "rb") as f:
            new = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as err:
        return refuse("a file does not read as UTF-8 (%s)" % type(err).__name__, "save it as UTF-8")
    a, b = kept_parts(old), kept_parts(new)
    if a != b:
        i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        line = (a[i] if i < len(a) else b[i])[1]
        return refuse("a quote or the attribution changed or moved (%d kept lines before, %d after; first at: %s)"
                      % (len(a), len(b), line.strip()[:60]), "copy those lines from the document into the draft as they are")
    kept = set(old.split("\n"))
    for n, ln in enumerate(new.split("\n"), 1):
        if ln not in kept and breaks(ln[:-1] if ln.endswith("\r") else ln):
            return refuse("line %d of the draft holds a line break inside it, so it reads as two lines" % n,
                          "write it as one line, or as two")
    folder = os.path.dirname(os.path.abspath(doc))
    fd, tmp = tempfile.mkstemp(prefix=".tidy-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(new.encode("utf-8"))
        os.chmod(tmp, os.stat(doc).st_mode & 0o7777)  # the document keeps its mode
        os.replace(tmp, doc)
    except OSError as err:
        if os.path.exists(tmp):
            os.remove(tmp)
        return refuse("cannot write (%s)" % err, "make the folder writable, then run tidy again", 2)
    os.remove(draft)
    print("tidy: %s rewritten; %d quote and attribution lines unchanged" % (shown(doc), len(a)))
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=argparse.SUPPRESS, help="folder that paths in a list resolve from")
    ap = argparse.ArgumentParser(prog="rulings.py", description="rulings lists", parents=[common])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("list", parents=[common])
    lp.add_argument("target")
    sub.add_parser("pending", parents=[common]).add_argument("target", nargs="?")
    cp = sub.add_parser("check", parents=[common])
    cp.add_argument("target", nargs="?")
    for p in (lp, cp):
        p.add_argument("--at", help="when the hand-written lines that carry no date were said (default: now): unix"
                                    " seconds, YYYY-MM-DD or YYYY-MM-DDTHH:MM[:SS]Z (UTC)")
    sub.add_parser("home", parents=[common]).add_argument("home")
    tp = sub.add_parser("tidy", parents=[common], help="replace a ruling document with a form-only rewrite")
    tp.add_argument("document")
    tp.add_argument("draft")
    fp = sub.add_parser("find", parents=[common], help="the operator's message and the question before it")
    g = fp.add_mutually_exclusive_group(required=True)
    g.add_argument("--at", help="WR-id, unix seconds: the operator message at that second")
    g.add_argument("--quote", help="text the operator message holds")
    g.add_argument("--since", help="`session` (the newest transcript), or a WR-id, unix seconds or YYYY-MM-DD (UTC):"
                                   " every operator message from then, in every transcript written since (a sweep)")
    fp.add_argument("--session", help="a transcript file or session id to read instead")
    fp.add_argument("--project-dir", help="the folder holding the transcripts")
    fp.add_argument("--fill", help="a ruling document whose placeholders take the quotes")
    fp.add_argument("--ask", help="WR-id of the operator's earlier ask, quoted into {{ask}} (with --at and --fill)")
    fp.add_argument("--question", help="the assistant message he answered, by its message id (the `question:` line; an"
                                       " unknown id is refused with the last ones listed)")
    fp.add_argument("--ruling", type=int, help="with several rulings of one message: which one, from 1; prints its id")
    up = sub.add_parser("unverified", parents=[common], help="fill a ruling document with words the lookup cannot confirm")
    up.add_argument("document", help="a ruling document whose placeholders take the words; its header gets the mark")
    up.add_argument("--message", required=True, help="the operator's words as the conversation shows them; `-` reads"
                                                     " them from standard input")
    up.add_argument("--question", help="the question he answered, for {{question}} (or `-`)")
    up.add_argument("--ask", help="his earlier ask, for {{ask}} (or `-`)")
    up.add_argument("--at", help="when he said it: unix seconds, YYYY-MM-DD or YYYY-MM-DDTHH:MM[:SS]Z (UTC), default now;"
                                 " a WR-id already in a list is kept as it is")
    up.add_argument("--session", help="the session to search first; no other is read then")
    up.add_argument("--project-dir", help="the folder holding the transcripts")
    up.add_argument("--provenance", choices=("typed", "dialog", "stated-outside"),
                    help="default: typed, or stated-outside when there is no session record")
    ep = sub.add_parser("edit", parents=[common], help="change a ruling the operator ordered changed: its line and its"
                                                       " document together, the id kept")
    ep.add_argument("target", help="the rulings.md, or its folder")
    ep.add_argument("id", help="the WR-id of the ruling")
    ep.add_argument("--text", required=True, help="the ruling as it now reads, in one sentence of at most %d characters,"
                                                  " or %d for a restated one" % (TITLE_LIMIT, POINT_LIMIT))
    ep.add_argument("--title", help="the document's heading, at most %d characters; only with a longer --text" % TITLE_LIMIT)
    ep.add_argument("--point", action="append", help="a point of the ruling as it now reads, once per point; with none,"
                                                     " the text is the one point")
    eg = ep.add_mutually_exclusive_group(required=True)
    eg.add_argument("--by", help="WR-id of the operator's message that ordered the edit; it is looked up and quoted")
    eg.add_argument("--by-words", help="that message as the conversation shows it, when the lookup does not find it; `-`"
                                       " reads it from standard input; quoted as not verified")
    ep.add_argument("--session", help="the session that holds the message that ordered the edit")
    ep.add_argument("--project-dir", help="the folder holding the transcripts")
    args = ap.parse_args(argv)
    root = root_dir(getattr(args, "root", None))
    if args.cmd == "list":
        return cmd_list(root, args.target, args.at)
    if args.cmd == "pending":
        return cmd_pending(args.target)
    if args.cmd == "home":
        return cmd_home(root, args.home)
    if args.cmd == "find":
        return cmd_find(root, args)
    if args.cmd == "unverified":
        return cmd_unverified(root, args)
    if args.cmd == "tidy":
        return cmd_tidy(root, args.document, args.draft)
    if args.cmd == "edit":
        return cmd_edit(root, args)
    return cmd_check(root, args.target, args.at)


if __name__ == "__main__":
    sys.exit(main())
