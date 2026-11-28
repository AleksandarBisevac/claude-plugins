#!/usr/bin/env python3
"""
The cases for `_help_lints.py` - the drift checks between the help schema and the
vocabularies, argparse choices and fields it describes, which were the second half of
`_help.py` before the lints left the plugin.

`L` is the module under test and `M` is `_help`. The cases for what stayed are in
`tests/test__help.py`.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (the repo anchors)
import _manifest_merge as _merge                   # noqa: E402  (the newest records)
import _manifest_vocab as _vocab                   # noqa: E402  (as _help imports it)
import _help as M                                  # noqa: E402
import _help_lints as L                          # noqa: E402


# --- what the plugin writes for itself ------------------------------------------
# The one source is the schema: a node, or the `$def` it mounts, carrying
# `readOnly: true` is a record the plugin writes for itself, and `_help` leaves it
# out of what the help drawer serves. These helpers are the check on that mark in
# both directions - an unmarked machine record is found, a marked author field is
# refused - and `pw1`-`pw7` below are its cases. It is a case here rather than a
# lint in `_help_lints` because a lint there is a gate `tools/prove-gates.py`
# derives and owes rows to.
def _authored(doc):
    """The walk of `doc` less what the plugin writes for itself, or None on a
    build whose walk has no such reading."""
    try:
        return M._walk_schema(doc, authored=True)["fields"]
    except TypeError:
        return None


def _kind_path(kind):
    """The help table's spelling of a `_manifest_merge` kind - `phase.drive` is
    `phases[].drive` - read off `ELEMENT_KINDS`, or None for a kind it cannot
    place."""
    head, _, rest = kind.partition(".")
    if head == "plan":
        base = ""
    else:
        parent = next((lst for lst, el in sorted(_merge.ELEMENT_KINDS.items())
                       if el == head), None)
        if parent is None:
            return None
        owner, _, name = parent.rpartition(".")
        above = _kind_path(owner)
        if above is None:
            return None
        base = (above + "." if above else "") + name + "[]"
    return ".".join(p for p in (base, rest) if p)


def _mount_marks(node, where="#"):
    """Every place in a schema document that marks a `$ref` mount rather than
    the shape it mounts."""
    out = []
    if isinstance(node, dict):
        if "$ref" in node and node.get("readOnly") is True:
            out.append(where)
        for key, val in sorted(node.items()):
            out.extend(_mount_marks(val, "%s/%s" % (where, key)))
    elif isinstance(node, list):
        for i, val in enumerate(node):
            out.extend(_mount_marks(val, "%s/%d" % (where, i)))
    return out


def _data_paths(value, prefix=""):
    """Every path a plan document carries, in the help table's spelling: a list's
    items are `[]`; a map's keys come out as written, and only a path the schema
    walk also holds is ever compared."""
    out = set([prefix]) if prefix else set()
    if isinstance(value, dict):
        for key, sub in value.items():
            out |= _data_paths(sub, ("%s.%s" % (prefix, key)) if prefix else key)
    elif isinstance(value, list):
        for sub in value:
            out |= _data_paths(sub, prefix + "[]")
    return out


def _starter_paths():
    """The fields `templates/audit-plan.starter.json` - the plan an author starts
    from - carries, sorted."""
    with open(os.path.join(M.plugin_root(), "templates", "audit-plan.starter.json"),
              encoding="utf-8") as fh:
        return sorted(_data_paths(json.load(fh)))


def _written_problems(root=None):
    """Every way the `readOnly` marks in the shipped schemas disagree with who
    writes the field, as sentences; [] when they agree. An author's field is
    one the evidence says an author writes or reads: any config key, a panel
    lever, a field that opens a concept page, a field the starter plan carries.
    A machine record is one the merge replaces by the newer of two branches'
    copies (`_manifest_merge`'s `newest` rows), which only a recorder stamps."""
    cfg_doc = M.load_schema("config", root)
    man_doc = M.load_schema("manifest", root)
    cfg_auth, man_auth = _authored(cfg_doc), _authored(man_doc)
    if cfg_auth is None or man_auth is None:
        return ["this build's walk has no authored reading, so no mark is honoured"]
    cfg_full, man_full = L.fields(cfg_doc), L.fields(man_doc)
    out = ["config: %s is marked as the plugin's own, but every config key is "
           "the author's" % p for p in sorted(set(cfg_full) - set(cfg_auth))]
    out += ["manifest: %s is a panel lever (%s) and is marked as the plugin's own"
            % (p, k) for k, p in sorted(M.COMPOSITION_PATHS.items())
            if p in man_full and p not in man_auth]
    out += ["manifest: %s opens a concept page and is marked as the plugin's own"
            % p for p in sorted(man_full)
            if M.topic_of(p) and p not in man_auth]
    out += ["manifest: %s is a field the starter plan hands an author and is "
            "marked as the plugin's own" % p for p in _starter_paths()
            if p in man_full and p not in man_auth]
    out += ["manifest: %s marks a mount - mark the shape it names, so every "
            "mount of it agrees" % w for w in _mount_marks(man_doc)]
    for kind, keys, verdict, _why in _merge.MERGE_UNITS:
        if verdict != "newest":
            continue
        base = _kind_path(kind)
        for key in keys:
            path = None if base is None else ".".join(p for p in (base, key) if p)
            if path is None or path not in man_full:
                out.append("manifest: the newest record %s.%s names no schema "
                           "path the walk reaches" % (kind, key))
            elif path in man_auth:
                out.append("manifest: %s is replaced by the newest of two "
                           "branches' records, which only the plugin stamps, "
                           "and is not marked readOnly" % path)
    return out


def _marked_root(change_cfg=None, change_man=None):
    """A plugin root holding copies of the shipped schemas and agents, each
    schema passed through its `change` callable (which edits it in place)."""
    import shutil
    root = _harness.fixture_root("help-written-")
    src = M.plugin_root()
    for sub in ("schema", "agents"):
        shutil.copytree(os.path.join(src, sub), os.path.join(root, sub))
    for which, change in (("config", change_cfg), ("manifest", change_man)):
        if change is None:
            continue
        path = os.path.join(root, M.SCHEMAS[which])
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        change(doc)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
    return root


def _budget_assigners():
    """`[(file, name)]` for every module-level assignment of the help payload's
    cap or headroom in a `.py` under `tests/` or `tools/`."""
    import ast
    names = ("PAYLOAD_CAP", "PAYLOAD_HEADROOM")
    out = []
    for top in (_output.TESTS_DIR, os.path.join(_output.REPO_ROOT, "tools")):
        for dirpath, _dirs, files in os.walk(top):
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
                rel = os.path.relpath(path, _output.REPO_ROOT).replace(os.sep, "/")
                out += [(rel, t.id) for node in tree.body
                        if isinstance(node, ast.Assign) for t in node.targets
                        if isinstance(t, ast.Name) and t.id in names]
    return sorted(out)

# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- extraction ---------------------------------------------------------------
    cfg = L.config_fields()
    man = L.manifest_fields()
    check("s1 the config schema yields dotted paths with their own words",
          cfg["usage.pricingAsOf"]["description"].startswith("Date the pricing")
          or "pricing" in cfg["usage.pricingAsOf"]["description"],
          repr(cfg.get("usage.pricingAsOf")))

    # --- the manifest vocabulary against the schema -------------------------------
    # `_manifest_vocab`'s KNOWN_* sets restate vocabulary this schema owns, and the
    # comparison lives here because the walk does: the vocabulary is at layer 1 and
    # `fields()` is at layer 2, so it could not reach up for it. The cases that
    # assert the SHIPPED sets agree are in `test__manifest_vocab.py`, beside the
    # thing a reader is editing; these prove the comparison itself can fail, which
    # a green-only lint never does.
    check("v1 an anchor yields the properties ONE level under it - `types` and "
          "not `types.bug`, which belongs to a different question",
          L._direct_children(man, "meta.ado") >= {"organization", "types",
                                                  "stateMap"}
          and "types.bug" not in L._direct_children(man, "meta.ado")
          and "bug" not in L._direct_children(man, "meta.ado"),
          repr(sorted(L._direct_children(man, "meta.ado"))))
    check("v2 ...the document root is the empty anchor, and `<name>` is a SHAPE "
          "rather than a key anybody writes, so it is dropped",
          L._direct_children(man, "") == {"$schema", "meta", "phases", "bugs",
                                          "decisions", "deferred", "fileIndex",
                                          "proposals"}
          and "<name>" not in L._direct_children(man, "fileIndex"),
          repr(sorted(L._direct_children(man, ""))))
    # Nine fixtures, one per thing the lint can say. Fixtures rather than the real
    # module: mutating the shipped vocabulary to prove a lint would leave the tree
    # one exception away from shipping the mutation.
    _anch = (("KNOWN_X", "meta"),)

    def _probe(levels, sets, off):
        """Just the problems, against one anchor — the set name is `KNOWN_X` in
        every fixture, so carrying it into each expected list is noise."""
        return [p for _, p in L.vocab_drift(levels, sets, _anch, off)]

    check("v3 a property the schema declares and the set does not is named, with "
          "its anchor - the failure that prompted this whole check",
          _probe({"KNOWN_X": {"a", "b"}}, {"KNOWN_X": {"a"}}, {}) ==
          ["meta.b is in the schema and not in the set - add it, or the "
           "typo-catcher warns about a real key"])
    check("v11 ...and an agreeing table says nothing at all - the case that fails "
          "if any of v3-v10 is firing on everything",
          L.vocab_drift({"KNOWN_X": {"a"}}, {"KNOWN_X": {"a"}}, _anch, {}) == [])
    check("v12 `vocab_sets()` reads the sets OFF the module rather than listing "
          "them, so v9 has something to catch",
          L.vocab_sets(_vocab) == dict((n, getattr(_vocab, n)) for n in
                                       ("KNOWN_ROOT", "KNOWN_META", "KNOWN_ADO",
                                        "KNOWN_BRANCH", "KNOWN_MERGE",
                                        "KNOWN_PHASE", "KNOWN_TASK", "KNOWN_BUG",
                                        "KNOWN_DECISION", "KNOWN_PROPOSAL")),
          repr(sorted(L.vocab_sets(_vocab))))
    guide = M.guide_card()
    check("g3 the guide is mechanically read-only - an answering agent with an "
          "edit tool would be a writer with no plan, no lock and no journal row",
          L.guide_is_read_only() and (guide or {}).get("readOnly") is True)

    # --- (ch) a documented flag's VALUES against the parser that takes them -----
    # `/audit:status --view pending` was advertised by the command doc and
    # refused by the parser, and the whole gate set was green: `command_flag_drift`
    # compares flag NAMES between two documents and asks no parser anything. These
    # cases are the instrument, and they are pure so the failure modes can be
    # driven without a repository.
    check("ch1 the hint is read for VALUE LISTS, not for flags: `--view a|b|c` "
          "yields its three, and a flag with a free-form metavar yields nothing "
          "because there is nothing to compare",
          L.advertised_choices(
              "'[--gate] [--phase <id>] [--view active|archived|all] "
              "[--color auto|always|never]'")
          == {"--view": ["active", "archived", "all"],
              "--color": ["auto", "always", "never"]})
    check("ch2 THE DEFECT THAT SHIPPED: a value the doc advertises and the "
          "parser refuses is a finding that names both sides",
          [p for _s, p in L.choice_drift(
              "status.md", {"--view": ["active", "pending", "archived", "all"]},
              {"--view": set(("active", "archived", "all"))}, {})]
          == ["--view: the doc advertises 'pending', which the parser refuses "
              "(it takes active, all, archived)"])
    check("ch3 ...and the SAME FAULT FACING THE OTHER WAY is reported too - a "
          "value the parser takes that the doc never mentions is a capability "
          "nobody can find, which is this repo's oldest defect",
          [p for _s, p in L.choice_drift(
              "status.md", {"--view": ["active", "all"]},
              {"--view": set(("active", "archived", "all"))}, {})]
          == ["--view: the parser accepts 'archived', which the doc never "
              "advertises"])
    check("ch4 agreement is silence - a rule that fired on a correct pair would "
          "be routed around by the first person who read it",
          L.choice_drift("status.md", {"--view": ["active", "archived", "all"]},
                         {"--view": set(("active", "archived", "all"))}, {}) == [])
    check("ch5 A FLAG NO PARSER OWNS IS A FINDING, NOT A SKIP: a doc could "
          "otherwise opt out of this check by advertising a flag nothing "
          "implements, and silence would read exactly like agreement",
          [p for _s, p in L.choice_drift(
              "status.md", {"--view": ["active"]}, {},
              {"audit-status.py": "exposes no build_parser()"})]
          == ["--view: no parser named by this command declares it "
              "(audit-status.py: exposes no build_parser())"])
    check("ch6 ...but an unreadable script is CONTEXT, not a finding of its own: "
          "with the flag matched, a doc that merely PRINTS another tool's command "
          "in its prose is silent. This was got wrong first and convicted "
          "`doctor.md` for showing a `run-test-gate.py` invocation - a guard that "
          "fires on a correct document is one somebody routes around",
          L.choice_drift("status.md", {"--view": ["active"]},
                         {"--view": set(("active",))},
                         {"helper.py": "exposes no build_parser()"}) == [])
    # THE LIVE ONE. Everything above is a fixture; this is the tree, and it is
    # what makes the rule shippable rather than an argument written on the day it
    # landed.
    _ch_live = L.command_choice_drift()
    check("ch7 ...and the real command surface agrees with its own parsers "
          "right now, in both directions: %r" % (_ch_live,),
          _ch_live == [])

    # --- the help payload's budget has one home ----------------------------------
    _pc = _budget_assigners()
    check("pc1 the payload cap and headroom are read from one place: each is "
          "assigned at module level once under tests/ and tools/, in the suite "
          "whose p5 holds the payload to them - never two copies that disagree",
          _pc == [("tests/test__help.py", "PAYLOAD_CAP"),
                  ("tests/test__help.py", "PAYLOAD_HEADROOM")],
          repr(_pc))

    # --- what the plugin writes for itself, against who writes it -------------------
    _pw_live = _written_problems()
    _man_doc = M.load_schema("manifest")
    _marked = sorted(set(L.fields(_man_doc)) - set(_authored(_man_doc) or {}))
    check("pw1 the shipped marks agree with who writes each field - no config "
          "key, panel lever or concept-page field is marked, every newest record "
          "is, and no mount is marked apart from its shape - and the marks leave "
          "something out (%d paths), so the agreement is not over an empty set: %r"
          % (len(_marked), _pw_live[:6]),
          _pw_live == [] and len(_marked) > 0)

    def _unmark(doc, name):
        doc["$defs"][name].pop("readOnly", None)

    def _mark_lever(doc):
        doc["$defs"]["meta"]["properties"]["branch"]["readOnly"] = True

    def _mark_mount(doc):
        doc["$defs"]["phase"]["properties"]["ci"]["readOnly"] = True

    def _mark_title(doc):
        doc["$defs"]["phase"]["properties"]["title"]["readOnly"] = True

    _pw2 = _written_problems(_marked_root(change_man=_mark_lever))
    check("pw2 a marked author field is refused: marking the branch-naming "
          "settings, which the panel's levers edit, names each lever under it",
          any("meta.branch.template is a panel lever" in p for p in _pw2)
          and any("meta.branch is a panel lever" in p for p in _pw2), repr(_pw2))
    _pw3 = _written_problems(_marked_root(change_cfg=lambda d: d["properties"][
        "trivialLineThreshold"].__setitem__("readOnly", True)))
    check("pw3 ...and so is a mark anywhere in the config schema, whose every "
          "key the author writes",
          _pw3 == ["config: trivialLineThreshold is marked as the plugin's own, "
                   "but every config key is the author's"], repr(_pw3))
    _pw4 = _written_problems(_marked_root(change_man=lambda d: (
        _unmark(d, "drive"), _unmark(d, "lastRun"))))
    check("pw4 an unmarked machine record is found: with the drive's shape and "
          "a run's record unmarked, the drive's stop and answer and the plan's "
          "newest full run are each named, and nothing else is",
          sorted(p.split(" ")[1] for p in _pw4) ==
          ["meta.lastFullRun", "phases[].drive.answer", "phases[].drive.stop"],
          repr(_pw4))
    _pw5 = _written_problems(_marked_root(change_man=_mark_mount))
    check("pw5 a mark on a $ref mount is refused - the shape is where a mark "
          "goes, so two mounts of one shape cannot disagree",
          _pw5 == ["manifest: #/$defs/phase/properties/ci marks a mount - "
                   "mark the shape it names, so every mount of it agrees"],
          repr(_pw5))
    _pw6 = _written_problems(_marked_root(change_man=_mark_title))
    _pw7 = _written_problems(_marked_root(change_man=lambda d: d["$defs"]["meta"][
        "properties"]["areas"].__setitem__("readOnly", True)))
    check("pw7 ...and a mark on a field that opens a concept page - the plan's "
          "areas - is refused, and only as that",
          "manifest: meta.areas opens a concept page and is marked as the "
          "plugin's own" in _pw7
          and all(" opens a concept page " in p for p in _pw7), repr(_pw7))
    check("pw6 ...and a mark on a field the starter plan hands an author - a "
          "phase's title - is refused, and is not mistaken for a mount",
          _pw6 == ["manifest: phases[].title is a field the starter plan hands "
                   "an author and is marked as the plugin's own"], repr(_pw6))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__help_lints.py --selftest\n")
    raise SystemExit(2)
