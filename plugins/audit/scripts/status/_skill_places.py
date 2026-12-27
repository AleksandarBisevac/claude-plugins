#!/usr/bin/env python3
"""
Where a named skill lives - the one answer, asked by the launcher that loads a task's
skills into the session it starts (`run-agent-session.py`) and by `/audit:doctor`'s
check of the skill names a plan uses (`_doctor_policy.check_plan_skills`).

WHY ONE FUNCTION. The launcher searched the project, then the user's directory; doctor
asked a machine-wide scan whether the name existed anywhere. Two answers to one
question is how doctor goes green over a name the launcher then refuses to start with,
or the reverse - and the order they disagreed about was the one thing Claude Code
documents. Docs, code.claude.com/docs/en/skills, "Resolve skills that share a name":
"Enterprise over personal, and personal over project", with plugin skills namespaced
`plugin-name:skill-name` beside the local ones. The docs say nothing about a local skill
shadowing a plugin's, so a `plugin:skill` name is read from that plugin only: falling
back to a personal or project skill of the same bare name would load something the plan
did not name.

THE ORDER for a bare name is the user's skills (`<claude home>/skills`), the tree's
`.claude/skills`, then the running plugin's own `skills/`. The enterprise tier is not
searched: nothing here can read where a managed install keeps it, and it would outrank
the first of these.

NO SECOND MODE. Doctor once passed the machine-wide scan as a wider fallback, so a bare
name that was only some other installed plugin's skill resolved in doctor and was
refused by the launcher - the green-then-refused shape this module exists to remove. A
session loads a bare name from the places above and nothing else, so there is exactly
one answer and both callers read it. What the scan can still add is a sentence
about a name this refuses; that is doctor's wording and stays there.

Nothing here reads the environment: the home, the tree and the plugin root arrive as
arguments, and `_claude_home.claude_home()` is how a caller finds the first of them.
This module carries no `--selftest` of its own; its cases live in
`tests/test__skill_places.py`.
"""
import json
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

# A skill name, or either half of `plugin:skill`. It becomes a directory name under
# three roots, so a separator, a dot-only name or a leading dot never reaches a path.
SKILL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# --- the running plugin ----------------------------------------------------------
def plugin_name(plugin_root):
    """The name in the plugin's own manifest, or None when it cannot be read - then
    no `plugin:skill` name matches, and a caller says so."""
    path = os.path.join(plugin_root, ".claude-plugin", "plugin.json")
    try:
        with open(path, encoding="utf-8") as fh:
            name = json.load(fh).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return name if isinstance(name, str) and name else None


# --- where a name can live -------------------------------------------------------
def _labelled_places(name, tree, user_home, plugin_root, running):
    """`([(source, path), ...], problem)`: the SKILL.md paths for `name`, in the
    order they win, each beside the tier it belongs to - or the reason the name is no
    skill name at all."""
    head, sep, tail = name.partition(":")
    parts = [head, tail] if sep else [head]
    if not all(SKILL_NAME.match(p) for p in parts):
        return [], "%r is not a skill name (letters, digits, '.', '_' and '-', "\
                   "optionally as plugin:skill)" % name
    own = ("plugin", os.path.join(plugin_root, "skills", parts[-1], "SKILL.md"))
    if sep:
        return ([own] if head == running else []), None
    return [("personal", os.path.join(user_home, "skills", name, "SKILL.md")),
            ("project", os.path.join(tree, ".claude", "skills", name, "SKILL.md")),
            own], None


def skill_places(name, tree, user_home, plugin_root, running):
    """`(places, problem)`: the SKILL.md paths a session in `tree` would read `name`
    from, in the order it prefers them, or the reason `name` is no skill name. A
    qualified name has one place when its plugin is the running one and none when it
    is not."""
    labelled, problem = _labelled_places(name, tree, user_home, plugin_root, running)
    return [path for _source, path in labelled], problem


def resolve_skill(name, tree, user_home, plugin_root, running):
    """`{"found", "path", "source", "places", "problem"}` for one name.

    `found` is the answer; `path` is the SKILL.md it was found at; `source` is
    `personal`, `project` or `plugin`. `places` is every path looked in, in order, so
    a refusal can name them, and `problem` is the reason the name is no skill name -
    `found` is then False. A name nothing holds has `found` False and `problem` None:
    two different answers, kept apart.
    """
    labelled, problem = _labelled_places(name, tree, user_home, plugin_root, running)
    places = [path for _source, path in labelled]
    if problem:
        return {"found": False, "path": None, "source": None, "places": [],
                "problem": problem}
    for source, path in labelled:
        if os.path.isfile(path):
            return {"found": True, "path": path, "source": source, "places": places,
                    "problem": None}
    return {"found": False, "path": None, "source": None, "places": places,
            "problem": None}


# --- the copy a session loads, graded for a clone --------------------------------
# What each tier means for a clone of the tree, worded the way
# `_panel_discovery.grade_entry` words the same tier. That module grades what the
# machine scan saw; this grades the copy `resolve_skill` found, which is the copy a
# session loads, and the two must not disagree about one tier -
# `tests/test__skill_places.py` holds them to the same answer. A home directory
# never travels; a project skill is graded as committed, as the scan grades it; the
# plugin tier here is only ever the RUNNING plugin's own skill, which travels with
# the plugin that runs the plan.
_TIER_VERDICTS = {
    "personal": (False, "a session loads the personal copy at %s, which lives in "
                        "a home directory no clone carries"),
    "project": (True, "a session loads the project copy at %s, committed under "
                      ".claude/, so a clone gets it"),
    "plugin": (True, "a session loads the running plugin's own copy at %s, and "
                     "that plugin is what runs the plan"),
}


def same_file(first, second):
    """True iff both paths are given and name one file, symlinks resolved. The one
    comparison of a scan entry's path against the path `resolve_skill` found."""
    if not first or not second:
        return False
    return os.path.normcase(os.path.realpath(first)) == \
        os.path.normcase(os.path.realpath(second))


def loaded_verdict(entry, hit):
    """`{"travels", "basis", "graded"}` for the copy a session loads, or None when
    no copy is known at all.

    `entry` is the machine scan's record for the name (`travels`, `travelsBasis`,
    `path`) or None; `hit` is `resolve_skill`'s answer. The scan keeps ONE copy per
    name in its own order and may read another home than the resolver, so its
    verdict can describe a file nobody loads. It stands only when it is about the
    resolved file, or when nothing resolved and the scan's copy is the only one the
    name can mean (`graded` "scan"). Otherwise the resolved file is graded by the
    tier it was found in (`graded` "tier") - a personal copy, found under another
    home or under a directory the scan read differently, does not travel, whatever
    the scan said about the copy it kept.

    `travels` is True, False or None; None is UNKNOWN and never folded into False.
    """
    found = bool(hit and hit.get("found"))
    if entry is not None and (not found
                              or same_file(entry.get("path"), hit.get("path"))):
        return {"travels": entry.get("travels"),
                "basis": entry.get("travelsBasis") or "no basis was recorded",
                "graded": "scan"}
    if not found:
        return None
    tier = _TIER_VERDICTS.get(hit.get("source"))
    if tier is None:
        return {"travels": None,
                "basis": "found at %s in the tier %r, which this grading does not "
                         "know, so whether it travels is UNKNOWN"
                         % (hit.get("path"), hit.get("source")),
                "graded": "tier"}
    return {"travels": tier[0], "basis": tier[1] % (hit.get("path"),),
            "graded": "tier"}


# --- names a clone could not load ------------------------------------------------
def inventory_by_name(found):
    """`{name: scan entry}` for a discovery result's `skills`: the record
    `loaded_verdict` takes as `entry`. A record with no name is not one a name can
    look up, and the last record of a name stands."""
    have = {}
    for entry in ((found or {}).get("skills") or []):
        if isinstance(entry, dict) and entry.get("name"):
            have[entry["name"]] = entry
    return have


def stranded_names(names, inventory, tree, user_home, plugin_root):
    """`[(name, basis), ...]` for the names whose loaded copy would not survive a
    clone, in the order given.

    A name qualifies only on a verdict of `travels` False. A name neither the
    inventory nor the resolver has seen has no verdict, and one whose verdict is
    UNKNOWN is not folded into False: refusing takes a basis, and there is none.
    `inventory` is `inventory_by_name`'s mapping. The home, the tree and the plugin
    root arrive as arguments, as everywhere in this module."""
    running = plugin_name(plugin_root)
    stranded = []
    for name in names:
        hit = resolve_skill(name, tree, user_home, plugin_root, running)
        verdict = loaded_verdict(inventory.get(name), hit)
        if verdict is not None and verdict["travels"] is False:
            stranded.append((name, verdict["basis"]))
    return stranded
