"""Which skills a task should name, proposed from the skill inventory the caller
fetched.

`propose(manifest, phase, task, inventory)` is pure: it reads its arguments and
nothing else, so every add path and the materializer ask one rule, and a caller
that has no inventory passes `{}` and gets no proposals. The inventory is a
discovery result (`_panel_discovery.discover`): `{"skills": [{name, description,
source, path, travels, travelsBasis}, ...]}`.

A skill is proposed when its NAME matches the task: the language of a declared
file's extension, a framework or directory word of a declared path, the tag of an
area whose root holds a declared file, or a word of the task's subject. The
description is not read for a match: installed plugins mention languages in
passing ("works with Python and Node"), and reading it proposed every such skill
for every `.py` file, while a name states what the skill is for. The plan and area defaults are never
proposed, since they resolve for every task in the area anyway, and a task that
names a skill already or opted out with `skills: null` is left alone for that
name or wholly.

`portable` is `_skill_places.loaded_verdict` over the scan record: True only when
the copy travels with a clone. A caller writes the portable proposals and offers
the rest for vendoring; it never writes a skill only one home directory holds.
"""
import os
import re
import sys

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _areas  # noqa: E402  (resolve_skills, registry, root_of: the defaults and the roots)
import _skill_places  # noqa: E402  (loaded_verdict: the one portability verdict)


# A declared file's extension, as the words a skill's name or description uses
# for that language.
LANGUAGE_WORDS = {
    ".py": ("python",), ".pyi": ("python",),
    ".js": ("javascript",), ".mjs": ("javascript",), ".cjs": ("javascript",),
    ".jsx": ("javascript", "react"), ".ts": ("typescript",),
    ".tsx": ("typescript", "react"), ".css": ("css",), ".scss": ("css", "sass"),
    ".html": ("html",), ".go": ("go", "golang"), ".rs": ("rust",),
    ".java": ("java",), ".kt": ("kotlin",), ".rb": ("ruby",), ".php": ("php",),
    ".cs": ("csharp", "dotnet"), ".swift": ("swift",), ".sql": ("sql",),
    ".sh": ("shell", "bash"), ".md": ("markdown",),
}

# Words too common in skill names and paths to mean a match on their own.
_GENERIC = frozenset((
    "src", "lib", "app", "apps", "test", "tests", "spec", "main", "index", "code",
    "writing", "review", "skill", "skills", "file", "files", "the", "and", "for",
    "with", "fix", "add", "use", "new", "docs", "doc", "plugins", "scripts",
))

_WORD = re.compile(r"[a-z0-9]+")


def _words(text):
    """The lower-case words of `text` that can carry a match."""
    return set(w for w in _WORD.findall(str(text or "").lower())
               if len(w) > 2 and w not in _GENERIC)


def _path_of(entry):
    """A `files` entry as a slash path with any `:line-range` suffix dropped."""
    return re.sub(r":\d+(-\d+)?\Z", "", str(entry).replace("\\", "/"))


def _file_reasons(path, manifest):
    """`[(word, basis), ...]` a declared file offers: its language, its path
    words, and the tag of every area whose root holds it."""
    reasons = [(w, "%s is %s by its extension" % (path, w))
               for w in LANGUAGE_WORDS.get(os.path.splitext(path)[1].lower(), ())]
    reasons.extend((w, "%s sits under a directory named %s" % (path, w))
                   for w in sorted(_words(os.path.dirname(path))))
    for tag, entry in sorted(_areas.registry(manifest).items()):
        root = _areas.root_of(entry)
        if root and root != "." and (path + "/").startswith(root + "/"):
            reasons.extend((w, "%s is under area %s's root %s" % (path, tag, root))
                           for w in sorted(_words(tag)))
    return reasons


def _match(entry, reasons, subject):
    """The basis on which a scan entry matches, or None."""
    name_words = _words(entry.get("name"))
    for word, basis in reasons:
        if word in name_words:
            return "%s, and skill %s names %s" % (basis, entry.get("name"), word)
    hit = sorted(name_words & subject)
    if hit:
        return "the task's subject says %s, which skill %s names" % (
            hit[0], entry.get("name"))
    return None


def propose(manifest, phase, task, inventory):
    """`[{name, why, source, portable, portableBasis}, ...]` in inventory order.

    `portable` is True, False or None (unknown); a caller writes only True."""
    task = task or {}
    if _areas.skills_opted_out(task):
        return []
    present = set(_areas.resolve_skills(manifest, phase, task))
    reasons = []
    for f in task.get("files") or []:
        if isinstance(f, str) and f.strip():
            reasons.extend(_file_reasons(_path_of(f.strip()), manifest))
    subject = _words("%s %s" % (task.get("title") or "", task.get("description") or ""))
    out = []
    for entry in (inventory or {}).get("skills") or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        name = entry["name"]
        if name in present or any(p["name"] == name for p in out):
            continue
        why = _match(entry, reasons, subject)
        if why is None:
            continue
        verdict = _skill_places.loaded_verdict(entry, None) or {}
        out.append({"name": name, "why": why, "source": entry.get("source"),
                    "portable": verdict.get("travels"),
                    "portableBasis": verdict.get("basis")
                    or "the scan recorded no copy of it"})
    return out


def portable_names(proposals):
    """The names of the proposals a plan may carry: those that travel."""
    return [p["name"] for p in proposals if p.get("portable") is True]


# What every proposal line opens with: the short form a verb prints keeps a line
# with this lead as a decision of the write.
LEAD = "skills:"


def report_lines(task_id, proposals):
    """The lines a writer prints for one task's proposals, the basis on each."""
    if not proposals:
        return ["%s no skill in the inventory matches %s, so none proposed"
                % (LEAD, task_id)]
    lines = []
    for p in proposals:
        if p.get("portable") is True:
            lines.append("%s %s proposed for %s - %s" % (LEAD, p["name"], task_id,
                                                         p["why"]))
        else:
            lines.append("%s %s NOT written for %s - %s; %s. To use it, vendor it "
                         "into this project's .claude/skills/ and add it with "
                         "--skills" % (LEAD, p["name"], task_id, p["why"],
                                       p["portableBasis"]))
    return lines
