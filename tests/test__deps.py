#!/usr/bin/env python3
"""
The cases for `_deps.py`, moved out of it - the import-graph lint, scanning a
tree that now holds this file too.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

NOT ONE OF THE UNMOVABLE SHAPES IS PRESENT HERE, and that was measured rather than
hoped: an AST pass over the block before it moved found no `globals()`/`vars()`, no
`__file__`, no `sys.modules[__name__]`, no three-argument `getattr`, and no
`src.split(a)[1].split(b)[0]`. What it has instead is the hazard this batch is named
for - most of its cases are assertions about the REAL tree, and the real tree now
contains the suite making them. Three of those are worth knowing by name:

  * `tb7` / `tb8` - the `tests/` boundary. `tb7` requires that nothing under
    `scripts/` or `hooks/` reaches into `tests/`, and this file's arrival cannot
    change that: `tests_import_violations()` reads the PRODUCT and never the test
    tree. `tb8` intersects `LAYERS` with every `tests/**.py` BASENAME, so it now reads
    `test__deps` among them - and `test__deps` is not a layer name, which is exactly
    what it asserts.
  * `e1` and `n1` - `guide_enumeration()` and `navigability_violations()` are scoped
    to `scripts/` + `hooks/` and stay so. `tests/` owes the guide ONE section, not one
    per file, and a widened scope would demand forty-eight.

THE SUBJECT'S OWN ANCHORS RATHER THAN `_harness.SCRIPTS_DIR` AND ITS SIBLINGS. They
are the same three directories, and the choice is not cosmetic: these cases ask what
the lint scans BY DEFAULT (`r5` reads the module list `layer_violations()` would read
with no argument; `f4` hands it the real `scripts/` while swapping the hooks half for a
fixture). Respelling them off the harness would quietly turn a claim about the subject's
own default into a claim about two paths that happen to agree today. They used to be
`_deps`' own `_HERE` / `_HOOKS_DIR` / `_TESTS_DIR`, three constants it derived from its
own `__file__`; the module now reads them off the single anchor in `_output`, and
reaching them THROUGH the subject keeps each case pointed at what the subject actually
resolves rather than at a second copy of the same walk.

ONE ODDITY IS PRESERVED RATHER THAN TIDIED. `m2` passes `hooks_dir=tmp`, and `tmp` at
that point names the fixtures directory the block above already removed in its
`finally`. It is harmless - a hooks directory that does not exist contributes no
violations, and `m2` asks only whether the upward edge is still caught - but it is not
what a reader would guess. The label and the behaviour are unchanged; the observation
is recorded here rather than fixed inside a migration.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (as _deps imports it)
import _output_lints  # noqa: E402  (the lint half, development code)
import _deps as M                                  # noqa: E402


# --- cases --------------------------------------------------------------------
def _ck_tree(files):
    """A `scripts/`-shaped fixture directory holding `(name, source)`."""
    root = tempfile.mkdtemp()
    for _name, _body in files:
        with open(os.path.join(root, _name), "w", encoding="utf-8") as _fh:
            _fh.write(_body)
    return root


def _layer_graph_cases(check):
    """The import graph: the real tree green, the render, one fixture per
    violation, the `_loader` call shapes, the guide's map and rules, and the
    mutation proof of the upward edge."""
    # ------------------------------------------------------------- real tree, green cases
    real_edges, real_broken = M.import_graph()
    real_violations = M.layer_violations()
    by_what = lambda needle: [v for v in real_violations if needle in v[1]]  # noqa: E731

    check("r1 the real scripts/ tree is acyclic: %r" % (real_violations,),
          not by_what("import cycle"))
    _downward = tuple(sorted(by_what("not strictly downward")))
    _new = [v for v in _downward if v not in M.KNOWN_LAYER_DEBT]
    _gone = [v for v in M.KNOWN_LAYER_DEBT if v not in _downward]
    check("r2 the not-strictly-downward edges are EXACTLY the %d recorded in "
          "KNOWN_LAYER_DEBT. A new one fails here; RETIRING one fails here too, "
          "until its entry is deleted on purpose - the list may only shrink, and "
          "only deliberately. new=%r retired=%r"
          % (len(M.KNOWN_LAYER_DEBT), _new, _gone),
          not _new and not _gone)
    check("r3 every real scripts/*.py file is assigned a layer, and LAYERS carries no "
          "stale entry: %r" % (real_violations,),
          not by_what("not assigned a layer") and not by_what("stale table entry"))
    check("r4 every real scripts/*.py file parses: %r" % (real_broken,), not real_broken)
    # r3 reads the table through `layer_violations()`. This reads it off the disk
    # directly, so a row for a deleted module is caught even if that function's own
    # staleness arm were ever weakened; the second leg is the red side, one row for a
    # module that is not there.
    def _rows_without_a_file(layers):
        on_disk = set(os.path.splitext(_f)[0]
                      for _r, _d, _fs in os.walk(M._output.SCRIPTS_DIR)
                      for _f in _fs if _f.endswith(".py"))
        return sorted(_n for _layer in layers for _n in _layer if _n not in on_disk)

    check("r3b no LAYERS row names a module missing from scripts/: %r"
          % (_rows_without_a_file(M.LAYERS),),
          _rows_without_a_file(M.LAYERS) == [])
    check("r3c the same read goes red for a row naming a module that does not exist: %r"
          % (_rows_without_a_file(M.LAYERS + (("_no_such_module_here",),)),),
          "_no_such_module_here"
          in _rows_without_a_file(M.LAYERS + (("_no_such_module_here",),)))

    # Read the RAW hooks scan directly as well as through layer_violations(). The raw list
    # is what NAMES an offender; the filtered one is what a build reads. They were two
    # different facts while an allow-list sat between them, and the point of removing it is
    # that they are now one - so both are asserted, and a suppression reintroduced anywhere
    # in between makes exactly one of them fail.
    real_modules, real_collisions = M._module_files(M._output.SCRIPTS_DIR)
    real_on_disk = set(real_modules)
    real_hooks_raw = [(f, m) for f, m in M._hooks_scripts_imports(M._output.HOOKS_DIR,
                                                                 real_on_disk)
                      if m is not None]
    check("r5 hooks/ statically imports nothing from scripts/ AT ALL - no allow-list, no "
          "documented exception, because the one there was is fixed: a hook runs on "
          "every tool call from a process that may not have scripts/ on its path, so every "
          "scripts/-owned feature is loaded by path and treated as optional: %r"
          % (real_hooks_raw,),
          real_hooks_raw == [])
    check("r5b ...and layer_violations() says the same thing rather than filtering it - the "
          "raw scan and the reported one are one fact now, not two",
          not by_what("imports scripts module"))

    check("r6 real edge count is positive - a checker that finds zero edges on a tree "
          "this size is reading the wrong directory, not a clean graph: %d"
          % len(real_edges), len(real_edges) > 0)

    real_static, real_runtime, _rb = M._scan_edges()
    check("r7 the `_loader` runtime edges are actually being READ, and they are edges "
          "the import walk does not already have (%d runtime, %d static, %d runtime-only): "
          "every entry point in this tree is hyphenated and therefore cannot be reached "
          "by an `import` statement at all, so a scan that finds none of them here is "
          "reading static imports only - the state in which r2 certified this tree while "
          "seeing a fraction of it"
          % (len(real_runtime), len(real_static), len(real_runtime - real_static)),
          real_runtime and (real_runtime - real_static))

    real_hook_modules = {}
    real_hook_collisions = []
    if os.path.isdir(M._output.HOOKS_DIR):
        real_hook_modules, real_hook_collisions = M._module_files(M._output.HOOKS_DIR)
    real_hook_names = set(real_hook_modules)
    check("r8 no hooks/**.py basename collides with a scripts/**.py one. The runtime-load "
          "rule reads a literal's BASENAME and ignores its directory (audit-doctor loads "
          "`../hooks/_config.py` and `../hooks/guard-capabilities.py` by path), so the "
          "day both directories carry the same filename a hooks load would be recorded "
          "as a scripts edge. That precondition is asserted here rather than assumed in "
          "a comment: %r" % (sorted(real_hook_names & real_on_disk),),
          not (real_hook_names & real_on_disk))
    check("r8b ...and no basename collides WITHIN either directory either. Both scans "
          "are recursive now, so `usage/core.py` beside `panel/core.py` is a shape the "
          "tree can take - and it would be one node in the graph wearing two files' "
          "edges, and one ambiguous name for `guide_enumeration` to match on. scripts=%r "
          "hooks=%r" % (real_collisions, real_hook_collisions),
          not real_collisions and not real_hook_collisions)

    # -------------------------------------------------------- render: format + determinism
    render_a = M.render()
    render_b = M.render()
    check("d1 --render is deterministic: two calls on the same tree are byte-identical",
          render_a == render_b)
    check("d2 the rendered map names every layer this module defines",
          all(("L%d:" % i) in render_a for i in range(len(M.LAYERS))))
    check("d3 the rendered map ends with a trailing newline (clean CLI output)",
          render_a.endswith("\n") and not render_a.endswith("\n\n"))
    # COMPLETENESS, counted. The guide holds no copy of this text any more, so the
    # printed map is the only statement of the graph: a module `LAYERS` places that
    # the render left out would be missing from the one place that shows it. Each
    # module is looked for as a whole member line (name, then end of line or the
    # edge arrow) so a name that is a prefix of another cannot pass for it.
    _rendered_members = [ln.strip().split(" ")[0] for ln in render_a.splitlines()
                         if ln.startswith("  ")]
    _placed = [name for layer in M.LAYERS for name in layer]
    check("d4 --render names every module LAYERS places exactly once, in no more "
          "and no fewer lines: missing %r, repeated %r, unplaced %r"
          % (sorted(set(_placed) - set(_rendered_members)),
             sorted(n for n in set(_rendered_members) if _rendered_members.count(n) > 1),
             sorted(set(_rendered_members) - set(_placed))),
          sorted(_rendered_members) == sorted(_placed))
    _printed_map = subprocess.run(
        [sys.executable, os.path.join(_output.LINTS_DIR, "_deps.py"), "--render"],
        capture_output=True, text=True, timeout=120)
    check("d5 `_deps.py --render` as a command exits 0 and prints exactly what "
          "`render()` returns, so the guide's pointer names something that answers: "
          "exit %r" % (_printed_map.returncode,),
          _printed_map.returncode == 0 and _printed_map.stdout == render_a)

    # ----------------------------------------------------- fixtures: each violation named
    tmp = tempfile.mkdtemp(prefix="audit-deps-")
    try:
        # a cycle: two files that import each other.
        cyc = os.path.join(tmp, "cycle")
        os.makedirs(cyc)
        with open(os.path.join(cyc, "a.py"), "w", encoding="utf-8") as fh:
            fh.write("import b\n")
        with open(os.path.join(cyc, "b.py"), "w", encoding="utf-8") as fh:
            fh.write("import a\n")
        cyc_layers = (("a",), ("b",))  # a table that would (wrongly) call this acyclic
        hits = M.layer_violations(cyc, hooks_dir=tmp, layers=cyc_layers)
        cyc_hits = [v for v in hits if v[1].startswith("import cycle")]
        check("f1 a real import cycle is named as a cycle, with the path in the message",
              len(cyc_hits) == 1 and "a" in cyc_hits[0][1] and "b" in cyc_hits[0][1])

        # an upward import: the lower layer imports the higher one.
        up = os.path.join(tmp, "upward")
        os.makedirs(up)
        with open(os.path.join(up, "low.py"), "w", encoding="utf-8") as fh:
            fh.write("import high\n")
        with open(os.path.join(up, "high.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        up_layers = (("low",), ("high",))  # low is BELOW high; low importing high is up
        up_hits = M.layer_violations(up, hooks_dir=tmp, layers=up_layers)
        up_named = [v for v in up_hits if v[0] == "low.py"
                    and "not strictly downward" in v[1]]
        check("f2 an upward import (a lower layer importing a higher one) is named, "
              "with both layer numbers in the message: %r" % (up_hits,),
              len(up_named) == 1 and "layer 0" in up_named[0][1]
              and "layer 1" in up_named[0][1])

        # an unassigned file: on disk, absent from LAYERS.
        unassigned = os.path.join(tmp, "unassigned")
        os.makedirs(unassigned)
        with open(os.path.join(unassigned, "known.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        with open(os.path.join(unassigned, "orphan.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        orphan_layers = (("known",),)
        orphan_hits = M.layer_violations(unassigned, hooks_dir=tmp, layers=orphan_layers)
        check("f3 a file on disk with no LAYERS entry is named as unassigned: %r"
              % (orphan_hits,),
              any(v == ("orphan.py", "on disk but not assigned a layer in LAYERS")
                  for v in orphan_hits))
        stale_layers = (("known",), ("ghost",))
        stale_hits = M.layer_violations(unassigned, hooks_dir=tmp, layers=stale_layers)
        check("f3b a LAYERS entry with no file on disk is named as stale, the other "
              "direction of the same drift: %r" % (stale_hits,),
              any(v[0] == "ghost.py" and "stale table entry" in v[1]
                  for v in stale_hits))

        # hooks importing a scripts module: the banned direction.
        hooksfix = os.path.join(tmp, "hooksfix")
        os.makedirs(hooksfix)
        with open(os.path.join(hooksfix, "sneaky.py"), "w", encoding="utf-8") as fh:
            fh.write("import _fmt\n")  # _fmt is a real scripts/ module name
        with open(os.path.join(hooksfix, "_config.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")  # a hook's own sibling, never flagged
        hook_hits = M.layer_violations(script_dir=M._output.SCRIPTS_DIR, hooks_dir=hooksfix)
        check("f4 hooks/*.py importing a real scripts/ module name is named, with the "
              "hook file and the module both in the message: %r" % (hook_hits,),
              any(v == ("sneaky.py", "imports scripts module _fmt - hooks must not "
                        "depend on scripts") for v in hook_hits))
        check("f5 a hook importing its OWN sibling (_config) is not flagged - only a "
              "real scripts/ module name is banned",
              not any(v[0] == "_config.py" and "imports scripts module" in v[1]
                      for v in hook_hits))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------- runtime loads: the `_loader` call shapes
    # The edges the graph could not see AT ALL until now. Every shape below was read off
    # the real tree first (`_loader.load_script("x.py")`, the `_ldr` alias in
    # validate-config.py's selftest, the three `_load(...)` wrappers, and the one call
    # whose target is bound to a name before the call) - a fixture invented from the same
    # head that wrote the parser proves only that the head is self-consistent.
    rt = tempfile.mkdtemp(prefix="audit-deps-runtime-")
    try:
        rt_hooks = os.path.join(rt, "hooks")  # empty; the hooks pass is not under test
        os.makedirs(rt_hooks)
        rt_src = os.path.join(rt, "scripts")
        os.makedirs(rt_src)

        def _rt_write(name, body):
            with open(os.path.join(rt_src, name), "w", encoding="utf-8") as fh:
                fh.write(body)

        # No _loader.py in the fixture, on purpose: if `_loader` were a sibling here,
        # `import _loader` would ALSO be a static edge and these cases could pass on the
        # import walk alone, proving nothing about the call walk.
        _rt_write("high.py", "pass\n")
        _rt_write("bottom.py", "pass\n")
        _rt_write("low.py",
                  "import _loader\n"
                  "def go():\n"
                  "    return _loader.load_script('high.py', modname='high')\n")
        _rt_write("aliased.py",
                  "import _loader as _ldr\n"
                  "def go():\n"
                  "    return _ldr.load(os.path.join(_HERE, 'high.py'), modname='high')\n")
        _rt_write("wrapped.py",
                  "import _loader\n"
                  "def _load(name, filename):\n"
                  "    return _loader.load_script(filename, modname=name)\n"
                  "def go():\n"
                  "    return _load('high', 'high.py')\n")
        _rt_write("computed.py",
                  "import _loader\n"
                  "TARGET = 'high.py'\n"
                  "def go():\n"
                  "    return _loader.load_script(TARGET)\n")
        _rt_write("top.py",
                  "import _loader\n"
                  "def go():\n"
                  "    return _loader.load_script('bottom.py', modname='bottom')\n")
        # low/aliased/wrapped/computed sit BELOW high; top sits ABOVE bottom. One table
        # carries both directions so a single call has to get both of them right.
        rt_layers = (("aliased", "bottom", "computed", "low", "wrapped"),
                     ("high", "top"))
        rt_hits = M.layer_violations(rt_src, hooks_dir=rt_hooks, layers=rt_layers)
        rt_by_file = lambda name: [v for v in rt_hits if v[0] == name]  # noqa: E731

        check("rt1 a runtime `_loader.load_script('high.py')` from a LOWER layer is named "
              "as an upward edge - the whole class of edge the import-only walk could not "
              "see - and the message says runtime-loads, not imports, because there is no "
              "import line for the reader to go and find: %r" % (rt_hits,),
              len([v for v in rt_by_file("low.py")
                   if "runtime-loads high (layer 1) from layer 0" in v[1]]) == 1)

        check("rt2 the alias form (`import _loader as _ldr`, which validate-config.py's "
              "selftest really uses) is seen, and so is a literal nested inside an "
              "`os.path.join(...)` argument - the shape `_panel_state` and `audit-doctor` "
              "spell most of their loads with: %r" % (rt_hits,),
              len([v for v in rt_by_file("aliased.py")
                   if "runtime-loads high" in v[1]]) == 1)

        check("rt3 a local wrapper that forwards a caller-chosen filename is followed to "
              "its CALL SITE, where the filename is actually spelled - without this the "
              "~12 `_load(...)` sites across the doctor's six check modules are "
              "invisible: %r" % (rt_hits,),
              len([v for v in rt_by_file("wrapped.py")
                   if "runtime-loads high" in v[1]]) == 1)

        check("rt4 a target that is not a literal IN the call (bound to a name first) is "
              "NOT guessed at. The documented limitation, asserted so it stays a decision "
              "on record; it is also the OTHER-direction case, going red the day detection "
              "is widened to 'any .py literal anywhere in the file', which would invent "
              "edges out of error messages and docstrings: %r" % (rt_hits,),
              rt_by_file("computed.py") == [])

        check("rt5 control: a LEGAL downward runtime load (top -> bottom) is left alone. "
              "The rule fires on DIRECTION, not on the presence of a load, and this is "
              "the only case that goes red if it ever becomes unconditional - which would "
              "flag every one of the ~13 correct downward loads in the real tree: %r"
              % (rt_hits,), rt_by_file("top.py") == [])

        # ---- mutation proof: the pre-change graph must MISS these same fixtures ----
        # The graph as it stood before the runtime pass existed: edges from `ast.Import` /
        # `ast.ImportFrom` only. Everything else is today's code - including the recursive
        # `_module_files` walk - so exactly ONE variable is removed and a red rt6 can only
        # be about that one. It reports nothing at all here, which is precisely how it
        # reported nothing on a real tree carrying twenty-one bad edges.
        def _static_only_layer_violations(script_dir, layers):
            names, _dupes = M._module_files(script_dir)
            found = []
            for mod in sorted(names):
                rel, path = names[mod][0]
                with open(path, "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=rel)
                for imported in M._imported_sibling_names(tree, set(names), mod):
                    li = M._layer_of(mod, layers)
                    lj = M._layer_of(imported, layers)
                    if li is not None and lj is not None and not (li > lj):
                        found.append((mod + ".py", "imports %s - not strictly downward"
                                      % imported))
            return found

        weak_rt_hits = _static_only_layer_violations(rt_src, rt_layers)
        check("rt6 mutation proof: with the runtime pass removed (the static-import walk "
              "this change replaced, and nothing else changed with it), the SAME three "
              "fixtures rt1-rt3 catch are "
              "missed ENTIRELY - red here proves those three cases test something real "
              "rather than passing however the check were written: %r" % (weak_rt_hits,),
              weak_rt_hits == [])

        rt_again = M.layer_violations(rt_src, hooks_dir=rt_hooks, layers=rt_layers)
        check("rt7 mutation proof: the real, unweakened check still catches all THREE - "
              "counted, not merely found, so a version that spots one upward load and "
              "drops the other two cannot pass this; nothing was left mutated behind: %r"
              % (rt_again,),
              len([v for v in rt_again if "runtime-loads" in v[1]]) == 3)
    finally:
        shutil.rmtree(rt, ignore_errors=True)

    # ---------------------------------------------- a wrapper shared across files
    # `_doctor_report._load` is defined in one module and CALLED from six, so the
    # `_loader` import and the `.py` literal live in different files. Reading one
    # tree at a time sees neither half as an edge, which is the shape a lint can be
    # "configured, green and structurally blind" in.
    bw = tempfile.mkdtemp(prefix="deps-borrow-")
    try:
        bw_src = os.path.join(bw, "scripts")
        bw_hooks = os.path.join(bw, "hooks")
        os.makedirs(bw_src)
        os.makedirs(bw_hooks)

        def _bw_write(name, body):
            with open(os.path.join(bw_src, name), "w", encoding="utf-8") as fh:
                fh.write(body)

        _bw_write("high.py", "pass\n")
        _bw_write("bottom.py", "pass\n")
        # The wrapper's own file names nothing: it has the `_loader` import and no
        # `.py` literal at all, so it must contribute NO edge of its own.
        _bw_write("basemod.py",
                  "import _loader\n"
                  "def _load(name, filename):\n"
                  "    return _loader.load_script(filename, modname=name)\n")
        # ...and three ways to reach it, all of which the real tree spells.
        _bw_write("aliaser.py",
                  "import basemod\n"
                  "_load = basemod._load\n"
                  "def go():\n"
                  "    return _load('high', 'high.py')\n")
        _bw_write("fromer.py",
                  "from basemod import _load\n"
                  "def go():\n"
                  "    return _load('high', 'high.py')\n")
        _bw_write("attrer.py",
                  "import basemod as _b\n"
                  "def go():\n"
                  "    return _b._load('high', 'high.py')\n")
        # The control: the same alias, calling it with a literal that names NO
        # sibling. A rule that fired on the wrapper rather than on its argument
        # would invent an edge here.
        _bw_write("innocent.py",
                  "import basemod\n"
                  "_load = basemod._load\n"
                  "def go():\n"
                  "    return _load('cfg', '../hooks/_config.py')\n")
        # THREE layers, not two: the wrapper's home has to sit BELOW its
        # borrowers or the plain `import basemod` is itself a same-layer
        # violation and the fixture reports noise beside the edge it is about.
        bw_layers = (("basemod", "bottom"),
                     ("aliaser", "attrer", "fromer", "innocent"), ("high",))
        bw_hits = M.layer_violations(bw_src, hooks_dir=bw_hooks,
                                     layers=bw_layers)
        bw_by = lambda name: [v for v in bw_hits if v[0] == name]  # noqa: E731

        # THE TAG IS THE WHOLE FIXTURE STEM, NOT ITS FIRST LETTER. `aliaser`
        # and `attrer` share one, so two of these three cases printed `bw1-a` and a
        # `prove-gates.py` row naming it could credit either - which is the verdict
        # that table exists to make impossible.
        for spelling, name in (("`_load = basemod._load`", "aliaser.py"),
                               ("`from basemod import _load`", "fromer.py"),
                               ("`basemod._load(...)`", "attrer.py")):
            check("bw1-%s a wrapper borrowed as %s is followed to the call site in "
                  "the BORROWING file, where the `.py` literal is: %r"
                  % (os.path.splitext(name)[0], spelling, bw_hits),
                  len([v for v in bw_by(name)
                       if "runtime-loads high (layer 2) from layer 1" in v[1]]) == 1)

        check("bw2 the file that DEFINES the wrapper contributes no edge - it "
              "names no target, and attributing its callers' loads to it would "
              "put every one of them on the wrong module: %r" % (bw_hits,),
              bw_by("basemod.py") == [])

        check("bw3 a borrowed wrapper handed a hooks/ filename is NOT an edge. "
              "The rule fires on what the literal NAMES, not on the wrapper: the "
              "doctor really does load `../hooks/_config.py` through this "
              "wrapper, and reading that as a scripts/ sibling would invent an "
              "edge: %r" % (bw_hits,), bw_by("innocent.py") == [])

        # ---- mutation proof: the pre-change scan must MISS all three ----
        bw_modules, _bw_dupes = M._module_files(bw_src)
        bw_names = set(bw_modules)
        blind = []
        for mod in sorted(bw_modules):
            rel, path = bw_modules[mod][0]
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
            # `wrapper_map` omitted: exactly the call the scan made before this
            # change, and nothing else varied.
            blind.extend((mod, t) for t in
                         M._runtime_loaded_sibling_names(tree, bw_names, mod))
        check("bw4 mutation proof: with the wrapper map withheld - the scan as it "
              "stood, one tree at a time - the same three fixtures are missed "
              "ENTIRELY. Red here is what proves bw1 tests something real: %r"
              % (blind,), blind == [])

        seeing = []
        bw_trees = {}
        for mod in sorted(bw_modules):
            rel, path = bw_modules[mod][0]
            with open(path, "r", encoding="utf-8") as fh:
                bw_trees[mod] = ast.parse(fh.read(), filename=rel)
        bw_map = M._wrapper_map(bw_trees)
        for mod in sorted(bw_trees):
            seeing.extend((mod, t) for t in M._runtime_loaded_sibling_names(
                bw_trees[mod], bw_names, mod, bw_map))
        check("bw5 ...and the real, unweakened scan catches all THREE - counted, "
              "so a version that follows one spelling and drops the other two "
              "cannot pass; nothing was left mutated behind: %r" % (seeing,),
              sorted(seeing) == [("aliaser", "high"), ("attrer", "high"),
                                 ("fromer", "high")])

        check("bw6 the map itself says which names each module can be called "
              "through, and it grows to a FIXPOINT: `aliaser` borrowed `_load` "
              "and therefore IS a place a fourth module could borrow it from, "
              "which a two-pass version would not record: %r" % (bw_map,),
              bw_map["basemod"] == set(["_load"])
              and bw_map["aliaser"] == set(["_load"])
              and bw_map["high"] == set())
    finally:
        shutil.rmtree(bw, ignore_errors=True)

    # ------------------------------------------------------- the guide's location
    # `_guide_path()` counted three `..` segments off this module's own directory,
    # which was `_deps.py`'s depth written into a constant. It reads
    # `_output.REPO_ROOT` now, and on a flat tree the two must name the same file:
    # compared by normpath, because the old spelling carried its `..` segments
    # right through into the string.
    _old_guide = os.path.join(M._output.SCRIPTS_DIR, "..", "..", "..",
                              "PLUGIN-BUILD-GUIDE.md")
    check("gp1 _guide_path() resolves to the file the old three-deep `..` walk "
          "resolved to, and it is really there: %r" % (M._guide_path(),),
          M._guide_path() == os.path.normpath(_old_guide)
          and os.path.isfile(M._guide_path()))
    check("gp2 ...and an explicit argument still wins, so every guide-reading case "
          "below can point the lint at a fixture",
          M._guide_path("/nowhere/x.md") == "/nowhere/x.md")

    # ------------------------------ the module map is printed, and the guide holds none
    # The guide used to carry the `--render` text in a fence of its own, which went
    # stale on every import change and so made the guide a file every such task had
    # to edit. Section 1a is a pointer now. This case fails if a generated map is
    # committed back into it (a fenced block under the heading), or if the pointer
    # stops naming the command that prints it.
    _guide_text = open(M._guide_path(), encoding="utf-8").read()
    _head = "## 1a. Module map (printed, not committed)"
    _after = _guide_text.split(_head, 1)[1] if _head in _guide_text else ""
    _section = _after.split("\n## ", 1)[0]
    check("g1 the shipped guide's section 1a names `_deps.py --render` and holds no "
          "fenced block of its own - a map committed there would be stale after "
          "the next import change and oblige every such task to edit the guide: "
          "heading present %r, command named %r, fences %d"
          % (_head in _guide_text, "tools/lints/_deps.py --render" in _section,
             _section.count("```")),
          _head in _guide_text and "tools/lints/_deps.py --render" in _section
          and "```" not in _section)

    # ---------------------------------------------- hooks_rule_drift: guide vs the rule
    # The generated map has a byte lint; the SENTENCE beside it had nothing, and that is
    # how the guide went on naming an exception (`hooks/_config.py`'s guarded
    # `import _manifest_io`) that no longer exists. Both halves are asserted against
    # fixtures below, because a lint that only requires the sentence is green for a
    # document that states the rule and then takes it back in the next clause.
    check("g0 the shipped guide states the hooks rule and claims no exception to it: %r"
          % (M.hooks_rule_drift(),), not M.hooks_rule_drift())

    rule_tmp = tempfile.mkdtemp(prefix="audit-deps-rule-")
    try:
        silent_path = os.path.join(rule_tmp, "no-rule.md")
        with open(silent_path, "w", encoding="utf-8") as fh:
            fh.write("# guide\n\nhooks are lovely and nothing is said about imports.\n")
        silent_hits = M.hooks_rule_drift(silent_path)
        check("g0a a guide that never states the rule is drift: %r" % (silent_hits,),
              len(silent_hits) == 1 and "does not state" in silent_hits[0][1])

        excuse_path = os.path.join(rule_tmp, "excused.md")
        with open(excuse_path, "w", encoding="utf-8") as fh:
            fh.write("# guide\n\n...and " + M._GUIDE_HOOKS_RULE + ". One known "
                     "pre-existing exception (`hooks/_config.py`'s guarded "
                     "`import _manifest_io`) is named rather than papered over.\n")
        excuse_hits = M.hooks_rule_drift(excuse_path)
        check("g0b ...and so is a guide that states it and then carves an allowance out "
              "of it - which is exactly what this guide's own rule shipped as for a "
              "long time, with the sentence above it correct the whole time: %r"
              % (excuse_hits,),
              len(excuse_hits) == 1 and "still describes an exception" in excuse_hits[0][1])

        missing_rule_path = os.path.join(rule_tmp, "gone.md")
        check("g0c an unreadable guide is reported, not treated as a clean one",
              [p for _, p in M.hooks_rule_drift(missing_rule_path) if "unreadable" in p])
    finally:
        shutil.rmtree(rule_tmp, ignore_errors=True)

    # ------------------------------------------ explorer_contract_drift
    # `/audit:init` spawns the explorer agent and parses a JSON array back; the
    # SHAPE of one element is hand-restated in `commands/init.md` for the
    # fallback path. Nothing in the tree reads either copy, so the two real
    # files agreeing today is not evidence the lint works - the fixtures below
    # drive the comparison directly.
    check("ec1 the shipped agent contract and its command-fallback restatement "
          "name the same explorer return-contract fields today: %r"
          % (M.explorer_contract_drift(),), M.explorer_contract_drift() == [])

    agent_real = os.path.join(M._output.PLUGIN_ROOT, "agents",
                              "audit-explorer.md")
    init_real = os.path.join(M._output.PLUGIN_ROOT, "commands", "init.md")

    ec_tmp = tempfile.mkdtemp(prefix="audit-deps-explorer-")
    try:
        def _explorer_doc(text):
            path = os.path.join(ec_tmp, "doc-%d.md" % (len(os.listdir(ec_tmp)),))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return path

        a_extra = _explorer_doc(
            "intro\n\nReturn format, each element:\n\n"
            '{"title": "...", "coupledPaths": [{"path": "...", "shared": "..."}],'
            ' "confidence": "0-1"}\n')
        b_plain = _explorer_doc(
            "intro\n\nReturn format:\n\n"
            '`{"title", "coupledPaths": [{"path", "shared"}]}`\n')
        ec2_hits = M.explorer_contract_drift(agent_path=a_extra, init_path=b_plain)
        check("ec2 a field present in one contract and absent from the other is "
              "named on the SIDE MISSING it, not the side carrying it: %r"
              % (ec2_hits,),
              len(ec2_hits) == 1 and ec2_hits[0][0] == b_plain
              and "confidence" in ec2_hits[0][1] and a_extra in ec2_hits[0][1])

        a_shared = _explorer_doc(
            "intro\n\nReturn format:\n\n"
            '{"title": "...", "coupledPaths": [{"path": "...", "shared": "..."}]}\n')
        b_context = _explorer_doc(
            "intro\n\nReturn format:\n\n"
            '`{"title", "coupledPaths": [{"path", "context"}]}`\n')
        ec3_hits = M.explorer_contract_drift(agent_path=a_shared,
                                             init_path=b_context)
        check("ec3 a field NESTED inside coupledPaths is part of the flat "
              "comparison too, and BOTH directions are reported (each side is "
              "missing the other's nested field): %r" % (ec3_hits,),
              len(ec3_hits) == 2
              and any("shared" in p and c == b_context
                      for c, p in ec3_hits)
              and any("context" in p and c == a_shared
                      for c, p in ec3_hits))

        missing_agent = os.path.join(ec_tmp, "does-not-exist.md")
        ec4_hits = M.explorer_contract_drift(agent_path=missing_agent,
                                             init_path=b_plain)
        check("ec4 an unreadable contract file is named as unreadable, not "
              "read as an empty (and therefore agreeing) one: %r" % (ec4_hits,),
              len(ec4_hits) == 1 and ec4_hits[0][0] == missing_agent
              and "unreadable" in ec4_hits[0][1])

        no_anchor = _explorer_doc("intro\n\nnothing here says what comes back.\n")
        ec5_hits = M.explorer_contract_drift(agent_path=no_anchor,
                                             init_path=b_plain)
        check("ec5 a file that never states 'Return format' is named rather "
              "than read as an empty contract: %r" % (ec5_hits,),
              len(ec5_hits) == 1 and ec5_hits[0][0] == no_anchor
              and "anchor phrase" in ec5_hits[0][1])

        no_brace = _explorer_doc("intro\n\nReturn format: prose only, no object "
                                 "follows this at all.\n")
        ec6_hits = M.explorer_contract_drift(agent_path=no_brace,
                                             init_path=b_plain)
        check("ec6 the anchor with no `{` after it is distinct from a missing "
              "anchor: %r" % (ec6_hits,),
              len(ec6_hits) == 1 and "no `{` follows" in ec6_hits[0][1])

        unbalanced = _explorer_doc(
            'intro\n\nReturn format:\n\n{"title": "...", "coupledPaths": '
            '[{"path": "..."\n')
        ec7_hits = M.explorer_contract_drift(agent_path=unbalanced,
                                             init_path=b_plain)
        check("ec7 a block that never closes is named rather than silently "
              "read up to end of file: %r" % (ec7_hits,),
              len(ec7_hits) == 1 and "never closes" in ec7_hits[0][1])

        empty_block = _explorer_doc("intro\n\nReturn format:\n\n{}\n")
        ec8_hits = M.explorer_contract_drift(agent_path=empty_block,
                                             init_path=b_plain)
        check("ec8 a block that parses to no field names at all is a finding, "
              "not two empty sets quietly agreeing: %r" % (ec8_hits,),
              len(ec8_hits) == 1 and empty_block in ec8_hits[0][0]
              and "no field names" in ec8_hits[0][1])

        value_guard = _explorer_doc(
            'intro\n\nReturn format:\n\n{"category": "security", "title": "..."}'
            "\n")
        ec9_block, ec9_problem = M._balanced_brace_block(
            open(value_guard, encoding="utf-8").read(),
            M._EXPLORER_CONTRACT_ANCHOR)
        ec9_fields = M._contract_field_names(ec9_block) if ec9_problem is None \
            else None
        check("ec9 a value that happens to be identifier-shaped (`\"security\"` "
              "after `\"category\":`) is not mistaken for a field name of its "
              "own: %r" % (ec9_fields,),
              ec9_fields == set(["category", "title"]))

        # ---- mutation proof: drop bare-field support and the REAL files disagree ----
        def _weakened_contract_fields(path):
            text = open(path, encoding="utf-8").read()
            block, problem = M._balanced_brace_block(
                text, M._EXPLORER_CONTRACT_ANCHOR)
            if problem is not None:
                return None
            weak_re = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"\s*:')
            return set(m.group(1) for m in weak_re.finditer(block))

        weak_agent = _weakened_contract_fields(agent_real)
        weak_init = _weakened_contract_fields(init_real)
        check("ec10 mutation proof: drop the bare-field alternative from the "
              "token regex (require every field to be followed by `:`) and "
              "the SAME two real, agreeing files disagree - init.md's compact "
              "shorthand (`\"title\", \"category\"`, no colon) stops being "
              "read at all (red proves ec1 is testing something real): "
              "%r != %r" % (sorted(weak_agent), sorted(weak_init)),
              weak_agent != weak_init)
        check("ec11 mutation proof: the real, unweakened "
              "explorer_contract_drift() still agrees over the identical real "
              "files - nothing was left mutated behind",
              M.explorer_contract_drift() == [])
    finally:
        shutil.rmtree(ec_tmp, ignore_errors=True)

    # -------------------------------------------- commit_spelling_drift
    # The state commit's fixed literal moved once, from the TYPE into the
    # SCOPE; the guide kept saying "the type is the fixed literal `audit-state`"
    # for as long as nothing compared the two. GENERALIZED OVER THE CLASS: the
    # writers are derived from the directory, so a writer added later is
    # checked without a row here. `cs1`/`cs1b` prove the current pairing over
    # the real writer (`commit-task-work.py`, whose state commit fixes the two
    # constants); the rest exercise the comparison directly against fixtures so
    # the proof does not rest on the real tree staying correct by luck.
    check("cs1 the shipped guide's paragraphs match COMMIT_TYPE/COMMIT_SCOPE "
          "for every governance writer today: %r" % (M.commit_spelling_drift(),),
          M.commit_spelling_drift() == [])

    real_writers, real_writer_findings = M._governance_commit_writers()
    check("cs1b the real tree derives EXACTLY the one known governance "
          "writer, by basename and by the constants it actually emits - a "
          "second writer, or a renamed one, would change this rather than "
          "hide behind cs1's already-passing verdict: %r / %r"
          % (real_writers, real_writer_findings),
          real_writers == [("commit-task-work.py", "chore", "audit-state")]
          and real_writer_findings == [])

    cs_tmp = tempfile.mkdtemp(prefix="audit-deps-commitspell-")
    try:
        def _cs_write(directory, name, text):
            path = os.path.join(directory, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return path

        heading_a = M._GOVERNANCE_HEADING_TMPL % ("writer-a.py",)
        heading_b = M._GOVERNANCE_HEADING_TMPL % ("writer-b.py",)

        def _two_writer_fixture(gov_dirname, guide_name, section_a, section_b,
                                type_a="chore", scope_a="scope-a",
                                type_b="chore", scope_b="scope-b"):
            """A governance dir with two correct writers and a guide whose two
            subsections are whatever `section_a`/`section_b` say - the shape
            every case below starts from, so each one changes exactly ONE
            thing relative to a fixture already known to agree."""
            gov_dir = os.path.join(cs_tmp, gov_dirname)
            os.mkdir(gov_dir)
            _cs_write(gov_dir, "writer-a.py",
                     'COMMIT_TYPE = "%s"\nCOMMIT_SCOPE = "%s"\n'
                     % (type_a, scope_a))
            _cs_write(gov_dir, "writer-b.py",
                     'COMMIT_TYPE = "%s"\nCOMMIT_SCOPE = "%s"\n'
                     % (type_b, scope_b))
            guide = _cs_write(
                cs_tmp, guide_name,
                "intro\n\n" + heading_a + "\n\n" + section_a + "\n\n"
                + heading_b + "\n\n" + section_b + "\n\n## next\n\nmore\n")
            return guide, gov_dir

        correct_guide, correct_gov = _two_writer_fixture(
            "gov-ok", "guide-ok.md",
            "The commit reads `chore(scope-a):`, fixed and uncollidable.",
            "The commit reads `chore(scope-b):`, fixed and uncollidable.")
        check("cs2setup a correct two-writer fixture (mirroring the real "
              "class) agrees, so every mismatch case below is known to "
              "differ from a passing baseline by exactly one thing",
              M.commit_spelling_drift(correct_guide, correct_gov) == [])

        wrong_a_guide, wrong_a_gov = _two_writer_fixture(
            "gov-wrong-a", "guide-wrong-a.md",
            "The type is the fixed literal `scope-a`, which a task commit "
            "cannot collide with.",
            "The commit reads `chore(scope-b):`, fixed and uncollidable.")
        cs2_hits = M.commit_spelling_drift(wrong_a_guide, wrong_a_gov)
        check("cs2 the FIRST writer's guide paragraph carrying no checkable "
              "`TYPE(SCOPE):` prefix is a named finding for writer-a.py alone "
              "- writer-b.py's correct paragraph draws nothing: %r"
              % (cs2_hits,),
              len(cs2_hits) == 1 and "writer-a.py" in cs2_hits[0][1]
              and "no backtick-quoted" in cs2_hits[0][1])

        wrong_b_guide, wrong_b_gov = _two_writer_fixture(
            "gov-wrong-b", "guide-wrong-b.md",
            "The commit reads `chore(scope-a):`, fixed and uncollidable.",
            "The commit reads `chore(WRONG-SCOPE):`, fixed and uncollidable.")
        cs2b_hits = M.commit_spelling_drift(wrong_b_guide, wrong_b_gov)
        check("cs2b ...and the SAME finding shape reaches the SECOND writer "
              "too - a guide claiming `chore(WRONG-SCOPE):` for writer-b.py "
              "while its own COMMIT_SCOPE says `scope-b` is named for "
              "writer-b.py, and writer-a.py's correct paragraph draws "
              "nothing: %r" % (cs2b_hits,),
              len(cs2b_hits) == 1 and "writer-b.py" in cs2b_hits[0][1]
              and "chore(WRONG-SCOPE)" in cs2b_hits[0][1]
              and "chore(scope-b)" in cs2b_hits[0][1])

        code_wrong_b_guide, code_wrong_b_gov = _two_writer_fixture(
            "gov-code-wrong-b", "guide-code-wrong-b.md",
            "The commit reads `chore(scope-a):`, fixed and uncollidable.",
            # The GUIDE still says the ORIGINAL, once-correct thing; what
            # moves is the CODE, which is the direction that real drift
            # actually took - a script's own constants reversing while the
            # guide sat still.
            "The commit reads `chore(scope-b):`, fixed and uncollidable.",
            scope_b="scope-b-mutated")
        cs2c_hits = M.commit_spelling_drift(code_wrong_b_guide,
                                            code_wrong_b_gov)
        check("cs2c ...and the mismatch is caught from the CODE side moving "
              "too, not only the guide side: writer-b.py's own COMMIT_SCOPE "
              "changed to `scope-b-mutated` while its guide paragraph still "
              "claims the old `chore(scope-b):`, and writer-a.py is "
              "unaffected: %r" % (cs2c_hits,),
              len(cs2c_hits) == 1 and "writer-b.py" in cs2c_hits[0][1]
              and "chore(scope-b)" in cs2c_hits[0][1]
              and "chore(scope-b-mutated)" in cs2c_hits[0][1])

        # ---- failure mode 1: a writer with no subsection is a NAMED finding ----
        no_heading_b_guide = _cs_write(
            cs_tmp, "guide-no-heading-b.md",
            "intro\n\n" + heading_a + "\n\n"
            "The commit reads `chore(scope-a):`, fixed and uncollidable.\n\n"
            "## next\n\nnothing here names writer-b.py at all.\n")
        cs3_hits = M.commit_spelling_drift(no_heading_b_guide, correct_gov)
        check("cs3 a writer with NO subsection in the guide at all is a "
              "named finding - not a silently skipped iteration, which is "
              "the shape that would let a new writer ship undocumented: %r"
              % (cs3_hits,),
              len(cs3_hits) == 1 and "writer-b.py" in cs3_hits[0][1]
              and "undocumented" in cs3_hits[0][1])

        no_heading_guide = _cs_write(
            cs_tmp, "guide-no-heading.md",
            "intro\n\nneither writer is named anywhere in this document.\n")
        cs3b_hits = M.commit_spelling_drift(no_heading_guide, correct_gov)
        check("cs3b ...and BOTH writers missing draws TWO findings, one per "
              "writer, not one finding for the pair or a scan that stopped "
              "after the first miss: %r" % (cs3b_hits,),
              len(cs3b_hits) == 2
              and set(w for _f, msg in cs3b_hits for w in ("writer-a.py",
                                                           "writer-b.py")
                      if w in msg) == set(["writer-a.py", "writer-b.py"]))

        missing_guide = os.path.join(cs_tmp, "does-not-exist.md")
        cs5_hits = M.commit_spelling_drift(missing_guide, correct_gov)
        check("cs5 an unreadable guide is named as unreadable: %r"
              % (cs5_hits,),
              len(cs5_hits) == 1 and cs5_hits[0][0] == missing_guide
              and "unreadable" in cs5_hits[0][1])

        # ---- a writer that cannot even be PARSED is named, and its SIBLING is
        # still compared - "could not tell" is a different claim from "not a
        # writer", and it must not swallow the rest of the class with it ----
        torn_gov = os.path.join(cs_tmp, "gov-torn")
        os.mkdir(torn_gov)
        _cs_write(torn_gov, "writer-a.py",
                 'COMMIT_TYPE = "chore"\nCOMMIT_SCOPE = "scope-a"\n')
        _cs_write(torn_gov, "writer-torn.py", "def (:\n")
        torn_guide = _cs_write(
            cs_tmp, "guide-torn.md",
            "intro\n\n" + heading_a + "\n\n"
            "The commit reads `chore(scope-a):`, fixed and uncollidable.\n")
        cs6_hits = M.commit_spelling_drift(torn_guide, torn_gov)
        check("cs6 a script that will not even PARSE is named by its own "
              "path, distinctly from 'not a writer' - and its clean sibling "
              "is STILL compared rather than the whole scan giving up: %r"
              % (cs6_hits,),
              len(cs6_hits) == 1 and "writer-torn.py" in cs6_hits[0][0]
              and "could not be read or parsed" in cs6_hits[0][1])

        # ---- a script defining only ONE of the two constants is simply NOT A
        # WRITER, and draws no finding at all - the redesigned semantics: "not
        # a writer" and "could not tell" (cs6, above) are different claims ----
        half_gov = os.path.join(cs_tmp, "gov-half")
        os.mkdir(half_gov)
        _cs_write(half_gov, "writer-a.py",
                 'COMMIT_TYPE = "chore"\nCOMMIT_SCOPE = "scope-a"\n')
        _cs_write(half_gov, "writer-half.py", 'COMMIT_TYPE = "chore"\n')
        half_guide = _cs_write(
            cs_tmp, "guide-half.md",
            "intro\n\n" + heading_a + "\n\n"
            "The commit reads `chore(scope-a):`, fixed and uncollidable.\n")
        cs7_hits = M.commit_spelling_drift(half_guide, half_gov)
        check("cs7 a script defining only ONE of COMMIT_TYPE/COMMIT_SCOPE is "
              "simply not a writer and draws NOTHING - the guide owes it no "
              "subsection, because it emits no conventional-commit prefix at "
              "all: %r" % (cs7_hits,), cs7_hits == [])

        # ---- failure mode 2: deriving ZERO writers must fail loudly ----
        empty_gov = os.path.join(cs_tmp, "gov-empty")
        os.mkdir(empty_gov)
        cs8_hits = M.commit_spelling_drift(correct_guide, empty_gov)
        check("cs8 an EMPTY governance directory (no .py at all) derives no "
              "writers, and that is a named finding - not an empty class "
              "reported as trivially agreeing: %r" % (cs8_hits,),
              len(cs8_hits) == 1 and empty_gov in cs8_hits[0][0]
              and "no script here defines both" in cs8_hits[0][1])

        no_writer_gov = os.path.join(cs_tmp, "gov-no-writers")
        os.mkdir(no_writer_gov)
        _cs_write(no_writer_gov, "run-test-gate.py",
                 'GATE_NAME = "run-test-gate"\n')
        cs8b_hits = M.commit_spelling_drift(correct_guide, no_writer_gov)
        check("cs8b ...and a directory that DOES have `.py` files, just none "
              "defining both constants, is the SAME finding - a rename that "
              "left the directory non-empty must not read as a clean class "
              "either: %r" % (cs8b_hits,),
              len(cs8b_hits) == 1
              and "no script here defines both" in cs8b_hits[0][1])

        missing_gov = os.path.join(cs_tmp, "does-not-exist-dir")
        cs8c_hits = M.commit_spelling_drift(correct_guide, missing_gov)
        check("cs8c ...and a governance directory that cannot even be "
              "LISTED (moved, renamed) is named as such, distinctly from an "
              "empty one that was actually read: %r" % (cs8c_hits,),
              len(cs8c_hits) == 1 and cs8c_hits[0][0] == missing_gov
              and "could not be listed" in cs8c_hits[0][1])

        # The sibling heading below is deliberately generic prose, not a path
        # under this tree's own product directories: `_refs.missing_references()`
        # reads `tests/` as an ANCHORED surface and would treat a plausible-looking
        # sibling file path as a reference this repository owes on disk, and this
        # fixture only needs a heading at the same LEVEL - never a real script name.
        isolation_guide = _cs_write(
            cs_tmp, "guide-isolation.md",
            "intro\n\n" + heading_a + "\n\nThe commit reads `chore(scope-a):"
            "`.\n\n### some other governance script entirely\n\n"
            "The commit reads `chore(other-scope):`.\n\n" + heading_b
            + "\n\nThe commit reads `chore(scope-b):`.\n")
        cs9_hits = M.commit_spelling_drift(isolation_guide, correct_gov)
        check("cs9 a SIBLING level-3 section's differently-scoped claim, "
              "sitting BETWEEN two real writers' subsections, is not swept "
              "into either comparison - the boundary is the next heading, "
              "not the next writer: %r" % (cs9_hits,), cs9_hits == [])

        # ---- real-content proofs: the real writer and the real guide ----
        # Never a write to the tracked files - both proofs work from a COPY of
        # their real, on-disk content, mutated in memory or on a scratch path.
        real_gov_dir = M._governance_dir()
        real_guide_text = open(M._guide_path(), encoding="utf-8").read()
        writer_heading = M._GOVERNANCE_HEADING_TMPL % ("commit-task-work.py",)
        at = real_guide_text.find(writer_heading)
        noun_guide_text = (real_guide_text[:at] + real_guide_text[at:].replace(
            "`chore(audit-state):`", "`chore(audit-state-WRONG):`", 1)
            if at != -1 else real_guide_text)
        check("cs10setup the noun replacement actually changed the real guide "
              "text inside the writer's own section (so the case below tests "
              "a real mutation, not a no-op on a stale anchor)",
              noun_guide_text != real_guide_text)
        noun_guide = _cs_write(cs_tmp, "guide-noun.md", noun_guide_text)
        cs10_hits = M.commit_spelling_drift(noun_guide, real_gov_dir)
        check("cs10 THE WRITER'S SPELLING MUTATED IN THE GUIDE (a copy, never "
              "the tracked file): commit-task-work.py's real "
              "COMMIT_TYPE/COMMIT_SCOPE catch the reworded paragraph, naming "
              "the writer and both the wrong and the right spelling: %r"
              % (cs10_hits,),
              len(cs10_hits) == 1
              and "commit-task-work.py" in cs10_hits[0][1]
              and "chore(audit-state-WRONG)" in cs10_hits[0][1]
              and "chore(audit-state)" in cs10_hits[0][1])

        real_writer_path = os.path.join(real_gov_dir, "commit-task-work.py")
        real_writer_text = open(real_writer_path, encoding="utf-8").read()
        mutated_writer_text = real_writer_text.replace(
            'COMMIT_SCOPE = "audit-state"', 'COMMIT_SCOPE = "audit-state-x"',
            1)
        check("cs11setup the COMMIT_SCOPE replacement actually changed the "
              "real script text",
              mutated_writer_text != real_writer_text)
        mutated_writer_gov = os.path.join(cs_tmp, "gov-writer-code-wrong")
        os.mkdir(mutated_writer_gov)
        _cs_write(mutated_writer_gov, "commit-task-work.py", mutated_writer_text)
        cs11_hits = M.commit_spelling_drift(governance_dir=mutated_writer_gov)
        check("cs11 THE WRITER'S COMMIT_SCOPE MUTATED IN THE CODE (a copy in a "
              "scratch directory, never the tracked file), checked against "
              "the REAL guide: the real paragraph still claims "
              "`chore(audit-state):` while the mutated copy would emit "
              "`chore(audit-state-x):`, and that is the one finding: %r"
              % (cs11_hits,),
              len(cs11_hits) == 1
              and "commit-task-work.py" in cs11_hits[0][1]
              and "chore(audit-state)" in cs11_hits[0][1]
              and "chore(audit-state-x)" in cs11_hits[0][1])

        # ---- mutation proof: bound on "## " alone and the real guide over-fires ----
        def _weakened_md_subsection(text, head):
            idx = text.find(head)
            if idx == -1:
                return None
            rest = text[idx + len(head):]
            hit = re.search(r"\n## ", rest)
            return rest if hit is None else rest[:hit.start()]

        # Over the isolation fixture, whose level-3 siblings carry their own
        # pairs: the real guide now holds one writer's pair in this section, so
        # a weakened boundary there would sweep in nothing to show.
        isolation_text = open(isolation_guide, encoding="utf-8").read()
        weak_section = _weakened_md_subsection(isolation_text, heading_a)
        weak_hits = []
        weak_seen = set()
        for pair in M._COMMIT_PREFIX_RE.findall(weak_section or ""):
            if pair not in weak_seen:
                weak_seen.add(pair)
                weak_hits.append(pair)
        check("cs12 mutation proof: bound the section on a bare `\\n## ` (the "
              "way `_section_text` does for a level-2 heading) instead of the "
              "next heading at this LEVEL, and the isolation guide sweeps in "
              "its siblings' own claims - more than the one pair writer-a's "
              "level-3 section actually carries (red proves the boundary cs9 "
              "relies on is load-bearing): %r" % (weak_hits,),
              len(weak_hits) > 1
              and M._COMMIT_PREFIX_RE.findall(
                  M._md_subsection(isolation_text, heading_a) or "")
              == [("chore", "scope-a")])
        check("cs13 mutation proof: the real, unweakened commit_spelling_drift() "
              "still agrees over the identical real guide - nothing was left "
              "mutated behind",
              M.commit_spelling_drift() == [])
    finally:
        shutil.rmtree(cs_tmp, ignore_errors=True)

    guide_tmp = tempfile.mkdtemp(prefix="audit-deps-guide-")
    try:
        # ---- the module index: printed on demand, nothing committed to drift ----
        # A fixture whose every fact differs, so each column is told apart from its
        # neighbours: `low` is imported by two modules (the list has more than one
        # name), `my-entry` is an entry with no suite, `high` owns a suite, and
        # `stray` sits in no layer.
        ix_src = os.path.join(guide_tmp, "src")
        ix_tests = os.path.join(guide_tmp, "tests")
        os.makedirs(ix_src)
        os.makedirs(ix_tests)
        for _name, _body in (("low.py", "pass\n"), ("high.py", "import low\n"),
                             ("my-entry.py", "import low\n"), ("stray.py", "pass\n")):
            with open(os.path.join(ix_src, _name), "w", encoding="utf-8") as fh:
                fh.write(_body)
        with open(os.path.join(ix_tests, "test_high.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        ix_layers = (("low",), ("high", "my-entry"))
        ix_text = M.render_index(ix_src, ix_layers, ix_tests)
        check("gi1 render_index states layer, kind, suite and importers per module, "
              "sorted, with an unplaced module named as such and a module nothing "
              "imports saying so: %r" % (ix_text,),
              ix_text == "module index (4 modules, generated by _deps.py "
              "--render-index)\n\n"
              "high  L1  module  suite  imported by: none\n"
              "low  L0  module  no-suite  imported by: high, my-entry\n"
              "my-entry  L1  entry  no-suite  imported by: none\n"
              "stray  unplaced  module  no-suite  imported by: none\n")

        # An edge added to the fixture must show in the importers column and in no
        # other: the mutation this is for is an index that renders the layer table
        # alone and never reads the graph, which gi1 alone cannot tell from a
        # correct one whenever the fixture's edges happen to be the ones it prints.
        with open(os.path.join(ix_src, "stray.py"), "w", encoding="utf-8") as fh:
            fh.write("import high\n")
        ix_edge = M.render_index(ix_src, ix_layers, ix_tests)
        check("gi2 a new import edge changes the importers column of its target and "
              "nothing else, and two renders of the same tree are byte-identical: %r"
              % (ix_edge,),
              ix_edge == ix_text.replace(
                  "high  L1  module  suite  imported by: none",
                  "high  L1  module  suite  imported by: stray")
              and M.render_index(ix_src, ix_layers, ix_tests) == ix_edge)
        # The printed form, as a command: the same text `render_index()` returns, so
        # the guide's pointer to `--render-index` names something that answers.
        _printed = subprocess.run(
            [sys.executable, os.path.join(_output.LINTS_DIR, "_deps.py"),
             "--render-index"], capture_output=True, text=True, timeout=120)
        check("gi3 `_deps.py --render-index` exits 0 and prints `render_index()` over "
              "the real tree, one line per module the layer table places: exit %r"
              % (_printed.returncode,),
              _printed.returncode == 0 and _printed.stdout == M.render_index()
              and len(_printed.stdout.splitlines()) == len(M._all_names()) + 2)
    finally:
        shutil.rmtree(guide_tmp, ignore_errors=True)

    # ------------------------------------------------------- mutation proof: upward edge
    # Same idea _fmt.py's own selftest proves with a hand-mutated formatter: a weakened
    # version of the check (here, one that simply never looks at layer numbers) must MISS
    # the fixture the real function catches - proving f2 above is testing something real,
    # not a case that would pass however the check were (mis)written.
    mut_dir = tempfile.mkdtemp(prefix="audit-deps-mutant-")
    try:
        with open(os.path.join(mut_dir, "low.py"), "w", encoding="utf-8") as fh:
            fh.write("import high\n")
        with open(os.path.join(mut_dir, "high.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        mut_layers = (("low",), ("high",))

        def _weakened_layer_violations(script_dir, layers):
            # The upward-edge pass, deliberately dropped - everything else kept, so the
            # only thing this proves red is the check f2 depends on.
            edges, _broken = M.import_graph(script_dir)
            found = []
            cycle = M._find_cycle(edges)
            if cycle:
                found.append((cycle[0] + ".py", "import cycle: " + " -> ".join(cycle)))
            return found

        weak_hits = _weakened_layer_violations(mut_dir, mut_layers)
        check("m1 mutation proof: with the upward-edge check removed, the SAME fixture "
              "that f2 catches is missed entirely (red proves the case can fail): %r"
              % (weak_hits,), not weak_hits)
        real_hits = M.layer_violations(mut_dir, hooks_dir=tmp, layers=mut_layers)
        check("m2 mutation proof: the real, unweakened check still catches it - nothing "
              "was left mutated behind",
              any("not strictly downward" in v[1] for v in real_hits))
    finally:
        shutil.rmtree(mut_dir, ignore_errors=True)


def _guide_cases(check):
    """The guide's enumeration, the navigability rule, and the scanners reaching
    a subdirectory."""
    # ------------------------------------------ guide_enumeration: real guide + fixtures
    check("e1 the real, shipped guide names no scripts/hooks .py file missing from "
          "either the directory tree or a section-2 heading right now: %r"
          % (M.guide_enumeration(),), not M.guide_enumeration())

    enum_tmp = tempfile.mkdtemp(prefix="audit-deps-enum-")
    try:
        hk_dir = os.path.join(enum_tmp, "hooks")  # empty; no hooks fixtures needed here
        os.makedirs(hk_dir)

        src_a = os.path.join(enum_tmp, "scripts_a")
        os.makedirs(src_a)
        with open(os.path.join(src_a, "present.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        with open(os.path.join(src_a, "no_section.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")

        complete_guide = os.path.join(enum_tmp, "complete.md")
        with open(complete_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  present.py    # a file\n"
                "  no_section.py # another file\n"
                "```\n\n" + M._SECTION2_HEADING + "\n\n"
                "### `present.py`\nprose.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        complete_hits = M.guide_enumeration(complete_guide, script_dir=src_a,
                                            hooks_dir=hk_dir)
        check("e2 a file present in the tree but absent from every section-2 heading "
              "is named as missing its section, and ONLY that: %r" % (complete_hits,),
              complete_hits == [("no_section.py",
                                 "no '### ' heading in '%s' mentions it"
                                 % M._SECTION2_HEADING)])

        src_b = os.path.join(enum_tmp, "scripts_b")
        os.makedirs(src_b)
        with open(os.path.join(src_b, "present.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")
        with open(os.path.join(src_b, "no_tree.py"), "w", encoding="utf-8") as fh:
            fh.write("pass\n")

        no_tree_guide = os.path.join(enum_tmp, "no_tree.md")
        with open(no_tree_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  present.py    # a file\n"
                "```\n\n" + M._SECTION2_HEADING + "\n\n"
                "### `present.py`\nprose.\n\n"
                "### `no_tree.py`\nprose.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        no_tree_hits = M.guide_enumeration(no_tree_guide, script_dir=src_b,
                                           hooks_dir=hk_dir)
        check("e3 a file present in every section-2 heading but absent from the tree "
              "is named as missing from the tree, and ONLY that: %r" % (no_tree_hits,),
              no_tree_hits == [("no_tree.py",
                                "missing from the '%s' tree" % M._TREE_HEADING)])

        # ---- mutation proof: a weakened check must MISS the e3 tree-only fixture ----
        def _weakened_guide_enumeration(guide_path):
            with open(guide_path, "r", encoding="utf-8") as fh:
                text = fh.read()
            section2 = M._section_text(text, M._SECTION2_HEADING)
            headings = (re.findall(r"^### .*$", section2, re.M)
                        if section2 is not None else [])
            found = []
            for rel, _kind, _path in M._real_source_files(src_b, hk_dir):
                base = os.path.basename(rel)
                if not any(base in h for h in headings):  # tree check dropped entirely
                    found.append((rel, "no section heading"))
            return found

        weak_hits = _weakened_guide_enumeration(no_tree_guide)
        check("e4 mutation proof: with the tree-coverage check removed, the SAME "
              "tree-missing fixture e3 catches is missed entirely (red proves e3 is "
              "testing something real): %r" % (weak_hits,),
              not any(f == "no_tree.py" for f, _ in weak_hits))
        real_hits_again = M.guide_enumeration(no_tree_guide, script_dir=src_b,
                                              hooks_dir=hk_dir)
        check("e5 mutation proof: the real, unweakened guide_enumeration() still "
              "catches it - nothing was left mutated behind",
              any(f == "no_tree.py" for f, _ in real_hits_again))

        # ---- the verb a file grows after its heading was written ---------------
        # A FILE IS NOT WHAT GROWS. Both checks above are satisfied for ever by a
        # tree line and a heading written once, while a whole verb lands INSIDE
        # an entry point that has had both for releases - which is how the guide
        # came to describe a command that had learnt to close a task, correct a
        # phase and scope one, and said none of it.
        src_c = os.path.join(enum_tmp, "scripts_c")
        os.makedirs(src_c)
        with open(os.path.join(src_c, "verbs.py"), "w", encoding="utf-8") as fh:
            fh.write("import argparse\n"
                     "p = argparse.ArgumentParser()\n"
                     "p.add_argument('command', choices=['told', 'untold'])\n"
                     "p.add_argument('--flag', choices=['ignored'])\n")
        verb_guide = os.path.join(enum_tmp, "verbs.md")
        with open(verb_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  verbs.py    # a command\n"
                "```\n\n" + M._SECTION2_HEADING + "\n\n"
                "### `verbs.py`\n`told <thing>` does a thing. The word untold "
                "appears here in prose, and prose is not a spelling a reader "
                "can type.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        verb_hits = M.guide_enumeration(verb_guide, script_dir=src_c,
                                        hooks_dir=hk_dir)
        check("e6 a verb the parser accepts and the file's own section never "
              "names in a code span is reported BY THE VERB, while the one it "
              "documents is not - and a mention in prose does not count, which "
              "is the direction a looser match would fail in: %r" % (verb_hits,),
              [problem.split("`")[1] for _f, problem in verb_hits] == ["untold"]
              and all(f == "verbs.py" for f, _p in verb_hits))
        # SECOND DIRECTION: the same fixture with the verb documented reports
        # nothing, so e6 is about the verb and not about the file. The code span
        # goes in a SECOND heading naming the same file, which is also the pin
        # for the "any section that names it" rule - a version reading only the
        # first heading passes e6 and fails here.
        with open(verb_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  verbs.py    # a command\n"
                "```\n\n" + M._SECTION2_HEADING + "\n\n"
                "### `verbs.py`\n`told <thing>` does a thing.\n\n"
                "### `verbs.py`, continued\n`untold --now` closes it.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        check("e7 ...and once a code span names it the file is clean, so what "
              "e6 caught was the missing description and not the fixture: %r"
              % (M.guide_enumeration(verb_guide, script_dir=src_c,
                                     hooks_dir=hk_dir),),
              not M.guide_enumeration(verb_guide, script_dir=src_c,
                                      hooks_dir=hk_dir))
        # A SUBPARSER IS A VERB TOO. A command that moves from one flat parser
        # with a `choices` positional to one subparser per verb spells every verb
        # as `add_parser("<verb>")`, and a reader of `choices` alone stops seeing
        # all of them at once - the file leaves the check without anything going
        # red.
        with open(os.path.join(src_c, "verbs.py"), "w", encoding="utf-8") as fh:
            fh.write("import argparse\n"
                     "p = argparse.ArgumentParser()\n"
                     "sub = p.add_subparsers(dest='command')\n"
                     "sub.add_parser('told', help='x')\n"
                     "sub.add_parser('untold')\n")
        with open(verb_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  verbs.py    # a command\n"
                "```\n\n" + M._SECTION2_HEADING + "\n\n"
                "### `verbs.py`\n`told <thing>` does a thing.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        sub_hits = M.guide_enumeration(verb_guide, script_dir=src_c,
                                       hooks_dir=hk_dir)
        check("e8 a verb spelled as a SUBPARSER is read as one: the undocumented "
              "`untold` is reported and the documented `told` is not: %r"
              % (sub_hits,),
              [problem.split("`")[1] for _f, problem in sub_hits] == ["untold"])
    finally:
        shutil.rmtree(enum_tmp, ignore_errors=True)

    # --------------------------------------------------- navigability_violations
    check("n1 the real tree's long files (>= %d lines) all carry at least 2 "
          "non-selftest section headers - navigability is enforced, not just "
          "declared, with no exceptions left on record: %r"
          % (M._NAV_MIN_LINES, M.navigability_violations()),
          not M.navigability_violations())

    nav_tmp = tempfile.mkdtemp(prefix="audit-deps-nav-")
    try:
        nav_hooks = os.path.join(nav_tmp, "hooks")  # empty; no hooks fixture needed
        os.makedirs(nav_hooks)
        long_path = os.path.join(nav_tmp, "long_file.py")
        with open(long_path, "w", encoding="utf-8") as fh:
            fh.write("pass\n" * (M._NAV_MIN_LINES + 10))
        nav_hits = M.navigability_violations(nav_tmp, hooks_dir=nav_hooks)
        check("n2 a long file with no section headers at all is named as a "
              "navigability violation: %r" % (nav_hits,),
              any(f == "long_file.py" for f, _ in nav_hits))

        # ---- mutation proof: a weakened check must MISS the n2 fixture ----
        def _weakened_navigability_violations(script_dir, hooks_dir):
            return []  # the header-count check removed entirely

        weak_nav_hits = _weakened_navigability_violations(nav_tmp, nav_hooks)
        check("n3 mutation proof: with the header-count check removed, the SAME "
              "headerless-file fixture n2 catches is missed entirely (red proves "
              "n2 is testing something real): %r" % (weak_nav_hits,),
              not any(f == "long_file.py" for f, _ in weak_nav_hits))
        real_nav_hits_again = M.navigability_violations(nav_tmp, hooks_dir=nav_hooks)
        check("n4 mutation proof: the real, unweakened navigability_violations() "
              "still catches it - nothing was left mutated behind",
              any(f == "long_file.py" for f, _ in real_nav_hits_again))

        # ---- a docstring QUOTING the house style is not a section header ----
        # The two files differ in exactly one thing: where the marker lines sit. Same
        # characters, same column, same count - one inside a string, one in real
        # comments - so a check that passes both is reading text and a check that
        # separates them is reading tokens.
        _marker_lines = "# --- reading ---\n# --- writing ---\n"
        _prose_only = ('"""\nWhy this file exists.\n\nHouse style for a long module '
                       'is two top-level markers, spelled\n%s\nso a reader scanning '
                       'the left margin has landmarks.\n"""\n'
                       % _marker_lines) + "pass\n" * M._NAV_MIN_LINES
        _real_markers = _marker_lines + "pass\n" * M._NAV_MIN_LINES
        with open(os.path.join(nav_tmp, "prose_only.py"), "w",
                  encoding="utf-8") as fh:
            fh.write(_prose_only)
        with open(os.path.join(nav_tmp, "real_markers.py"), "w",
                  encoding="utf-8") as fh:
            fh.write(_real_markers)
        nav_prose = M.navigability_violations(nav_tmp, hooks_dir=nav_hooks)
        check("n5 a long file whose only `# --- name ---` lines sit INSIDE its module "
              "docstring carries zero section headers and is named - a docstring "
              "showing the house style is a mention, not a landmark: %r" % (nav_prose,),
              [w for f, w in nav_prose if f == "prose_only.py"]
              == ["%d lines but only 0 non-selftest section header(s) "
                  "(# --- name ---); needs >= 2 to be navigable"
                  % (_prose_only.count("\n"),)])
        check("n6 ...while the file carrying the SAME two marker lines as real "
              "comments is not reported, which is what tells n5 apart from a rule "
              "that stopped counting headers altogether",
              not any(f == "real_markers.py" for f, _ in nav_prose))

        # ---- mutation proof: the line scan this replaced cannot separate them ----
        def _line_scanned_navigability(text):
            return len([1 for line in text.splitlines(True)
                        if M._NAV_HEADER_RE.match(line)
                        and M._NAV_HEADER_RE.match(line).group(1).strip()
                        != "selftest"])

        check("n7 mutation proof: the line-matching form this replaced counts the "
              "docstring's two markers as two headers and reads the prose_only "
              "fixture as navigable - red proves n5 tests the tokens, not the text",
              _line_scanned_navigability(_prose_only) == 2
              and _line_scanned_navigability(_real_markers) == 2)
        check("n8 mutation proof: the real, token-reading form separates the two - "
              "nothing was left mutated behind: %r"
              % (M._section_header_names(_prose_only),),
              M._section_header_names(_prose_only) == []
              and M._section_header_names(_real_markers) == ["reading", "writing"])

        # ---- a file that will not tokenize is named, never skipped ----
        with open(os.path.join(nav_tmp, "broken.py"), "w", encoding="utf-8") as fh:
            fh.write("def (\n" + "pass\n" * M._NAV_MIN_LINES)
        nav_broken = M.navigability_violations(nav_tmp, hooks_dir=nav_hooks)
        check("n9 a long file that will not tokenize is reported as such rather than "
              "skipped - a scan that passes over a file it could not read is claiming "
              "a clean answer about it: %r" % (nav_broken,),
              any(f == "broken.py" and "does not tokenize" in w
                  for f, w in nav_broken)
              and M._section_header_names("def (\n") is None)

        # ---- and a file that will not OPEN is named on the same argument ----
        # The tokenize branch has always reported its file; the READ branch was
        # a bare `continue` beside it, so this function disagreed with its own
        # docstring and an unreadable file came back looking navigable. The
        # fixture is a real mis-encoded asset rather than a chmod, because the
        # windows CI leg cannot make a file unreadable by permission.
        with open(os.path.join(nav_tmp, "mojibake.py"), "wb") as fh:
            fh.write(b"# \xff\xfe not utf-8\n" + b"pass\n" * M._NAV_MIN_LINES)
        nav_unread = M.navigability_violations(nav_tmp, hooks_dir=nav_hooks)
        check("n10 a .py that will not DECODE is named, not skipped - the "
              "sibling ui rule swallowed exactly this and so did this branch, "
              "which made 'could not read it' print identically to 'nothing "
              "wrong with it': %r"
              % ([w for f, w in nav_unread if f == "mojibake.py"],),
              any(f == "mojibake.py" and "unreadable" in w
                  for f, w in nav_unread))
        check("n11 ...and the clean fixtures beside it are still not named, so "
              "n10 is not passing because the scan started reporting everything",
              not any(f == "real_markers.py" for f, _ in nav_unread))
    finally:
        shutil.rmtree(nav_tmp, ignore_errors=True)

    # ------------------------------------------- the scanners reach a subdirectory
    # A recursive walk that is never handed a subdirectory proves nothing, so this
    # builds one. Every scanner in this module used a flat `os.listdir`, which is
    # why `CONTRIBUTING.md` had to forbid a `.py` below scripts/ or hooks/: the file
    # did not fail anything, it stopped being scanned and said so nowhere. The
    # fixture puts the offence one level down in each direction - an upward edge in
    # `scripts/usage/`, a banned hooks->scripts import in `hooks/nested/` - and the
    # clean second direction beside each of them.
    rec = tempfile.mkdtemp(prefix="audit-deps-rec-")
    try:
        rec_scripts = os.path.join(rec, "scripts")
        rec_hooks = os.path.join(rec, "hooks")
        for _d in (rec_scripts, rec_hooks,
                   os.path.join(rec_scripts, "usage"),
                   os.path.join(rec_scripts, "panel"),
                   os.path.join(rec_hooks, "nested")):
            os.makedirs(_d)

        def _rec_write(*parts):
            body = parts[-1]
            with open(os.path.join(rec, *parts[:-1]), "w", encoding="utf-8") as fh:
                fh.write(body)

        _rec_write("scripts", "flat_low.py", "pass\n")
        _rec_write("scripts", "high.py", "pass\n")
        # One directory down and UPWARD: L0 reaching L1. The offence.
        _rec_write("scripts", "usage", "core.py", "import high\n")
        # One directory down and DOWNWARD: L1 reaching L0. Legal, and must stay legal.
        _rec_write("scripts", "panel", "clean.py", "import flat_low\n")
        # A hook one directory down importing a scripts module that is ITSELF only
        # findable one directory down - both walks have to work for this to be named.
        _rec_write("hooks", "nested", "sneaky.py", "import core\n")
        _rec_write("hooks", "nested", "fine.py", "import os\n")
        rec_layers = (("core", "flat_low"), ("clean", "high"))

        rec_modules, rec_collisions = M._module_files(rec_scripts)
        rec_map = dict((name, [rel for rel, _p in entries])
                       for name, entries in rec_modules.items())
        check("w1 the scripts walk descends into subdirectories, keys each file by its "
              "BASENAME (the only name `import` or `_loader` can spell) and remembers the "
              "relative path to report it by: %r" % (rec_map,),
              rec_map == {"clean": ["panel/clean.py"], "core": ["usage/core.py"],
                          "flat_low": ["flat_low.py"], "high": ["high.py"]})

        rec_hits = sorted(M.layer_violations(rec_scripts, hooks_dir=rec_hooks,
                                             layers=rec_layers))
        check("w2 the whole violation list is EXACTLY the two offences, one from a "
              "scripts file one directory down and one from a hooks file one directory "
              "down, each NAMED BY ITS RELATIVE PATH rather than by a bare basename the "
              "reader would have to go hunting for. Counted as a whole list, not found "
              "one at a time, so a walk that sees one of the two cannot pass: %r"
              % (rec_hits,),
              rec_hits == [
                  ("nested/sneaky.py",
                   "imports scripts module core - hooks must not depend on scripts"),
                  ("usage/core.py",
                   "imports high (layer 1) from layer 0 - not strictly downward")])
        check("w3 ...and the second direction, which w2's exact list already carries and "
              "this states out loud: a LEGAL downward import from `panel/clean.py`, and a "
              "hook one level down importing only stdlib, are both left alone. Living in "
              "a folder is not the offence - it never was: %r" % (rec_hits,),
              not any(f in ("panel/clean.py", "nested/fine.py") for f, _w in rec_hits))

        rec_edges, rec_broken = M.import_graph(rec_scripts)
        check("w4 a file one directory down is the node `core`, not `usage/core` - the "
              "name every real edge in this tree is spelled with. Pinned because the "
              "alternative silently matches nothing: %r %r" % (rec_edges, rec_broken),
              rec_edges == [("clean", "flat_low"), ("core", "high")] and not rec_broken)

        # ---- mutation proof: the flat scan this replaced misses both offences ----
        def _flat_relnames(directory):
            """The `os.listdir` these scanners used to call: one level, no walk."""
            return sorted(f for f in os.listdir(directory) if f.endswith(".py"))

        def _flat_layer_violations(script_dir, hooks_dir, layers):
            # `layer_violations()` with ONE thing swapped back - the recursive walk
            # returns to the flat listing. The edge walk, the layer comparison and the
            # hooks rule are all the real ones, so an empty result here is about file
            # discovery and nothing else.
            names = dict((f[:-3], os.path.join(script_dir, f))
                         for f in _flat_relnames(script_dir))
            found = []
            for mod in sorted(names):
                with open(names[mod], "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=mod)
                for imported in M._imported_sibling_names(tree, set(names), mod):
                    li = M._layer_of(mod, layers)
                    lj = M._layer_of(imported, layers)
                    if li is not None and lj is not None and not (li > lj):
                        found.append((mod + ".py",
                                      "imports %s (layer %d) from layer %d - not "
                                      "strictly downward" % (imported, lj, li)))
            for fname in _flat_relnames(hooks_dir):
                with open(os.path.join(hooks_dir, fname), "r", encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=fname)
                for imported in M._imported_sibling_names(tree, set(names), None):
                    found.append((fname, "imports scripts module %s - hooks must not "
                                  "depend on scripts" % imported))
            return found

        weak_rec_hits = _flat_layer_violations(rec_scripts, rec_hooks, rec_layers)
        check("w5 mutation proof: with the walk swapped back for the flat `os.listdir` "
              "it replaced, BOTH offences w2 catches are missed entirely - the scan "
              "returns %r and %r and reports a clean tree. That is the exact failure "
              "`CONTRIBUTING.md`'s old flat-files rule existed to avoid: %r"
              % (_flat_relnames(rec_scripts), _flat_relnames(rec_hooks), weak_rec_hits),
              weak_rec_hits == [])
        rec_again = M.layer_violations(rec_scripts, hooks_dir=rec_hooks, layers=rec_layers)
        check("w6 mutation proof: the real, unweakened check still names both - each "
              "KIND counted separately, so a version that finds the scripts one and "
              "drops the hooks one cannot pass here. Counting the list length alone "
              "would not do it: a flat scan turns those same two files into two "
              "'stale table entry' violations and lands on 2 as well, which is the "
              "shape of a fixture that cannot tell the two implementations apart: %r"
              % (rec_again,),
              len([v for v in rec_again if "not strictly downward" in v[1]]) == 1
              and len([v for v in rec_again if "imports scripts module" in v[1]]) == 1
              and len(rec_again) == 2)

        # ---- guide_enumeration: matched by basename, reported by relative path ----
        rec_guide = os.path.join(rec, "guide.md")
        with open(rec_guide, "w", encoding="utf-8") as fh:
            fh.write(
                "intro\n\n" + M._TREE_HEADING + "\n\n```\n"
                "  flat_low.py\n  high.py\n  usage/\n    core.py\n```\n\n"
                + M._SECTION2_HEADING + "\n\n"
                "### `flat_low.py`\nprose.\n\n"
                "### `high.py`\nprose.\n\n"
                "### `core.py`\nprose.\n\n"
                "## 3. Next section\nnot part of section 2.\n"
            )
        rec_enum_hooks = os.path.join(rec, "empty_hooks")
        os.makedirs(rec_enum_hooks)
        rec_enum = M.guide_enumeration(rec_guide, script_dir=rec_scripts,
                                       hooks_dir=rec_enum_hooks)
        check("w7 a file one directory down that the guide never mentions is named, by "
              "its relative path - and `usage/core.py`, which the tree draws as an "
              "indented `core.py` under a `usage/` line, is NOT, because the match is on "
              "the BASENAME. Both directions in one exact list, which is also what fails "
              "if the rule is ever tightened to demand the literal `usage/core.py` a "
              "correctly drawn tree does not contain: %r" % (rec_enum,),
              rec_enum == [
                  ("panel/clean.py", "missing from the '%s' tree" % M._TREE_HEADING),
                  ("panel/clean.py", "no '### ' heading in '%s' mentions it"
                   % M._SECTION2_HEADING)])

        # ---- navigability: a long file one directory down is still judged ----
        nav_scripts = os.path.join(rec, "nav", "scripts", "deep")
        os.makedirs(nav_scripts)
        nav_hooks_dir = os.path.join(rec, "nav", "hooks")
        os.makedirs(nav_hooks_dir)
        with open(os.path.join(nav_scripts, "long_file.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("pass\n" * (M._NAV_MIN_LINES + 10))
        nav_deep = M.navigability_violations(os.path.join(rec, "nav", "scripts"),
                                             hooks_dir=nav_hooks_dir)
        check("w8 a long, headerless file one directory down is a navigability "
              "violation like any other, named `deep/long_file.py`: %r" % (nav_deep,),
              [f for f, _w in nav_deep] == ["deep/long_file.py"])

        # ---- the price of naming nodes by basename, charged rather than assumed ----
        coll = os.path.join(rec, "collide")
        os.makedirs(os.path.join(coll, "usage"))
        os.makedirs(os.path.join(coll, "panel"))
        for _sub in ("usage", "panel"):
            with open(os.path.join(coll, _sub, "core.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("pass\n")
        coll_hits = M.layer_violations(coll, hooks_dir=rec_enum_hooks,
                                       layers=(("core",),))
        check("w9 two files claiming one module name is a violation IN ITS OWN WORDS, "
              "naming both paths - not a silently kept last-one-wins. They would be a "
              "single node in the graph, each wearing the other's edges, and every "
              "later judgement would be about a tree that is not there: %r" % (coll_hits,),
              len(coll_hits) == 1 and coll_hits[0][0] == "panel/core.py"
              and "claimed by 2 files" in coll_hits[0][1]
              and "usage/core.py" in coll_hits[0][1])
        check("w10 ...and the second direction: two DIFFERENT basenames in two different "
              "subdirectories are not a collision. Reads vacuous, and is the only case "
              "that fails if uniqueness is ever implemented as 'more than one directory' "
              "rather than 'more than one file per name' - which would make the whole "
              "recursion unusable: %r" % (rec_collisions,),
              rec_collisions == [])
    finally:
        shutil.rmtree(rec, ignore_errors=True)
    _agent_ending_cases(check)


# An agent definition that files its return through `submit`, written to hold
# the ending a sub-agent must reach: the filing block last, the warning that a
# printed return files nothing after it, and no section past them.
_AE_BLOCK = ("```sh\n"
             "drive-phase.py submit <id> --role reviewer <<'AUDIT_RETURN'\n"
             "<the return object, as JSON>\n"
             "AUDIT_RETURN\n"
             "```\n")


def _agent_ending_cases(check):
    """Every agent definition whose return `drive-phase.py submit` files ends
    on that command, so a sub-agent's last read is the step it must take."""
    real = M.submit_ending_drift()
    check("ae1 every shipped agent definition that files its return through "
          "`drive-phase.py submit` ends on that command - its last fenced "
          "block is the submit, no section follows it, and it says a printed "
          "return files nothing: %r" % (real,), real == [])
    named = M.submit_filing_agents()
    check("ae2 the rule reads at least the reviewer's definition - the one "
          "agent that files a return - and not the executor's, which no "
          "longer exists, nor the explorer's - a walk finding no filing agent "
          "is no verdict: %r" % (named,),
          "audit-reviewer.md" in named and "audit-executor.md" not in named
          and "audit-explorer.md" not in named)

    tmp = tempfile.mkdtemp(prefix="audit-deps-ending-")
    try:
        def agents(**docs):
            where = os.path.join(tmp, "agents-%d" % (len(os.listdir(tmp)),))
            os.makedirs(where)
            for name, text in docs.items():
                with open(os.path.join(where, name + ".md"), "w",
                          encoding="utf-8") as fh:
                    fh.write(text)
            return where

        warning = M.printed_files_nothing()
        check("ae8 the warning is read from the brief writer's own constant, "
              "one home for both surfaces: %r" % (warning,),
              isinstance(warning, str) and "files nothing" in warning)
        tail = "\n%s\n" % (warning,)
        prose = agents(
            ending=("# Agent\n\nRules.\n\n**Your last act:** run the "
                    "`drive-phase.py submit` command your brief prints.\n"))
        check("ae3 a definition naming the submit only in a sentence - no "
              "block carrying the command - is named: %r"
              % (M.submit_ending_drift(prose),),
              [p for _n, p in M.submit_ending_drift(prose)
               if "no fenced block" in p] != [])
        after = agents(
            ending="# Agent\n\n" + _AE_BLOCK + tail + "\n## Return format\n\n"
                   "{}\n")
        check("ae4 a section after the filing block is named - the block is "
              "not the end: %r" % (M.submit_ending_drift(after),),
              [p for _n, p in M.submit_ending_drift(after)
               if "after" in p] != [])
        unwarned = agents(ending="# Agent\n\n" + _AE_BLOCK)
        check("ae5 a filing block with no word that a printed return files "
              "nothing is named: %r" % (M.submit_ending_drift(unwarned),),
              [p for _n, p in M.submit_ending_drift(unwarned)
               if "files nothing" in p] != [])
        good = agents(ending="# Agent\n\nRules.\n\n" + _AE_BLOCK + tail,
                      other="# Explorer\n\nReturns a JSON array.\n")
        check("ae6 THE ALLOW TWIN: a definition ending on the block and the "
              "warning is quiet, and one that never names the submit is not "
              "read at all: %r" % (M.submit_ending_drift(good),),
              M.submit_ending_drift(good) == []
              and M.submit_filing_agents(good) == ["ending.md"])
        empty = agents(other="# Explorer\n\nReturns a JSON array.\n")
        missing = os.path.join(tmp, "no-such-dir")
        check("ae7 a directory holding no filing agent, and one that cannot be "
              "read, are each a finding - never an empty, agreeing answer: "
              "%r / %r" % (M.submit_ending_drift(empty),
                           M.submit_ending_drift(missing)),
              len(M.submit_ending_drift(empty)) == 1
              and len(M.submit_ending_drift(missing)) == 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _boundary_cases(check):
    """The `tests/` and `tools/lints/` boundaries the product may not cross."""
    # ---- the tests/ boundary: the product may not depend on its own test tree ----
    # Fixtures, because the real tree is (and must stay) clean, and a rule only ever
    # seen returning [] is a rule that might be returning [] for the wrong reason.
    tb_s = tempfile.mkdtemp(prefix="deps-testboundary-s-")
    tb_h = tempfile.mkdtemp(prefix="deps-testboundary-h-")
    tb_t = tempfile.mkdtemp(prefix="deps-testboundary-t-")
    try:
        def _wtb(root, name, text):
            with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                fh.write(text)

        _wtb(tb_t, "_harness.py", "def run(body):\n    return 0\n")
        _wtb(tb_t, "test_thing.py", "x = 1\n")
        _wtb(tb_s, "reaches_in.py", "import _harness\nx = 1\n")
        _wtb(tb_s, "reaches_in_from.py", "from _harness import run\nx = 1\n")
        _wtb(tb_s, "loads_it.py",
             'import _loader\n\n\ndef f():\n'
             '    return _loader.load_script("test_thing.py")\n')
        # The shape the three migrated files actually have: a test file named in
        # PROSE, so a reader knows where the cases went. Not an edge, and the only
        # case that fails if this lint is ever widened to "any .py literal".
        #
        # The anchor is BUILT, never spelled beside the filename: this file is one of
        # `_refs`' anchored surfaces, so an anchor written immediately in front of a
        # tests/ filename here would be a real reference to a fixture that exists for
        # four milliseconds, and `_refs.missing_references()` reports it. Learned by
        # doing it twice - the second time inside the comment saying not to.
        _anchor = "plugins/audit/"
        _wtb(tb_s, "only_points_at_it.py",
             '"""Its cases live in %stests/test_thing.py."""\n'
             'import _loader\n\n\ndef f():\n'
             '    print("moved to %stests/test_thing.py")\n'
             '    return _loader\n' % (_anchor, _anchor))
        _wtb(tb_h, "hook_reaches_in.py", "import _harness\nx = 1\n")
        _wtb(tb_h, "hook_clean.py", "import json\nx = 1\n")

        tb = M.tests_import_violations(tb_s, tb_h, tb_t)
        named_tb = sorted(n for n, _w in tb)
        check("tb1 a scripts/ file that imports the harness is reported, and so is "
              "the `from ... import` form - one rule, both spellings: %r" % (named_tb,),
              "scripts/reaches_in.py" in named_tb
              and "scripts/reaches_in_from.py" in named_tb)
        check("tb2 a HOOK that reaches into tests/ is reported too. hooks/ may not "
              "import scripts/ either, and both rules exist so the thing that runs on "
              "every tool call stays loadable from a launcher: %r" % (named_tb,),
              "hooks/hook_reaches_in.py" in named_tb)
        check("tb3 a `_loader` call naming a tests/ file is an edge as much as an "
              "import is - most of this tree's real edges are loader calls: %r"
              % (named_tb,), "scripts/loads_it.py" in named_tb)
        check("tb4 a file that merely NAMES a test file in a docstring and a print is "
              "NOT reported. Reads vacuous, and is the only case that fails if this "
              "widens to any `.py` literal - which would report all three migrated "
              "files, whose pointer messages say exactly that: %r" % (named_tb,),
              "scripts/only_points_at_it.py" not in named_tb
              and "hooks/hook_clean.py" not in named_tb)
        check("tb5 the message names the kind of edge, so the reader knows whether to "
              "look for an `import` or a loader call: %r" % ([w for _n, w in tb],),
              any("imports _harness from tests/" in w for _n, w in tb)
              and any("runtime-loads test_thing from tests/" in w for _n, w in tb))
        check("tb6 an empty (or absent) tests/ yields no violations, and is not "
              "confused with a clean scan of a populated one",
              M.tests_import_violations(tb_s, tb_h,
                                        os.path.join(tb_t, "no-such-dir")) == [])
    finally:
        shutil.rmtree(tb_s, ignore_errors=True)
        shutil.rmtree(tb_h, ignore_errors=True)
        shutil.rmtree(tb_t, ignore_errors=True)

    check("tb7 ...and the REAL tree carries none. This is the case that goes red the "
          "day a script imports the harness: %r" % (M.tests_import_violations(),),
          M.tests_import_violations() == [])
    check("tb8 tests/ is deliberately absent from LAYERS - a test file has no position "
          "in the product's import order, and tb7 is the rule that replaces one: %r"
          % (sorted(set(M._all_names()) & set(os.path.basename(r)[:-3]
                                              for r, _p in _output.py_files(
                                                  M._output.TESTS_DIR))),),
          not (set(M._all_names()) & set(os.path.basename(r)[:-3]
                                         for r, _p in _output.py_files(M._output.TESTS_DIR))))

    # ---- the tools/lints/ boundary: the product may not depend on development code
    # `_deps` and `_refs` left `scripts/`, so a shipped file importing one works here
    # and is an ImportError in every install. Fixtures in both directions, for the
    # reason the tests/ block above gives.
    lb_s = tempfile.mkdtemp(prefix="deps-lintsboundary-s-")
    lb_h = tempfile.mkdtemp(prefix="deps-lintsboundary-h-")
    lb_t = tempfile.mkdtemp(prefix="deps-lintsboundary-t-")
    lb_l = tempfile.mkdtemp(prefix="deps-lintsboundary-l-")
    try:
        def _wlb(root, name, text):
            with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                fh.write(text)

        _wlb(lb_l, "_fake_lint.py", "def judge():\n    return []\n")
        _wlb(lb_s, "imports_lint.py", "import _fake_lint\nx = 1\n")
        _wlb(lb_s, "loads_lint.py",
             'import _loader\n\n\ndef f():\n'
             '    return _loader.load_script("_fake_lint.py")\n')
        _wlb(lb_s, "clean.py", "import json\nx = 1\n")
        _wlb(lb_h, "hook_imports_lint.py", "import _fake_lint\nx = 1\n")
        lb = M.tests_import_violations(lb_s, lb_h, lb_t, lb_l)
        lb_named = sorted(n for n, _w in lb)
        check("lb1 a scripts/ file that imports a lint module, one that loads it "
              "through `_loader`, and a HOOK that imports it are each reported, "
              "naming tools/lints/ as where the edge points: %r" % (lb,),
              lb_named == ["hooks/hook_imports_lint.py", "scripts/imports_lint.py",
                           "scripts/loads_lint.py"]
              and all("tools/lints/" in w for _n, w in lb))
        # The default: `script_dir` left at the real `scripts/`, so the real lints
        # directory is the one asked about - rebound to the fixture for the call,
        # because the real tree has no shipped file importing a lint module to plant.
        _lb_real = M._output.LINTS_DIR
        M._output.LINTS_DIR = lb_l
        try:
            lb_default = M.tests_import_violations(None, lb_h, lb_t)
        finally:
            M._output.LINTS_DIR = _lb_real
        check("lb1b ...and with `script_dir` and `lints_dir` both left at their "
              "defaults the directory asked about is `_output.LINTS_DIR`, so the "
              "hook that imports a lint module is reported without the caller "
              "naming it: %r" % (lb_default,),
              [n for n, _w in lb_default] == ["hooks/hook_imports_lint.py"])
        check("lb2 ...and a file that touches neither is not reported, and a "
              "fixture `scripts/` handed in WITHOUT a lints directory is not "
              "asked about the real one - the two directions of one rule, so a "
              "check that fired on everything or on nothing fails here: %r"
              % (M.tests_import_violations(lb_s, lb_h, lb_t),),
              "scripts/clean.py" not in lb_named
              and M.tests_import_violations(lb_s, lb_h, lb_t) == [])
    finally:
        for _d in (lb_s, lb_h, lb_t, lb_l):
            shutil.rmtree(_d, ignore_errors=True)
    check("lb3 the two lint modules are deliberately absent from LAYERS, and "
          "`tests_import_violations()` over the real tree - which now reads "
          "tools/lints/ as well - is the rule that replaces a position: %r"
          % (sorted(set(M._all_names()) & set(os.path.basename(r)[:-3]
                                              for r, _p in _output.py_files(
                                                  M._output.LINTS_DIR))),),
          not (set(M._all_names()) & set(os.path.basename(r)[:-3]
                                         for r, _p in _output.py_files(
                                             M._output.LINTS_DIR)))
          and os.path.isfile(os.path.join(M._output.LINTS_DIR, "_deps.py")))


def _hook_plan_and_prose_cases(check):
    """Which tree a hook reads the plan from, and the prose documents' numbers."""
    # ---- which tree a hook reads the plan from (`ht*`) ------------------------
    # Fixtures in both directions: the shapes the hooks had (a reader beside
    # `repo_root`, directly and through a helper of the same file) and the
    # shapes that must stay quiet (config and session state only; the tree from
    # `tree_for`). A lint only ever seen returning [] over the real tree could be
    # returning [] for the wrong reason.
    ht = tempfile.mkdtemp(prefix="deps-hooktree-")
    try:
        def _wht(name, text):
            with open(os.path.join(ht, name), "w", encoding="utf-8") as fh:
                fh.write(text)
        _hdr = "import _config\n\n\n"
        _wht("direct.py", _hdr +
             "def decide(data):\n"
             "    root = _config.repo_root(data)\n"
             "    return _config.manifest_state(root, 'm.json')\n")
        _wht("helper.py", _hdr +
             "def _covered(root):\n"
             "    return _config.in_progress_files(root, 'm.json')\n\n\n"
             "def decide(data):\n"
             "    root = _config.repo_root(data)\n"
             "    return _covered(root)\n")
        _wht("state_only.py", _hdr +
             "def main(data):\n"
             "    root = _config.repo_root(data)\n"
             "    cfg = _config.load(root)\n"
             "    return _config.state_dir(root, cfg)\n")
        _wht("tree.py", _hdr +
             "def decide(data, path):\n"
             "    tree = _config.tree_for(data, path)\n"
             "    return _config.in_journal(tree['root'], tree['cfg'], path)\n")
        _wht("_config.py", _hdr.replace("import _config\n", "") +
             "def repo_root(data):\n    return data\n\n\n"
             "def manifest_state(root, rel):\n    return repo_root(root)\n")
        _wht("broken.py", "def (:\n")
        _ht = M.hook_tree_violations(ht)
        _ht_files = sorted(set(f for f, _w in _ht))
        check("ht1 a hook scope reading the plan beside `repo_root` is reported, "
              "naming the reader it reached: %r" % (_ht,),
              any(f == "direct.py" and "_config.manifest_state" in w
                  for f, w in _ht))
        check("ht2 ...and so is one that reaches the reader through a helper of "
              "its own file - the fixpoint, and the shape `decide` -> `classify` "
              "had: %r" % (_ht,),
              any(f == "helper.py" and "_covered -> _config.in_progress_files" in w
                  for f, w in _ht))
        check("ht3 `repo_root` for the config and the session's own state is not "
              "a finding - the allow case, and the one that fails if the lint "
              "widens to every `repo_root`: %r" % (_ht_files,),
              "state_only.py" not in _ht_files)
        check("ht4 a reader handed the tree `tree_for` answered is not a finding "
              "either: %r" % (_ht_files,), "tree.py" not in _ht_files)
        check("ht5 `_config.py` defines both halves and is not read as a hook, "
              "while a file that will not parse is reported rather than skipped: "
              "%r" % (_ht_files,),
              "_config.py" not in _ht_files and "broken.py" in _ht_files)
        # The same defect by another spelling: PROJECT_ONLY is the project.
        _wht("project_only.py", _hdr +
             "def decide(data):\n"
             "    home = _config.tree_for(data, _config.PROJECT_ONLY)\n"
             "    return _config.manifest_state(home['root'], 'm.json')\n")
        _wht("project_only_placed.py", _hdr +
             "def _judge(data, path, cfg):\n"
             "    tree = _config.tree_for(data, path, cfg)\n"
             "    return tree\n\n\n"
             "def decide(data, path):\n"
             "    home = _config.tree_for(data, _config.PROJECT_ONLY)\n"
             "    tree = _judge(data, path, home['cfg'])\n"
             "    return _config.in_journal(tree['root'], home['cfg'], path)\n")
        _wht("alias.py", _hdr +
             "rr = _config.repo_root\n\n\n"
             "def decide(data):\n"
             "    return _config.manifest_state(rr(data), 'm.json')\n")
        _ht = M.hook_tree_violations(ht)
        _ht_files = sorted(set(f for f, _w in _ht))
        check("ht7 a scope that asks `tree_for` only for PROJECT_ONLY and reads "
              "the plan is reported - the project's plan by another spelling: %r"
              % (_ht_files,), "project_only.py" in _ht_files)
        check("ht8 ...while one whose callee PLACES a target is not - the "
              "allow case beside ht7: %r" % (_ht_files,),
              "project_only_placed.py" not in _ht_files)
        check("ht9 a name bound to `_config.repo_root` is the call itself: %r"
              % (_ht_files,), "alias.py" in _ht_files)
        _wht("import_alias.py", "from _config import repo_root as rr\n"
             "import _config\n\n\n"
             "def decide(data):\n"
             "    return _config.manifest_state(rr(data), 'm.json')\n")
        _ht = M.hook_tree_violations(ht)
        check("ht13 a name imported FROM `_config` is the call itself too: %r"
              % (sorted(set(f for f, _w in _ht)),),
              "import_alias.py" in set(f for f, _w in _ht))
        # The exemption table, both directions, on a fixture file of the
        # exempted name.
        _ex = tempfile.mkdtemp(prefix="deps-hooktree-ex-")
        try:
            with open(os.path.join(_ex, "guard-bash-writes.py"), "w",
                      encoding="utf-8") as fh:
                fh.write(_hdr + "def decide(data):\n"
                         "    home = _config.tree_for(data, _config.PROJECT_ONLY)\n"
                         "    return _config.manifest_state(home['root'], 'm')\n")
            check("ht10 a scope HOOK_TREE_EXEMPT names, with a reason, is "
                  "excused: %r" % (M.hook_tree_violations(_ex),),
                  M.hook_tree_violations(_ex) == [])
            _saved = M.HOOK_TREE_EXEMPT
            M.HOOK_TREE_EXEMPT = (("guard-bash-writes.py", "decide", "  "),)
            try:
                _blank = M.hook_tree_violations(_ex)
            finally:
                M.HOOK_TREE_EXEMPT = _saved
            check("ht11 ...but a row with no reason excuses nothing: %r"
                  % (_blank,), len(_blank) == 1)
            with open(os.path.join(_ex, "guard-bash-writes.py"), "w",
                      encoding="utf-8") as fh:
                fh.write(_hdr + "def decide(data):\n    return data\n")
            _stale = M.hook_tree_violations(_ex)
            check("ht12 ...and a row that no longer matches a finding is itself "
                  "reported as stale: %r" % (_stale,),
                  len(_stale) == 1 and "stale" in _stale[0][1])
            os.remove(os.path.join(_ex, "guard-bash-writes.py"))
            _gone = M.hook_tree_violations(_ex)
            check("ht14 ...and so is a row naming a hook file that no longer "
                  "exists: %r" % (_gone,),
                  len(_gone) == 1 and "guard-bash-writes.py" in _gone[0][1])
        finally:
            shutil.rmtree(_ex, ignore_errors=True)
    finally:
        shutil.rmtree(ht, ignore_errors=True)
    check("ht6 ...and the REAL hooks carry none: every manifest or journal read "
          "in hooks/ asks `_config.tree_for` which tree the work is in: %r"
          % (M.hook_tree_violations(),), M.hook_tree_violations() == [])

    # --- dpn: the prose docs accumulate one stale number per module -----------
    _dpn = M.doc_prose_numbers()
    check("dpn0 no prose doc writes a present-tense number - they carry a line "
          "per module, so they accrue one stale number per module; two of the "
          "five case counts were already wrong when the first family landed "
          "(_policy 60 vs 71, _refs 32 vs 80), and all three of the persistence "
          "and completeness claims were wrong when these two did: %r"
          % (_dpn[:6],),
          _dpn == [])
    # Vacuity FIRST: "no claims" and "read nothing" print identically otherwise.
    #
    # TWO TERMS. `scan_floor()` holds the scanned set against the
    # candidate count the walk produced, which catches an exemption row that grew;
    # the second term is a PLAIN recursive walk for `.md` under the plugin, which
    # needs no `.gitignore` and so cannot fail the way the derivation can. A
    # derivation collapsing is the failure a floor derived from it cannot see.
    _dpn_scan = _output_lints.prose_scan_set((".md",))
    _dpn_plain = 0
    for _droot, _ddirs, _dfiles in os.walk(M._output.PLUGIN_ROOT):
        _ddirs[:] = [_d for _d in _ddirs if _d != "__pycache__"]
        _dpn_plain += len([_f for _f in _dfiles if _f.endswith(".md")])
    check("dpn1 dpn0 read the tree, by two measures that fail differently - %d "
          "document(s) scanned of %d candidate(s), floor %d, against %d `.md` "
          "found under the plugin by a walk that reads no `.gitignore`; the set is "
          "%s"
          % (len(_dpn_scan["paths"]), _dpn_scan["candidates"],
             _output_lints.scan_floor(_dpn_scan["candidates"]), _dpn_plain,
             _dpn_scan["basis"]),
          _dpn_scan["problem"] is None
          and len(_dpn_scan["paths"])
              >= _output_lints.scan_floor(_dpn_scan["candidates"])
          and _dpn_scan["candidates"] > _dpn_plain)
    # THE THREE DOCUMENTS THAT USED TO BE THE WHOLE LIST, now the seed of a
    # BLINDNESS check rather than the input. Each claims to be a definition of how
    # this repo works, so a derivation that stopped reaching one of them has gone
    # quiet rather than clean. This is the direction dpn1's floor cannot cover: the
    # walk can lose a specific document while staying far above any count.
    _dpn_seed = [_d for _d in M._PROSE_DOCS if _d not in _dpn_scan["paths"]]
    check("dpn2b the derived set still reaches every document that was named by "
          "hand before it - a walk that dropped one of these would report the "
          "same clean list it reports now: %r" % (_dpn_seed,),
          _dpn_seed == [])
    # AND THE POINT OF DERIVING IT: the PRODUCT is in the set now. A stale count
    # in the plugin's README or in a `commands/*.md` is a defect a USER meets, and
    # not one of these was read by anything while the list was three files long.
    _dpn_product = dict(
        (_label, len([_r for _r in _dpn_scan["paths"] if _r.startswith(_label)]))
        for _label in ("plugins/audit/commands/", "plugins/audit/reference/",
                       "plugins/audit/skills/", "plugins/audit/agents/",
                       "plugins/audit/scripts/ui/", ".claude/skills/"))
    check("dpn2c ...and the set reaches the PRODUCT - the plugin's README, its "
          "commands, its reference docs, its skills and agents - plus the "
          "per-surface part counts under `scripts/ui/`, which is where a "
          "stale one was found: %r" % (_dpn_product,),
          "plugins/audit/README.md" in _dpn_scan["paths"]
          and all(_dpn_product.values()))
    check("dpn2 an unreadable document returns a NAMED finding, not the same "
          "empty list a clean one returns - the same rule as the unreadable-"
          "file cases above, and the reason a clean dpn0 means 'looked and "
          "found nothing' rather than 'could not look'",
          M.doc_prose_numbers(["/nonexistent/GUIDE.md"])
              == [("GUIDE.md", 0, "<unreadable: GUIDE.md>")])
    check("dpn3 the shape is defined ONCE - doc_prose_numbers delegates to "
          "_output._prose_number_claim, because a second copy of the pattern "
          "would be exactly the defect both functions exist to catch",
          M.doc_prose_numbers.__doc__ is not None
          and "_output._prose_number_claim" in M.doc_prose_numbers.__doc__
          and not [l for l in open(M.__file__, encoding="utf-8").read().split("\n")
                   if l.startswith("def _prose_number_claim")
                   or l.startswith("def _case_claim")])
    # THE FILE SET THE PROSE SCANS READ: what git LISTS (tracked, plus untracked and
    # not ignored) where git can answer, and the `.gitignore` derivation - saying
    # so - where it cannot. A file written during a task is read before the commit
    # that lands it, which is the point; and the suites are also
    # verified over a `git archive HEAD` export, which has no `.git` to ask. The
    # claim is BUILT, never spelled: this file is itself read by the scan.
    _tg_claim = "The tree carries all %s of them.\n" % (12,)
    _tg_tmp = tempfile.mkdtemp(prefix="audit-deps-tracked-")
    try:
        _tg_repo = os.path.join(_tg_tmp, "repo")
        _tg_export = os.path.join(_tg_tmp, "export")
        for _tg_root in (_tg_repo, _tg_export):
            os.makedirs(os.path.join(_tg_root, "sub"))
            for _tg_name in ("tracked.md", "scratch.md", "gone.md",
                             os.path.join("sub", "inner.md"), ".gitignore"):
                with open(os.path.join(_tg_root, _tg_name), "w",
                          encoding="utf-8") as fh:
                    fh.write("ignored/\n" if _tg_name == ".gitignore"
                             else _tg_claim)
        _harness.git(_tg_repo, "init", "-q")
        _harness.git(_tg_repo, "add", "tracked.md", "gone.md", ".gitignore",
                     os.path.join("sub", "inner.md"))
        # Tracked in the index and deleted on disk: not a document to read.
        os.remove(os.path.join(_tg_repo, "gone.md"))
        _tg_hits = M.doc_prose_numbers(repo_root=_tg_repo)
        _tg_scan = _output_lints.prose_scan_set((".md",), _tg_repo)
        _ex_hits = M.doc_prose_numbers(repo_root=_tg_export)
        _ex_scan = _output_lints.prose_scan_set((".md",), _tg_export)
        _tg_found = sorted(set(h[0] for h in _tg_hits))
        _ex_found = sorted(set(h[0] for h in _ex_hits))
        check("doc_prose_numbers reads the files git lists (tracked, plus untracked "
              "and not ignored) when git can answer, and falls back to the "
              ".gitignore derivation, saying so, in an export with no .git: the "
              "repository reports %r from the basis %r; the export reports %r from "
              "the basis %r"
              % (_tg_found, _tg_scan["basis"], _ex_found, _ex_scan["basis"]),
              _tg_found == ["scratch.md", "sub/inner.md", "tracked.md"]
              and _tg_scan["basis"] == _output_lints.GIT_LISTED_BASIS
              and _ex_found == ["gone.md", "scratch.md", "sub/inner.md", "tracked.md"]
              and ".gitignore derivation" in _ex_scan["basis"]
              and "git could not answer" in _ex_scan["basis"])
        # THE DIRECTION THE CASE ABOVE CANNOT SEE: a directory INSIDE a work tree is
        # not a work tree of its own, and git's answer for it describes the OUTER
        # repository. Taking that answer would read a scratch copy as "nothing in
        # it is tracked" and report a clean scan over files nobody looked at.
        with open(os.path.join(_tg_repo, "sub", ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write("ignored/\n")
        _tg_inner = _output_lints.prose_scan_set((".md",), os.path.join(_tg_repo, "sub"))
        check("dpn8 a directory inside a work tree is not answered with the outer "
              "repository's index: the scan of it falls back to the derivation, "
              "names why, and still reads the document under it: %r %r"
              % (_tg_inner["basis"], _tg_inner["paths"]),
              _tg_inner["basis"].startswith("the .gitignore derivation")
              and "a different directory" in _tg_inner["basis"]
              and _tg_inner["paths"] == ["inner.md"])
    finally:
        _harness.remove_tree(_tg_tmp)
    # POSITIVE CONTROL. dpn0 asserts an empty list, which is also what a scanner
    # that reads nothing returns; dpn1 proves the bytes arrived and this proves
    # the predicate is still wired to them. The fixture is a persistence claim
    # that really shipped, the wrap that carries a basis, and a historical
    # line - so it fails if the scan dies, if the basis stops being read
    # across the wrap, or if history stops being writable.
    _dpn_tmp = tempfile.mkdtemp(prefix="audit-deps-dpn-")
    try:
        _dpn_doc = os.path.join(_dpn_tmp, "FIXTURE.md")
        with open(_dpn_doc, "w", encoding="utf-8") as fh:
            fh.write("`KNOWN_LAYER_DEBT` stayed at 17 and the map did not move.\n"
                     "It stood at 70 that day, and was wrong by the next commit.\n"
                     "all 83 of them (`73042a1` - print it with\n"
                     "`python3 -c \"...\"`); a migrated file still exits 0.\n")
        _dpn_hits = M.doc_prose_numbers([_dpn_doc])
        check("dpn4 POSITIVE CONTROL: the persistence claim's own sentence IS "
              "reported, with its line number, while the historical line and "
              "the wrapped line whose basis lands on the next one are both "
              "left alone. dpn0 is an empty list, and an empty list is also "
              "what a broken scanner returns: %r"
              % (_dpn_hits,),
              _dpn_hits == [("FIXTURE.md", 1, "stayed at 17")])
        # The docs are where the word-spelled count was first found, so the
        # delegation has to carry that spelling too - a `_deps` that saw only
        # digits would be the second grammar dpn3 forbids, arriving as a gap
        # instead of as a `def`. The LAST line is the second direction: a
        # number-word below the table's floor, sitting in the shape that would
        # fire on it, and on a line of its own so that nothing else exempts it.
        # That line is why this case goes red if the table is WIDENED as well as
        # if the word spelling is dropped - and the first draft of it was wrong,
        # because it shared a line with the basis and so could never fire.
        _dpn_word = os.path.join(_dpn_tmp, "WORDS.md")
        with open(_dpn_word, "w", encoding="utf-8") as fh:
            fh.write("`OFF_SCHEMA` records the thirteen cases that have no twin.\n"
                     "It stood at eleven cases that day, and was wrong by Friday.\n"
                     "all fifteen of them (`73042a1` - print it with\n"
                     "`python3 -c \"...\"`); a migrated file still exits 0.\n"
                     "and all three are honest about what a violation does.\n")
        _dpn_word_hits = M.doc_prose_numbers([_dpn_word])
        check("dpn5 a count spelled as a WORD is reported by the DOC scan too, "
              "with its line number, while the historical line, the line whose "
              "basis lands on the next one, and a number-word below the table's "
              "floor are all left alone. The same word-spelled shape was first "
              "found in a comment, and the same claim in a document is the "
              "same defect: %r"
              % (_dpn_word_hits,),
              _dpn_word_hits == [("WORDS.md", 1, "thirteen cases")])
        # The delegation carries the SENTENCE scope too, and a document is
        # where wrapping is worst - every one of these is hard-wrapped, so a
        # tense marker and its number routinely land on different lines. Both
        # directions are in one fixture: line 2's number is excused by a marker
        # that sits on line 1 (the counterfactual this scan reported as a claim
        # before), and line 3's is NOT excused by the marker two clauses earlier
        # on its own line (the stale count that sat unread behind one). A single
        # expected finding is what separates them - a scan reading physical lines
        # reports the first and misses the second, so it can match neither.
        _dpn_wrap = os.path.join(_dpn_tmp, "WRAP.md")
        with open(_dpn_wrap, "w", encoding="utf-8") as fh:
            fh.write("nothing pinned it, so the count was replaced by a "
                     "constant and all\n"
                     "146 cases stayed green after the split.\n"
                     "TWO NAMES, BECAUSE IT ALREADY HAD ITS OWN `check`. 102 of "
                     "the 131 cases\n"
                     "go through a wrapper.\n")
        _dpn_wrap_hits = M.doc_prose_numbers([_dpn_wrap])
        check("dpn6 the document scan reads the sentence across the WRAP, in "
              "both directions - a marker one line up excuses the number under "
              "it, and a marker in an earlier sentence on the number's own line "
              "does not. One finding, and which line it names is the whole "
              "assertion: %r" % (_dpn_wrap_hits,),
              _dpn_wrap_hits == [("WRAP.md", 3, "131 cases")])
        # The RATIO family arrives through the same delegation, and the
        # document half is where it matters most - a `.md` is where a count gets
        # quoted from a command's output and the command then gets edited out.
        # All four lines are one distinction: line 1 quotes a tally and names no
        # command, line 2 names one on the NEXT line (the wrap, whose false
        # positive's repair would be to delete the basis), line 4 carries an
        # article no formatter emits, and line 5 is the English idiom. Naming
        # `_areas.py` in backticks on line 1 is the trap: it names the thing
        # that HOLDS the answer, which is not the command that prints it, and a
        # basis reader loosened to accept any backticked name turns this green.
        _dpn_ratio = os.path.join(_dpn_tmp, "RATIO.md")
        with open(_dpn_ratio, "w", encoding="utf-8") as fh:
            fh.write("`_areas.py --coverage` anchors 13 of 14 sections here.\n"
                     "the run anchors 9 of 12 sections - print the split with\n"
                     "`python3 plugins/audit/scripts/manifest/_areas.py"
                     " --coverage`.\n"
                     "17 of the 18 detail-carrying files print on failure.\n"
                     "this is one of four classes, and the word cannot go.\n")
        _dpn_ratio_hits = M.doc_prose_numbers([_dpn_ratio])
        check("dpn7 a RATIO quoted with no command beside it is reported by the "
              "document scan, with its line number, while the wrapped basis, "
              "the author's own `N of the M <noun>` and `one of N <noun>` are "
              "left alone. One finding, and which line it names is the whole "
              "assertion: %r" % (_dpn_ratio_hits,),
              _dpn_ratio_hits == [("RATIO.md", 1, "13 of 14 sections")])
    finally:
        shutil.rmtree(_dpn_tmp, ignore_errors=True)


def _citation_cases(check):
    """No comment, docstring or document cites the private register."""
    # --- rc: a comment or docstring must state its own constraint, not a private --
    # --- register's id -------------------------------------------------------------
    # register_citation_violations() reads a `#` comment, a docstring and a
    # `check()` message for a fault token anywhere, and a phase token only where
    # it opens a paragraph. The helpers are asserted directly first, on plain
    # text, because a comparison built through the full derived file-walk could
    # not tell "the shape was not recognised" from "the fixture never reached
    # the walk".
    check("rc0 a fault token is found wherever it sits in a comment - two on "
          "one line, since a scan that stopped after the first would call a "
          "line with two citations clean after removing one",
          M._fault_hits("# F1 broke this, and F2000 is the same bug elsewhere")
          == [(2, "F1"), (21, "F2000")])
    check("rc1 ...and a token past the table's own digit width is NOT a fault "
          "id - the shape is bounded, not merely 'F followed by digits'",
          M._fault_hits("# F12345 is five digits wide") == [])
    check("rc2 the ONE in-repo collision is excluded: `tracker-sync.md` names "
          "its own live probes 'live-gate F<n>', which resolves inside that "
          "same document and is not the private register",
          M._fault_hits("see tracker-sync.md -> live-gate F5, which is fast")
          == [])
    check("rc3 ...and that exclusion is NARROW - the same digits cited without "
          "the two-word marker in front are still a finding, so a citation "
          "cannot dodge this by dropping the phrase mid-sentence",
          M._fault_hits("gate F5 alone, no 'live-' in front") == [(5, "F5")])
    check("rc4 a phase token is found ONLY where it opens a paragraph, "
          "immediately followed by a full stop - the 'P42. EXPLANATION' shape "
          "this tree's own retrospectives use",
          M._phase_paragraph_hit("P42. AN EXECUTOR FIXED A SECURITY DEFECT") == "P42"
          and M._phase_paragraph_hit("# P46.5. THE TOTAL IS THE SIZE") == "P46")
    check("rc5 NEGATIVE CONTROL: this plugin's OWN phase-id vocabulary - a bare "
          "`P1`/`P2`/`P3`, or one named mid-sentence with no full stop after it "
          "- is not a paragraph-opening citation and is left alone, which is "
          "the gap the module docstring states rather than hides",
          M._phase_paragraph_hit("phase P1 and P2 both hold priority 3") is None
          and M._phase_paragraph_hit("--phase P1 exits 0") is None
          and M._phase_paragraph_hit("(P46.5)") is None)
    check("rc6 a comment carries a fault token through `_py_comment_citations`, "
          "by LINE - the token this tokenizer sees is the comment's, never a "
          "string literal beside it on the same physical line",
          M._py_comment_citations('x = 1  # F281 explains this default\n'
                                  'y = "F281 as data, not a comment"\n')
          == [(1, "F281")])
    check("rc7 a file that will not tokenize is None, not an empty list - the "
          "caller's cue to NAME it rather than read silence as clean",
          M._py_comment_citations("def broken(:\n    pass\n") is None)
    check("rc8 a docstring carries a fault token, at the docstring's own first "
          "line, whether the citing module, class or function docstring",
          M._py_docstring_citations(
              'def f():\n    """F282 measured the gap this returns."""\n'
              '    return 1\n')
          == [(2, "F282")])
    check("rc9 a docstring paragraph opening a phase citation is found too, on "
          "an indented line inside a multi-line docstring",
          M._py_docstring_citations(
              'def f():\n    """Why this exists.\n\n'
              '    P42. AN EXECUTOR FIXED A DEFECT AND COULD NOT PROVE IT.\n'
              '    """\n    return 1\n')
          == [(2, "P42")])
    check("rc10 unparseable source is None for the docstring reader too",
          M._py_docstring_citations("def broken(:\n    pass\n") is None)
    # THE ONE WRITTEN EXCEPTION, both directions. A case's own leading label may
    # be fault-shaped - `_harness.case_id()` is the same leading token
    # `tools/prove-gates.py` attributes a mutation by - but a citation ANYWHERE
    # else in the same message is still one.
    check("rc11 a check() label that IS a fault-shaped token is exempt - the "
          "case's own identifier, not a citation of the entry behind it",
          M._check_label_citations(
              'def _cases(check):\n'
              '    check("F281 the exempt label case", True)\n')
          == [])
    check("rc12 ...and the SAME token cited later in the SAME message is not "
          "exempt - only the leading position is the label",
          M._check_label_citations(
              'def _cases(check):\n'
              '    check("pr5 this cites F281 mid message", True)\n')
          == [(2, "F281")])
    check("rc13 the `%`-formatted shape is read off its LEFT operand only - the "
          "format arguments are data the case captured, not prose this scan "
          "reads, so a variable NAMED like a fault id is not a false citation",
          M._check_label_citations(
              'def _cases(check):\n'
              '    F281 = 1\n'
              '    check("pr6 formatted label %r" % (F281,), True)\n')
          == [])
    check("rc14 ...and a citation written INTO the formatted literal itself is "
          "still read, because only the ARGUMENTS are exempt, not the message",
          M._check_label_citations(
              'def _cases(check):\n'
              '    check("pr7 this cites F281 and formats %r" % (1,), True)\n')
          == [(2, "F281")])
    # THE HYPHENATED SPELLING, found beside the plain one on the same line - a
    # component letter with a second hyphen, a component letter with none, and
    # no component letter at all are one register, not three.
    check("rc14b the hyphenated spelling is the SAME vocabulary as the plain "
          "one - a component letter with a second hyphen, a component letter "
          "with none, and no component letter at all all reach the same "
          "finding a plain `F<n>` does",
          M._fault_hits("# F5 and F-P-6 and F-B3 and F-7 name one register")
          == [(2, "F5"), (9, "F-P-6"), (19, "F-B3"), (28, "F-7")])
    # THE SUPPRESSION EXCLUSION, structural in both directions - a code the
    # `noqa:` list actually names is ruff's vocabulary, however many codes are
    # listed, and a citation sitting in the SAME comment AFTER that list is
    # outside it and still a finding, so "the line contains noqa" is not the
    # rule this reads.
    check("rc14c a code named in a `noqa:` suppression's own comma-separated "
          "list is ruff's vocabulary, not a citation, however many codes the "
          "list carries - but a citation in the SAME comment AFTER the list "
          "is still one",
          M._fault_hits("# noqa: F401,E402  (F106: the shape this repair "
                        "keeps)")
          == [(20, "F106")])
    # AN ID REACHING A READER THROUGH NEITHER A DOCSTRING NOR A CHECK() MESSAGE
    # - a plain string constant, and a label handed to a differently named
    # assertion helper, invisible to a scan that reads only those two
    # constructs by name.
    check("rc14d an id reaching a reader through neither a docstring nor a "
          "`check()` message is found too - an ordinary string constant, and "
          "a label handed to a helper that is not literally named `check`",
          M._py_other_literal_citations(
              'MESSAGE = "F94 sits in an ordinary string"\n'
              'def _cases(expect):\n'
              '    expect("w1 and F95 reaches a reader through a helper that '
              'is not named check", True)\n')
          == [(1, "F94"), (3, "F95")])
    check("rc14e NEGATIVE CONTROL: a literal the docstring scan or the "
          "check() label scan already claims is not counted a second time "
          "here - a module docstring and an ordinary check() label both stay "
          "silent",
          M._py_other_literal_citations(
              'def f():\n    """F96 documented here."""\n    return 1\n\n\n'
              'def _cases(check):\n'
              '    check("c1 this cites F97 mid message", True)\n')
          == [])
    # THE TRAILING LETTER - the register's own follow-up numbering, fused onto
    # the base number with no separator between them. It is stated once, after
    # the base number, so it applies to every shape that base number reaches
    # through - a case naming today's citations by spelling would be the same
    # gap one layer down, so this asserts the SHAPE: a base number, its
    # optional component letter, and a trailing letter, each independent of
    # the others.
    check("rc14f a trailing letter fused onto the base number reaches the "
          "same finding in EVERY shape the base number itself reaches it in "
          "- plain, a component letter with a second hyphen, a component "
          "letter with none, and no component letter at all",
          M._fault_hits("# F5a and F-P-6c and F-B3d and F-7e name one "
                        "register, including its follow-ups")
          == [(2, "F5a"), (10, "F-P-6c"), (21, "F-B3d"), (31, "F-7e")])
    check("rc14g NEGATIVE CONTROL: the trailing slot holds exactly ONE "
          "letter, never a run of them - an ordinary word that merely STARTS "
          "with the base number is not a follow-up citation, so a rule "
          "widened to swallow a whole trailing run would convict prose the "
          "register never numbered",
          M._fault_hits("a word merely starting with F12abc is not a "
                        "follow-up id, unlike F12 alone")
          == [(65, "F12")])
    # END TO END, on a real derived tree - a `.gitignore` so `prose_scan_set`
    # answers rather than reporting the walk itself broken, one `.py` and one
    # `.md` file each carrying one citation of each kind.
    _rc_tmp = tempfile.mkdtemp(prefix="audit-deps-rc-")
    try:
        with open(os.path.join(_rc_tmp, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        with open(os.path.join(_rc_tmp, "mod.py"), "w", encoding="utf-8") as fh:
            fh.write('"""Module doc.\n\nF11 is why this file reads one line at a '
                      'time.\n"""\n\n\ndef _cases(check):\n'
                      '    check("c1 an ordinary label, no citation", True)\n'
                      '    check("c2 this one cites F12 mid message", True)\n')
        with open(os.path.join(_rc_tmp, "GUIDE.md"), "w", encoding="utf-8") as fh:
            fh.write("A decision made because of F13 stays true today.\n")
        _rc_hits = M.register_citation_violations(_rc_tmp)
        check("rc15 END TO END: the derived walk finds all three - the module "
              "docstring, the mid-message citation and the document, none of "
              "them the exempt label - and finds NOTHING ELSE, so the ordinary "
              "label and the c1 case do not appear: %r" % (_rc_hits,),
              sorted(_rc_hits) == sorted([
                  ("mod.py", 1, "F11"), ("mod.py", 9, "F12"),
                  ("GUIDE.md", 1, "F13")]))
    finally:
        shutil.rmtree(_rc_tmp, ignore_errors=True)

    # THE THREE GAPS TOGETHER, on a second derived tree: the hyphenated
    # spelling beside the plain one, a suppressed linter code excluded while
    # the citation after it on the SAME line is not, and a citation reaching a
    # reader through neither a docstring nor a `check()` message.
    _wide_tmp = tempfile.mkdtemp(prefix="audit-deps-wide-")
    try:
        with open(os.path.join(_wide_tmp, ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        with open(os.path.join(_wide_tmp, "wide.py"), "w",
                  encoding="utf-8") as fh:
            fh.write(
                '# F281 alone, and F-P-6 hyphenated with a component - both '
                'the\n'
                '# same vocabulary, and both a finding.\n'
                'import os  # noqa: F401  (F-B3: kept for callers that '
                'reflect on this module)\n'
                'MESSAGE = "reads like a reason string, and F-7 sits inside '
                'it"\n'
                '\n'
                '\n'
                'def _cases(expect):\n'
                '    expect("w1 F94 handed to a differently named helper", '
                'True)\n')
        _wide_hits = M.register_citation_violations(_wide_tmp)
        check("rc15b THE THREE GAPS TOGETHER: the hyphenated spelling is "
              "found beside the plain one, the suppressed `F401` naming "
              "ruff's own code is NOT a finding while the citation "
              "immediately after it on the SAME line is, and a citation "
              "sitting in an ordinary string - a module constant, a label "
              "handed to a helper that is not named `check` - is found too: "
              "%r" % (_wide_hits,),
              sorted(_wide_hits) == sorted([
                  ("wide.py", 1, "F281"), ("wide.py", 1, "F-P-6"),
                  ("wide.py", 3, "F-B3"), ("wide.py", 4, "F-7"),
                  ("wide.py", 8, "F94")]))
    finally:
        shutil.rmtree(_wide_tmp, ignore_errors=True)

    # THE GATE ITSELF, on the real tree rather than a fixture: rc0-rc14g prove
    # the helpers recognise every shape a citation can take, including a
    # trailing letter fused onto the base number - this is the one case that
    # goes red the day a comment, docstring, `check()` message or document
    # anywhere in this repo points at the private register again instead of
    # stating its own constraint.
    #
    # ONE SCAN OF THE REAL TREE, read three ways: the whole count here, the
    # comment kinds in rc16c, the stylesheet and markup kinds below. Nothing
    # between the three reads writes into the tree - every fixture is a temp
    # directory of its own - so a second and a third scan could only return
    # the first one's answer, at the cost of a whole-tree walk each.
    _rc_real = M.register_citation_violations()
    _rc_left = len(_rc_real)
    check("rc16 THE GATE: the real tree carries no citation of the private "
          "register left to find, in any shape the helpers above recognise - "
          "the count is what the case reads, so a citation coming back is "
          "what turns this red rather than someone happening to grep for it "
          "(still standing: %d)" % (_rc_left,),
          _rc_left == 0)

    # THE WIDENING: one table of comment syntaxes, so a block comment in
    # .mjs, a line comment in .js and a # comment in .sh are each reported with
    # file and line, while the same id inside a string literal (and a shell
    # `$#`) is not a comment and is not reported. The allow half is the case
    # that goes red if the scanner is loosened to read strings.
    _src_tmp = tempfile.mkdtemp(prefix="audit-deps-rc-src-")
    try:
        with open(os.path.join(_src_tmp, ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        _src_files = {
            "a.mjs": "const x = 1;\n/* first\n * cites F901 here\n */\n"
                     "const s = 'F902 in a string';\n",
            "b.js": "var a = 1;\nvar r = /'/; // F903 after a regex\n"
                    "var t = \"// F904 in a string\";\n",
            "c.sh": "echo $# \"F905 # in a string\"\n# F906 a comment\n",
            "d.mjs": "const q = '/* F907 */'; const u = `// F908`;\n",
        }
        for _name, _body in _src_files.items():
            with open(os.path.join(_src_tmp, _name), "w",
                      encoding="utf-8") as fh:
                fh.write(_body)
        _src_hits = sorted(M.register_citation_violations(_src_tmp))
        check("rc16b a register id cited in a .mjs block comment, a .js line "
              "comment and a .sh comment is reported with file and line, and "
              "the same id inside a string literal of those files is not: %r"
              % (_src_hits,),
              _src_hits == [("a.mjs", 3, "F901"), ("b.js", 2, "F903"),
                            ("c.sh", 2, "F906")])
    finally:
        shutil.rmtree(_src_tmp, ignore_errors=True)

    _src_real = [v for v in _rc_real
                 if os.path.splitext(v[0])[1] in M.COMMENT_SYNTAXES]
    check("rc16c over this repository's tree no source kind carries a "
          "register citation in a comment (still standing: %d, in %d files)"
          % (len(_src_real), len(set(v[0] for v in _src_real))),
          _src_real == [])

    # THE REST OF THE KINDS THE TREE SHIPS: a stylesheet has block comments
    # only, YAML and TOML a `#` that opens a comment only after whitespace,
    # HTML a `<!-- -->` block. Each fixture carries the same id OUTSIDE a
    # comment too - a CSS `content` string, a quoted and a plain YAML value, a
    # `#` glued to a URL, a TOML string, page text - and that half is the one
    # that goes red if a row is loosened to read the whole file. The apostrophe
    # inside a plain YAML value is there because a quote that opened a string
    # mid-word would swallow the trailing comment after it.
    _kind_tmp = tempfile.mkdtemp(prefix="audit-deps-rc-kinds-")
    _new_kinds = (".css", ".yml", ".yaml", ".toml", ".html")
    try:
        with open(os.path.join(_kind_tmp, ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        _kind_files = {
            "e.css": ".a{color:red}\n/* first line\n * cites F921 here\n */\n"
                     ".b::after{content:\"F922 in a string\"}\n"
                     ".c::after{content:'/* F923 */'}\n",
            "f.yml": "# F924 a comment\nname: \"F925 # in a quoted value\"\n"
                     "key: F926 plain value\n"
                     "run: echo it's fine  # F927 trailing comment\n"
                     "url: http://x/#F928\n",
            "g.yaml": "on: push\n# F929 the other spelling\n",
            "h.toml": "key = \"F930 # in a string\"\n# F931 a comment\n",
            "i.html": "<p>F932 page data</p>\n<!-- F933 a comment -->\n",
        }
        for _name, _body in _kind_files.items():
            with open(os.path.join(_kind_tmp, _name), "w",
                      encoding="utf-8") as fh:
                fh.write(_body)
        _kind_hits = sorted(M.register_citation_violations(_kind_tmp))
    finally:
        shutil.rmtree(_kind_tmp, ignore_errors=True)
    _kind_real = [v for v in _rc_real
                  if os.path.splitext(v[0])[1] in _new_kinds]
    check("the comment-citation lint reads every source kind the tree "
          "ships through one table - css block comments and yml line comments "
          "included, html and toml decided in the table with a reason - and "
          "the tree carries no register citation in any of them (fixture "
          "hits %r; still standing in the tree: %r; kinds the table lacks: %r)"
          % (_kind_hits, _kind_real,
             [k for k in _new_kinds if k not in M.COMMENT_SYNTAXES]),
          _kind_hits == [("e.css", 3, "F921"), ("f.yml", 1, "F924"),
                         ("f.yml", 4, "F927"), ("g.yaml", 2, "F929"),
                         ("h.toml", 2, "F931"), ("i.html", 2, "F933")]
          and _kind_real == []
          and all(k in M.COMMENT_SYNTAXES for k in _new_kinds)
          and all(str(M.COMMENT_SYNTAXES[k].get("why") or "").strip()
                  for k in M.COMMENT_SYNTAXES))

    # THE SEPARATION ITSELF: `CITATION_SCAN_EXEMPT` is this scan's own table, not
    # `_output.PROSE_SCAN_EXEMPT` reused. A path the NUMBER scan exempts for a
    # reason that has nothing to do with citations - the test file that holds
    # THAT scan's own fixtures - carries no exemption of its own here, so a real
    # citation sitting there is still found rather than swallowed by a borrowed
    # reason.
    _disc_tmp = tempfile.mkdtemp(prefix="audit-deps-rc-disc-")
    try:
        with open(os.path.join(_disc_tmp, ".gitignore"), "w",
                  encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        _disc_dir = os.path.join(_disc_tmp, "tests")
        os.makedirs(_disc_dir)
        with open(os.path.join(_disc_dir, "test__output.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("# F909 a real citation, not this scanner's own fixture\n")
        _disc_hits = M.register_citation_violations(_disc_tmp)
        check("rc17 a path the prose-number scan exempts for ITS OWN reason - "
              "`tests/test__output.py` - carries no row of its own "
              "in `CITATION_SCAN_EXEMPT`, so a real citation placed there is "
              "still found. This is the case that goes red the day the citation "
              "scan is made to read `_output.PROSE_SCAN_EXEMPT` again instead of "
              "its own table: %r" % (_disc_hits,),
              _disc_hits == [("tests/test__output.py", 1,
                              "F909")])
    finally:
        shutil.rmtree(_disc_tmp, ignore_errors=True)

    # THE TABLE ITSELF: every row names a file this tree either KEEPS or
    # DECLARES ignored, and a reason that is not empty, no path repeats, and
    # the three paths this repair turns on are on the sides `rc17` and the
    # docstring above both depend on - the premise checked, not just the
    # shape.
    #
    # `os.path.exists()` ALONE cannot carry that "or DECLARES ignored" half:
    # the generated-report row is right BECAUSE the file is gitignored and
    # genuinely absent until somebody renders one, so a bare existence check
    # fails this case in exactly the checkout the row exists to describe - a
    # fresh clone with no rendered report, which is what a CI runner and a
    # `git archive HEAD` export both are. `_output._ignored_files()` is the
    # question asked of GIT rather than guessed from a missing path: it reads
    # `.gitignore`'s own FILE entries, the same reader `_refs.py` already
    # trusts for "is this committed page a scratch render". A row missing for
    # THAT reason is legitimate; a row missing for no such reason is refused
    # as a typo, which is the case's whole job and the reason it stays narrow
    # rather than excusing every absence. `.gitignore` itself unreadable
    # excuses nothing: a guard that cannot ask fails loud rather than
    # assuming an unexplained absence is fine.
    _cs_rows = M.CITATION_SCAN_EXEMPT
    _cs_bad = [p for p, w in _cs_rows if not w.strip()]
    _cs_missing = [p for p, _w in _cs_rows
                   if not os.path.exists(os.path.join(_output.REPO_ROOT,
                                                       p.replace("/", os.sep)))]
    _cs_declared, _cs_gi_problem = _output_lints._ignored_files(_output.REPO_ROOT)
    if _cs_gi_problem is not None:
        _cs_dead = list(_cs_missing)
        _cs_dead_why = ("git could not be asked whether the missing path(s) "
                         "are declared ignored, so nothing missing is "
                         "excused: %s" % _cs_gi_problem)
    else:
        _cs_dead = [p for p in _cs_missing if p not in _cs_declared]
        _cs_dead_why = ("on disk nor named by `.gitignore` as a FILE - a "
                        "typo, not a generated file the row already accounts "
                        "for")
    check("rc18 every row `CITATION_SCAN_EXEMPT` carries a reason that is not "
          "empty and a path this tree KEEPS or DECLARES ignored; a row "
          "refused here is neither %s: %r. No path repeats, this scan's own "
          "fixture file IS exempt, and the number scan's fixture file is NOT"
          % (_cs_dead_why, _cs_bad + _cs_dead),
          not _cs_bad and not _cs_dead
          and len(_cs_rows) == len(set(p for p, _w in _cs_rows))
          and _output_lints.prose_scan_exemption(
                  "tests/test__deps.py", _cs_rows) is not None
          and _output_lints.prose_scan_exemption(
                  "tests/test__output.py", _cs_rows) is None
          and _output_lints.prose_scan_exemption("CHANGELOG.md", _cs_rows) is not None)
    _ix_citation_cases(check)
    _citation_cli_cases(check)
    _prose_number_cli_cases(check)


def _citation_cli_cases(check):
    """`_deps.py --register-citations`: the register-citation scan as a command,
    so a plan's pre-gate can name it and a writer learns of a citation in
    seconds. Every case runs the entry as a PROCESS, because the exit code is
    the contract a gate reads and a function returning it would not prove the
    entry hands it on."""
    script = os.path.join(_output.LINTS_DIR, "_deps.py")
    tmp = tempfile.mkdtemp(prefix="audit-deps-rccli-")
    try:
        with open(os.path.join(tmp, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("__pycache__/\n")
        with open(os.path.join(tmp, "dirty.py"), "w", encoding="utf-8") as fh:
            fh.write("# F909 a register id where a constraint belongs\nX = 1\n")
        with open(os.path.join(tmp, "clean.py"), "w", encoding="utf-8") as fh:
            fh.write("# states its own constraint and cites nothing\nX = 1\n")

        def run(*args, **kw):
            return subprocess.run(
                [sys.executable, script, "--register-citations", "--root", tmp]
                + list(args), capture_output=True, text=True, timeout=120,
                cwd=kw.get("cwd"))

        dirty = run(os.path.join(tmp, "dirty.py"))
        check("rc19 the command over a file carrying a citation exits 1 and names "
              "the file, the line and the token: exit %r, stdout %r"
              % (dirty.returncode, dirty.stdout),
              dirty.returncode == 1 and "dirty.py:1: F909" in dirty.stdout)
        clean = run(os.path.join(tmp, "clean.py"))
        check("rc20 NEGATIVE CONTROL: the same command over a clean file exits 0 "
              "and names nothing - the case that goes red when the command is "
              "made to fail unconditionally: exit %r, stdout %r"
              % (clean.returncode, clean.stdout),
              clean.returncode == 0 and "F909" not in clean.stdout
              and "dirty.py" not in clean.stdout)
        both = run(os.path.join(tmp, "clean.py"), os.path.join(tmp, "dirty.py"))
        check("rc21 given two paths it reports the one with the citation and "
              "not the other, once: exit %r, stdout %r"
              % (both.returncode, both.stdout),
              both.returncode == 1 and both.stdout.count("F909") == 1
              and "clean.py:" not in both.stdout)
        whole = run()
        check("rc22 with no path it reads the whole tree, so the file given in "
              "no argument is found: exit %r, stdout %r"
              % (whole.returncode, whole.stdout),
              whole.returncode == 1 and "dirty.py:1: F909" in whole.stdout)
        rel = run("clean.py", cwd=tmp)
        check("rc23 a relative path is read against the working directory: "
              "exit %r, stderr %r" % (rel.returncode, rel.stderr),
              rel.returncode == 0)
        stray = run(os.path.join(tmp, "nowhere.py"))
        check("rc24 a path nothing scans exits 2 and says nothing was read - a "
              "filter that narrowed to empty must not read as a clean pass: "
              "exit %r, stdout %r" % (stray.returncode, stray.stdout),
              stray.returncode == 2 and "not scanned" in stray.stdout
              and "nowhere.py" in stray.stdout)
        mixed = run(os.path.join(tmp, "clean.py"), os.path.join(tmp, "nowhere.py"))
        check("rc25 one scanned path beside one that is not exits 0 but still "
              "names the one it did not read: exit %r, stdout %r"
              % (mixed.returncode, mixed.stdout),
              mixed.returncode == 0 and "nowhere.py" in mixed.stdout
              and "not scanned" in mixed.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _prose_number_cli_cases(check):
    """`_deps.py --prose-numbers`: the two number scans as a path-scoped
    command. Run as a PROCESS, because the exit code is what a gate reads. The
    fixtures build their count with `%d`, so this file states none."""
    script = os.path.join(_output.LINTS_DIR, "_deps.py")
    tmp = tempfile.mkdtemp(prefix="audit-deps-pncli-")
    try:
        def put(name, text):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                fh.write(text)

        put(".gitignore", "__pycache__/\n")
        put("dirty.py", "# this suite has %d cases\nX = 1\n" % (7,))
        put("other.py", "# the module has %d cases today\nX = 1\n" % (12,))
        put("clean.py", "# states its constraint and counts nothing\nX = 1\n")
        put("dirty.md", "# Notes\n\nThis suite has %d cases.\n" % (9,))
        put("notes.txt", "kind the scan does not read\n")

        def run(*args):
            return subprocess.run(
                [sys.executable, script, "--prose-numbers", "--root", tmp]
                + list(args), capture_output=True, text=True, timeout=120)

        def at(name):
            return os.path.join(tmp, name)

        dirty = run(at("dirty.py"))
        check("pc1 a named .py with a prose count exits 1 and names the file, "
              "the line and the claim: exit %r, stdout %r"
              % (dirty.returncode, dirty.stdout),
              dirty.returncode == 1 and "dirty.py:1: 7 cases" in dirty.stdout)
        clean = run(at("clean.py"))
        check("pc2 NEGATIVE CONTROL: the same command over a clean file exits 0 "
              "and names nothing - red when the command fails unconditionally: "
              "exit %r, stdout %r" % (clean.returncode, clean.stdout),
              clean.returncode == 0 and "cases" not in clean.stdout
              and "dirty.py" not in clean.stdout)
        # `other.py` and `dirty.md` hold a count each and are named by no case
        # below, so a filter that reports every finding is caught by `pc3`.
        narrow = run(at("clean.py"), at("dirty.py"))
        check("pc3 a finding in a file nobody named does not fail a run naming "
              "another: the clean file beside the one with a count reports that "
              "one, once, and neither other.py nor dirty.md: exit %r, stdout %r"
              % (narrow.returncode, narrow.stdout),
              narrow.returncode == 1 and narrow.stdout.count("7 cases") == 1
              and "other.py" not in narrow.stdout
              and "dirty.md" not in narrow.stdout)
        elsewhere = run(at("clean.py"))
        check("pc4 ...and a run naming only the clean file exits 0 although "
              "other files in the tree carry a count: exit %r, stdout %r"
              % (elsewhere.returncode, elsewhere.stdout),
              elsewhere.returncode == 0 and "other.py" not in elsewhere.stdout)
        stray = run(at("notes.txt"), at("nowhere.py"))
        check("pc5 paths the scan does not read (a kind it ignores, a file that "
              "is not there) exit 2 and each is said aloud, so a filter that "
              "narrowed to nothing does not read as a clean pass: exit %r, "
              "stdout %r" % (stray.returncode, stray.stdout),
              stray.returncode == 2 and "not scanned" in stray.stdout
              and "notes.txt" in stray.stdout and "nowhere.py" in stray.stdout)
        doc = run(at("dirty.md"))
        check("pc6 a named .md with a prose count exits 1 and names it: exit "
              "%r, stdout %r" % (doc.returncode, doc.stdout),
              doc.returncode == 1 and "dirty.md:3: 9 cases" in doc.stdout)
        mixed = run(at("clean.py"), at("nowhere.py"))
        check("pc7 one read path beside one that is not exits 0 and still names "
              "the one it did not read: exit %r, stdout %r"
              % (mixed.returncode, mixed.stdout),
              mixed.returncode == 0 and "nowhere.py" in mixed.stdout
              and "not scanned" in mixed.stdout)
        whole = run()
        check("pc8 with no path it reads the whole tree, .py and .md both: exit "
              "%r, stdout %r" % (whole.returncode, whole.stdout),
              whole.returncode == 1 and "dirty.py:1" in whole.stdout
              and "other.py:1" in whole.stdout and "dirty.md:3" in whole.stdout)
        flag = run("--bogus")
        check("pc9 an unknown flag exits 2 with the usage line: exit %r, stdout "
              "%r" % (flag.returncode, flag.stdout),
              flag.returncode == 2 and "usage:" in flag.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _scan_memo_cases(check):
    """The recorded layer debt and the scan memo: both read the memoised
    default-tree scan, so they share one process and the memo serves the
    second reader instead of a block of its own scanning again."""
    # --- the ONE recorded layer debt, and whether its REASON still holds ----------
    # KNOWN_LAYER_DEBT carries a written justification, and a written justification
    # is the half of an allow-list that rots without anything noticing: `r2` pins
    # the EDGE and would stay green for as long as the edge existed, whatever the
    # comment above it had come to claim. These two recompute the claim instead.
    #
    # The claim: `_panel_state` runtime-loads `render-report` because what it wants
    # is the whole report pipeline ending in files on disk, that pipeline bottoms
    # out at `_report_page`, and `_report_page` is NOT strictly below
    # `_panel_state` - so no module `_panel_state` may import from can hold it.
    # Retiring the entry therefore means moving one of those two, and that is
    # exactly what these cases watch for.
    _ld_static, _ld_runtime, _ld_broken = M._scan_edges()
    _ld_all = _ld_static | _ld_runtime
    _ld_chain = ("_report_html", "_usage_viz", "_usage_markdown", "_report_md",
                 "_report_page")
    _ld_links = [(_ld_chain[i + 1], _ld_chain[i]) for i in range(len(_ld_chain) - 1)]
    _ld_missing = [lk for lk in _ld_links if lk not in _ld_all]
    _ld_layers = [M._layer_of(n) for n in _ld_chain]
    check("ld0 the report document stack is a REAL chain in the scanned tree, not "
          "a picture: every link of %r is an edge (%d links, %d missing: %r) and "
          "its layers rise strictly (%r). Read off %d scanned edges, so an empty "
          "scan cannot pass this"
          % (_ld_chain, len(_ld_links), len(_ld_missing), _ld_missing, _ld_layers,
             len(_ld_all)),
          len(_ld_all) > 0 and not _ld_missing and None not in _ld_layers
          and all(_ld_layers[i] < _ld_layers[i + 1]
                  for i in range(len(_ld_layers) - 1)))

    def _debt_reason_holds(layers):
        """True while no layer under `_panel_state` can hold the report writer.

        The entry's justification, as arithmetic: the deepest module the whole-
        document pipeline needs (`_report_page`) is at or above the module that
        wants it, so there is no legal home below the consumer.
        """
        consumer = M._layer_of("_panel_state", layers)
        deepest = M._layer_of("_report_page", layers)
        if consumer is None or deepest is None:
            return None
        return deepest >= consumer

    _ld_consumer = M._layer_of("_panel_state")
    _ld_deepest = M._layer_of("_report_page")
    check("ld1 the justification written above KNOWN_LAYER_DEBT is still ARITHMETIC "
          "and not history: `_report_page` (layer %r) is not strictly below "
          "`_panel_state` (layer %r), so the report writer has no home this module "
          "may import from and the edge cannot be retired by moving code. If this "
          "goes red the entry has become retirable - rewrite or delete it, do not "
          "re-green this case"
          % (_ld_deepest, _ld_consumer),
          _debt_reason_holds(M.LAYERS) is True)

    # POSITIVE CONTROL for ld1. `ld1` asserts a condition that is true of the tree
    # as it stands, so on its own it cannot distinguish "the reason holds" from
    # "the predicate answers True to everything". This lifts `_panel_state` above
    # the report stack - the FIRST of the two fixes the entry names - and requires
    # the answer to flip. The mutation is asserted to have applied before it is
    # judged, because a table that silently failed to change would make this pass.
    _ld_mut = tuple(tuple(n for n in members if n != "_panel_state")
                    for members in M.LAYERS) + (("_panel_state",),)
    _ld_mut_layer = M._layer_of("_panel_state", _ld_mut)
    check("ld2 POSITIVE CONTROL: the mutation APPLIED - `_panel_state` moved from "
          "layer %r to layer %r and appears exactly once in the mutated table (%d "
          "occurrences), which is what makes ld2b's answer mean anything"
          % (_ld_consumer, _ld_mut_layer,
             sum(1 for ms in _ld_mut for n in ms if n == "_panel_state")),
          _ld_mut_layer is not None and _ld_mut_layer > _ld_consumer
          and sum(1 for ms in _ld_mut for n in ms if n == "_panel_state") == 1)
    check("ld2b ...and with `_panel_state` above `_report_page` the justification "
          "STOPS holding - so ld1 is reading the table rather than answering True "
          "unconditionally, and the entry really would be retirable if anyone made "
          "that move",
          _debt_reason_holds(_ld_mut) is False)

    # The entry is a pair (file, what), and `r2` already pins it against the real
    # violations. What r2 cannot see is WHICH file the reason is written about: a
    # justification naming `_panel_state` while the recorded edge belonged to some
    # other module would be an allow-list entry with a reason for a different
    # thing. Cheap to state, and it is the join between ld1's arithmetic and r2's
    # equality.
    _ld_files = sorted(set(f for f, _w in M.KNOWN_LAYER_DEBT))
    check("ld3 the arithmetic in ld1 is about the file the table actually records: "
          "every debt entry names a `_panel_state` path (%r)"
          % (_ld_files,),
          _ld_files and all(os.path.basename(f) == "_panel_state.py"
                            for f in _ld_files))


    # --- the scan memo: it must be USED, must not LIE, and must not be POISONED ---
    # A scan parses every `.py` under `scripts/` and grows the wrapper map to a
    # fixpoint, and the lints each ask for the whole graph because each judges the
    # whole graph - profiled, one run of this file entered `_scan_edges` 25 times
    # and spent most of its wall clock there recomputing one answer. The memo is
    # what removed that, and these five cases are what keep it honest: a cache is
    # the one optimisation that can be WRONG rather than merely slow.
    _fresh = M._scan_edges_once(_output.SCRIPTS_DIR)
    _cached = M._scan_edges()
    check("mm0 the memo does not LIE: the cached answer is the same answer an "
          "uncached scan of the same tree produces, edge for edge (%d static, "
          "%d runtime, %d broken)"
          % (len(_cached[0]), len(_cached[1]), len(_cached[2])),
          _cached[0] == _fresh[0] and _cached[1] == _fresh[1]
          and _cached[2] == _fresh[2] and len(_cached[0]) > 100)

    _a, _b = M._scan_edges(), M._scan_edges()
    _a[0].add(("poison-importer", "poison-imported"))
    _a[2].append("poison.relname")
    _after = M._scan_edges()
    check("mm1 ...and each caller gets its OWN containers, proven by MUTATING one "
          "and reading another: a shared set would make one lint's `.add()` the "
          "next lint's input, which is the module state the house style bans "
          "(%d edges after the poison against %d before)"
          % (len(_after[0]), len(_b[0])),
          _a[0] is not _b[0] and _after[0] == _b[0]
          and "poison.relname" not in _after[2])

    _calls = []
    _real_once = M._scan_edges_once

    def _counting_once(script_dir=None):
        _calls.append(script_dir)
        return _real_once(script_dir)

    _mem_tmp = tempfile.mkdtemp(prefix="audit-deps-memo-")
    try:
        M._scan_edges_once = _counting_once
        M._EDGES.clear()
        M._scan_edges()
        M._scan_edges()
        M._scan_edges()
        check("mm2 the memo is actually IN USE - three default-tree calls after a "
              "cleared cache reach the real scan exactly ONCE (%d call(s)). Without "
              "this case a memo whose key never matched would pass every other "
              "case here and the speedup would be unattributable" % (len(_calls),),
              len(_calls) == 1)

        os.makedirs(os.path.join(_mem_tmp, "tree"))
        for _n, _src in (("p.py", "import q\n"), ("q.py", "pass\n")):
            with open(os.path.join(_mem_tmp, "tree", _n), "w",
                      encoding="utf-8") as _fh:
                _fh.write(_src)
        _own = M._scan_edges(os.path.join(_mem_tmp, "tree"))
        check("mm3 a caller that hands over its OWN tree is NOT served the cache - "
              "it gets the fixture's single edge, not the real tree's hundreds. "
              "This is the case that fails if the memo ignores `script_dir`, and "
              "every fixture-tree case above silently becomes a claim about "
              "scripts/ instead: %r" % (sorted(_own[0]),),
              sorted(_own[0]) == [("p", "q")])

        _still = M._scan_edges()
        check("mm4 ...and that fixture call did not POISON the cache either: the "
              "default tree still answers with its own edges afterwards (%d), so "
              "the isolation holds in both directions" % (len(_still[0]),),
              _still[0] == _fresh[0])
    finally:
        M._scan_edges_once = _real_once
        M._EDGES.clear()
        shutil.rmtree(_mem_tmp, ignore_errors=True)
    _ix_wrapper_cases(check)


def _config_memo_cases(check):
    """The config-read memo."""
    # --- cm: the config-read memo, the mm rules applied a second time -------------
    # Profiled with cProfile, this suite entered `config_key_reads` dozens of times
    # per run and parsed the same tree to the same answer each time, because
    # `config_read_violations` and `config_divergences` each ask for the whole
    # picture. The five cases mirror mm0-mm4 on purpose: a memo added without them
    # is a speedup nobody can attribute and a staleness nobody can see - and the
    # FIRST version of this memo bypassed whenever a vocabulary was handed over,
    # which is every call `config_read_violations` makes, so it served two calls in
    # fifty-two. cm2 is the case that would have said so.
    _cm_fresh = M._config_key_reads_once(None, None, None)
    _cm_cached = M.config_key_reads()
    check("cm0 the memo does not LIE: the cached answer equals an uncached scan of "
          "the same tree, key for key (%d key(s) read)" % (len(_cm_cached[0]),),
          _cm_cached[0] == _cm_fresh[0] and _cm_cached[1] == _cm_fresh[1]
          and len(_cm_cached[0]) > 0)

    _cm_a, _cm_b = M.config_key_reads(), M.config_key_reads()
    _cm_key = sorted(_cm_a[0])[0]
    _cm_a[0][_cm_key].append(("poison.py", 0, ()))
    _cm_a[1].append(("poison.py", "poison"))
    _cm_after = M.config_key_reads()
    check("cm1 ...and each caller gets its OWN containers, proven by poisoning one "
          "answer and reading the next: a shared list would make one lint's "
          "`.append()` the next lint's input",
          _cm_a[0] is not _cm_b[0]
          and _cm_after[0][_cm_key] == _cm_b[0][_cm_key]
          and _cm_after[1] == _cm_b[1])

    _cm_calls = []
    _cm_real = M._config_key_reads_once

    def _cm_counting(script_dir, hooks_dir, vocabulary):
        _cm_calls.append(script_dir)
        return _cm_real(script_dir, hooks_dir, vocabulary)

    _cm_tmp = tempfile.mkdtemp(prefix="audit-deps-cm-")
    try:
        M._config_key_reads_once = _cm_counting
        M._CONFIG_READS.clear()
        M.config_key_reads()
        M.config_key_reads(None, None, M.config_vocabulary())
        M.config_read_violations()
        check("cm2 the memo is IN USE for every shape the suite and the lints call "
              "over the default tree - no vocabulary, an explicit default "
              "vocabulary, and through `config_read_violations` - and reaches the "
              "real scan exactly ONCE (%d call(s))" % (len(_cm_calls),),
              len(_cm_calls) == 1)

        os.makedirs(os.path.join(_cm_tmp, "tree"))
        with open(os.path.join(_cm_tmp, "tree", "r.py"), "w",
                  encoding="utf-8") as _fh:
            _fh.write("pass\n")
        _cm_own = M.config_key_reads(os.path.join(_cm_tmp, "tree"),
                                     os.path.join(_cm_tmp, "tree"))
        check("cm3 a caller naming its OWN tree is NOT served the cache: it costs a "
              "real scan (%d so far) and answers about that tree, not this one. "
              "This is the case that fails if the memo ignores the directories, "
              "and every fixture-tree case above quietly becomes a claim about "
              "scripts/" % (len(_cm_calls),),
              len(_cm_calls) == 2 and _cm_own[0] != _cm_fresh[0])

        _cm_still = M.config_key_reads()
        check("cm4 ...and the fixture call did not POISON the cache: the default "
              "tree still answers with its own reads afterwards, and without a "
              "new scan (%d)" % (len(_cm_calls),),
              _cm_still[0] == _cm_fresh[0] and len(_cm_calls) == 2)
    finally:
        M._config_key_reads_once = _cm_real
        M._CONFIG_READS.clear()
        shutil.rmtree(_cm_tmp, ignore_errors=True)
    _ix_config_cases(check)


# The two derivations of `meta.ado.types.bug` as they stood before `bug_type`:
# `ck3` scans them as a tree, `ix4` asks `_name_normalisers` about each scope.
_CK3_PAIR = (
    ("_ado_parent.py",
     'def inventory(ado):\n'
     '    types = ado.get("types") or {}\n'
     '    bug_wit = types.get("bug") or "Bug"\n'
     '    return bug_wit\n'),
    ("_ado_conventions.py",
     'DEFAULT_BUG_TYPE = "Bug"\n'
     '\n'
     '\n'
     'def unparented_types(ado):\n'
     '    types = ado.get("types") or {}\n'
     '    named = types.get("bug")\n'
     '    if isinstance(named, str) and named.strip():\n'
     '        return (named.strip(),)\n'
     '    return (DEFAULT_BUG_TYPE,)\n'),
)


def _config_key_cases(check):
    """One config key, one interpretation; the declared table; the merged-block
    accessor."""
    # --- one config key, one interpretation ---------------------------------------
    # THE DEFECT THIS RULE IS NAMED FOR IS RECONSTRUCTED, NOT DESCRIBED. Two
    # helpers derived `meta.ado.types.bug` in two files for a release and
    # disagreed about a PADDED name, so a bug row carried one type while the
    # exemption written to recognise those rows looked for another. A rule that
    # cannot see that case is the wrong rule, so it is a fixture below and not a
    # sentence here.
    _ck_reads, _ck_unreadable = M.config_key_reads()
    _ck_shared = sorted(k for k, v in _ck_reads.items()
                        if len(set(r[0] for r in v)) >= 2)
    check("ck1 the real tree is scanned and the answer is not empty: %d "
          "configuration key paths, %d of them read by two or more files, and "
          "no file the scan could not parse (%r). Every case below asserting an "
          "empty list is worthless without this floor, because a scan that "
          "found nothing reports exactly what a clean tree reports"
          % (len(_ck_reads), len(_ck_shared), _ck_unreadable),
          not _ck_unreadable and len(_ck_shared) > 10
          and "ado.types.bug" in _ck_reads and "usage.ledgerDir" in _ck_reads)
    # `usage.ledgerDir` above is the one key path declared in BOTH schemas - the
    # config file and the manifest's `meta.usage` - and the plan schema requires
    # the two to match. Naming it here is what fails if the vocabulary stops
    # reading one of the two documents.

    _ck_live = M.config_read_violations()
    check("ck2 ...and the real tree carries no divergence that is not declared, "
          "which is what makes this rule shippable instead of an exemption "
          "table written on the day it landed: %r" % (_ck_live,),
          _ck_live == [])

    _ck_dir = _ck_tree(_CK3_PAIR)
    _ck_none = os.path.join(_ck_dir, "no-hooks-here")
    try:
        _ck_div = M.config_divergences(_ck_dir, _ck_none)
        _ck_hits = M.config_read_violations(_ck_dir, _ck_none, ())
        check("ck3 THE DEFECT ITSELF: the two derivations of "
              "`meta.ado.types.bug` as they stood before `bug_type` - one "
              "trimming a padded name, the other taking it as typed - are a "
              "finding that names both files and both answers. The trim in the "
              "second file is on a LATER LINE than the read, so this is also "
              "what fails if `_name_normalisers` stops looking past the "
              "expression: %r" % (_ck_hits,),
              len(_ck_hits) == 1 and _ck_hits[0][0] == "ado.types.bug"
              and "_ado_conventions.py through strip" in _ck_hits[0][1]
              and "_ado_parent.py as typed" in _ck_hits[0][1])
        check("ck4 ...and the judgement under it is those two files disagreeing "
              "about that one key and nothing else - the whole map is compared, "
              "so a rule reporting every key in the fixture fails here rather "
              "than passing on a message that happens to contain the words: %r"
              % (_ck_div,),
              sorted(_ck_div) == ["ado.types.bug"]
              and _ck_div["ado.types.bug"] == {
                  "_ado_conventions.py": frozenset(["strip"]),
                  "_ado_parent.py": frozenset()})
    finally:
        shutil.rmtree(_ck_dir, ignore_errors=True)

    # THE OTHER DIRECTION, and it is the case a review cuts for looking vacuous.
    # ck3 fails if the rule never fires; these fail if it fires unconditionally,
    # which is the second wrong implementation of every rule that adds a
    # conditional and the one the natural case does not cover.
    _ck_agree = _ck_tree((
        ("_ado_parent.py",
         'def bug_type(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    return (types.get("bug") or "Bug").strip()\n'),
        ("_ado_conventions.py",
         'def unparented_types(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    named = types.get("bug")\n'
         '    if isinstance(named, str) and named.strip():\n'
         '        return (named.strip(),)\n'
         '    return ("Bug",)\n')))
    _ck_agree_none = os.path.join(_ck_agree, "no-hooks-here")
    try:
        _ck_seen = M.config_key_reads(_ck_agree, _ck_agree_none)[0]
        check("ck5 TWO READERS ARE NOT A VIOLATION. Both files read "
              "`ado.types.bug` (%r) and both trim it - one on the expression, "
              "one two lines down - so the rule stays quiet. Without this case "
              "a rule that fired on every shared key would pass ck3 and ck4 and "
              "convict the whole tree: %r"
              % (sorted(set(r[0] for r in _ck_seen.get("ado.types.bug", ()))),
                 M.config_read_violations(_ck_agree, _ck_agree_none, ())),
              len(set(r[0] for r in _ck_seen.get("ado.types.bug", ()))) == 2
              and M.config_divergences(_ck_agree, _ck_agree_none) == {}
              and M.config_read_violations(_ck_agree, _ck_agree_none, ()) == [])
    finally:
        shutil.rmtree(_ck_agree, ignore_errors=True)

    # THE MEASURED NARROWING, PINNED. Comparing the DEFAULT each reader supplies
    # was tried over the real tree first and convicted most of the keys two
    # modules share, every hit a validator beside a consumer. This is the
    # fixture that keeps the narrowing from being quietly widened back: two
    # readers, different fallbacks, identical text handling, no finding.
    _ck_defaults = _ck_tree((
        ("_config_rules.py",
         'def check_journal(journal, findings):\n'
         '    if journal.get("dir") is not None:\n'
         '        findings.append("journal.dir")\n'
         '    return findings\n'),
        ("_journal_io.py",
         'def journal_dir(journal):\n'
         '    return journal.get("dir") or "audit-journal"\n')))
    _ck_defaults_none = os.path.join(_ck_defaults, "no-hooks-here")
    try:
        _ck_dseen = M.config_key_reads(_ck_defaults, _ck_defaults_none)[0]
        check("ck6 a validator that grades `journal.dir` and a consumer that "
              "reads it with a fallback are doing different JOBS, not "
              "disagreeing - both files are seen (%r) and neither is convicted, "
              "because a rule that convicts the architecture arrives red: %r"
              % (sorted(set(r[0] for r in _ck_dseen.get("journal.dir", ()))),
                 M.config_read_violations(_ck_defaults, _ck_defaults_none, ())),
              len(set(r[0] for r in _ck_dseen.get("journal.dir", ()))) == 2
              and M.config_read_violations(_ck_defaults, _ck_defaults_none,
                                           ()) == [])
    finally:
        shutil.rmtree(_ck_defaults, ignore_errors=True)

    # THE ANCHOR. `detected["types"]["bug"]` is a BOARD's answer to a probe and
    # not a configured value, and an unanchored scan reads it as
    # `meta.ado.types.bug` and convicts `ado-connect.py`, which reads no
    # configuration on that line at all. It was the first thing this scan
    # reported before the anchor existed, so it is a case rather than a note.
    _ck_anchor = _ck_tree((
        ("ado-connect.py",
         'def report(detected, lines):\n'
         '    lines.append("types.bug -> %r" % (detected["types"]["bug"],))\n'
         '    return lines\n'),
        ("_ado_parent.py",
         'def bug_type(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    return (types.get("bug") or "Bug").strip()\n')))
    _ck_anchor_none = os.path.join(_ck_anchor, "no-hooks-here")
    try:
        _ck_aseen = M.config_key_reads(_ck_anchor, _ck_anchor_none)[0]
        _ck_abug = sorted(set(r[0] for r in _ck_aseen.get("ado.types.bug", ())))
        check("ck7 a path is anchored at a TOP-LEVEL schema property, so a "
              "lookup through a local the schemas never name is not a "
              "configuration read: only the file that reaches the key through "
              "`ado` is recorded (%r), and no key path is attributed to "
              "`ado-connect.py` at all (%r). This is what stops the rule "
              "convicting a file that reads no configuration: %r"
              % (_ck_abug,
                 sorted(k for k, v in _ck_aseen.items()
                        if any(r[0] == "ado-connect.py" for r in v)),
                 M.config_read_violations(_ck_anchor, _ck_anchor_none, ())),
              _ck_abug == ["_ado_parent.py"]
              and not [k for k, v in _ck_aseen.items()
                       if any(r[0] == "ado-connect.py" for r in v)]
              and M.config_read_violations(_ck_anchor, _ck_anchor_none, ()) == [])
    finally:
        shutil.rmtree(_ck_anchor, ignore_errors=True)

    # --- the declared table, in both directions ------------------------------
    # A row is a decision with a reason, and the reason is CHECKED rather than
    # read: it must name the modules it excuses, it must be long enough to be an
    # argument, and its readers must still be exactly the ones that disagree. A row
    # nobody checks reads exactly like a check.
    _ck_rows = _ck_tree((
        ("_ado_parent.py",
         'def inventory(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    return types.get("bug") or "Bug"\n'),
        ("_ado_conventions.py",
         'def unparented_types(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    named = types.get("bug")\n'
         '    if isinstance(named, str) and named.strip():\n'
         '        return (named.strip(),)\n'
         '    return ("Bug",)\n')))
    _ck_rows_none = os.path.join(_ck_rows, "no-hooks-here")
    _CK_GOOD = ("_ado_parent.py and _ado_conventions.py are allowed to differ "
                "here for a reason long enough to be an argument rather than a "
                "label, which is the whole point of measuring it.")
    try:
        _ck_ok = M.config_read_violations(
            _ck_rows, _ck_rows_none,
            (("ado.types.bug", ("_ado_conventions.py", "_ado_parent.py"),
              _CK_GOOD),))
        check("ck8 a declared row silences the divergence it describes, and "
              "only that one: %r" % (_ck_ok,),
              _ck_ok == [])
        _ck_dead = M.config_read_violations(
            _ck_rows, _ck_rows_none,
            (("ado.types.bug", ("_ado_conventions.py", "_ado_parent.py"),
              _CK_GOOD),
             ("journal.dir", ("_config_rules.py", "_journal_io.py"),
              _CK_GOOD.replace("_ado_parent.py and _ado_conventions.py",
                               "_config_rules.py and _journal_io.py"))))
        check("ck9 ...and a row whose readers have come to agree, or which "
              "names a key nothing reads apart any more, is a finding in its "
              "own right - a table that only ever grows stops describing the "
              "system: %r" % (_ck_dead,),
              len(_ck_dead) == 1 and _ck_dead[0][0] == "journal.dir"
              and "delete the row" in _ck_dead[0][1])
        _ck_wrong = M.config_read_violations(
            _ck_rows, _ck_rows_none,
            (("ado.types.bug", ("_ado_parent.py", "_manifest_ado.py"),
              _CK_GOOD.replace("_ado_conventions.py", "_manifest_ado.py")),))
        check("ck10 a row recording readers that are not the ones disagreeing "
              "is a finding: the divergence is real, the excuse is about other "
              "modules, and a new reader therefore cannot slip under an "
              "existing row: %r" % (_ck_wrong,),
              len(_ck_wrong) == 1 and _ck_wrong[0][0] == "ado.types.bug"
              and "_manifest_ado.py" in _ck_wrong[0][1]
              and "_ado_conventions.py" in _ck_wrong[0][1])
        _ck_short = M.config_read_violations(
            _ck_rows, _ck_rows_none,
            (("ado.types.bug", ("_ado_conventions.py", "_ado_parent.py"),
              "validator vs consumer"),))
        check("ck11 a reason too short to be one is refused, so this table "
              "cannot become a column of labels: %r" % (_ck_short,),
              any(k == "ado.types.bug" and "is a label" in p
                  for k, p in _ck_short))
        _ck_silent = M.config_read_violations(
            _ck_rows, _ck_rows_none,
            (("ado.types.bug", ("_ado_conventions.py", "_ado_parent.py"),
              "A reason of ample length that argues at some considerable "
              "breadth about configuration keys in general, while never once "
              "naming either of the modules whose disagreement it excuses."),))
        check("ck12 ...and a reason that never names the modules it excuses is "
              "refused too - a long paragraph about something else is the "
              "shape a copied row takes, and length alone cannot tell the two "
              "apart: %r" % (_ck_silent,),
              any(k == "ado.types.bug" and "different modules" in p
                  for k, p in _ck_silent))
    finally:
        shutil.rmtree(_ck_rows, ignore_errors=True)

    # --- the ways this rule could go quiet without going clean ----------------
    _ck_blind = M.config_read_violations(vocabulary=(frozenset(), frozenset()))
    check("ck13 an empty vocabulary is a FINDING, not a clean tree. A schema "
          "that moved or a `properties` key that was renamed would otherwise "
          "make every configuration read invisible and print what a tree with "
          "no divergence prints: %r" % (_ck_blind,),
          len(_ck_blind) == 1 and _ck_blind[0][0] == "<schema>"
          and "checking nothing" in _ck_blind[0][1])

    _ck_empty = _ck_tree((("quiet.py", "def f():\n    return 1\n"),))
    _ck_broken = _ck_tree((
        ("_ado_parent.py",
         'def bug_type(ado):\n'
         '    types = ado.get("types") or {}\n'
         '    return (types.get("bug") or "Bug").strip()\n'),
        ("torn.py", "def f(:\n")))
    try:
        _ck_nothing = M.config_read_violations(
            _ck_empty, os.path.join(_ck_empty, "no-hooks-here"), ())
        check("ck14 a tree this rule finds no configuration read in is reported "
              "as blind rather than as clean: %r" % (_ck_nothing,),
              len(_ck_nothing) == 1 and _ck_nothing[0][0] == "<tree>"
              and "blind, not clean" in _ck_nothing[0][1])
        _ck_torn = M.config_read_violations(
            _ck_broken, os.path.join(_ck_broken, "no-hooks-here"), ())
        check("ck15 ...and a file that will not parse is NAMED rather than "
              "dropped from the scan, because a module nothing could read is "
              "not a module with no configuration reads in it: %r" % (_ck_torn,),
              [k for k, _p in _ck_torn] == ["torn.py"]
              and "will not parse" in _ck_torn[0][1])
    finally:
        shutil.rmtree(_ck_empty, ignore_errors=True)
        shutil.rmtree(_ck_broken, ignore_errors=True)

    # THE LIVE ROW'S PREMISE, checked rather than read. ck2 pins that the table
    # covers the tree; this asks whether the row's own claim still holds - the
    # divergence it excuses must still be exactly the pair it records, and the
    # key must still be one the schemas declare. `ld1` asks the same of
    # `KNOWN_LAYER_DEBT`, and for the same reason: a written justification is
    # the half of an allow-list that rots with nothing noticing.
    _ck_real_div = M.config_divergences()
    _ck_orphan = sorted(k for k, _r, _w in M.KNOWN_CONFIG_MIRRORS
                        if k not in _ck_real_div)
    _ck_pairs = sorted((k, tuple(sorted(r))) for k, r, _w in M.KNOWN_CONFIG_MIRRORS)
    _ck_actual = sorted((k, tuple(sorted(v))) for k, v in _ck_real_div.items())
    check("ck16 every row of KNOWN_CONFIG_MIRRORS still describes a real "
          "divergence between exactly the modules it records, and the tree "
          "carries no divergence no row describes - so the table may only "
          "shrink, and it shrinks by being deleted rather than by going quiet. "
          "declared=%r actual=%r orphaned=%r"
          % (_ck_pairs, _ck_actual, _ck_orphan),
          not _ck_orphan and _ck_pairs == _ck_actual
          and all(isinstance(w, str) and len(w) >= M._MIN_MIRROR_REASON
                  for _k, _r, w in M.KNOWN_CONFIG_MIRRORS))

    # THE CI WORD TRIMS THE RUN ID AND NOTHING ELSE. The status line's word for a
    # phase's recorded CI run (`_status_facts.ci_word`) prints `ci.runId`, and a
    # run id of spaces must read as no run id there, so it is the one reader that
    # trims it - declared in `KNOWN_CONFIG_MIRRORS` with the reason. `ci.basis` is
    # not: nobody else trims it and neither does this word as far as the walk
    # reads. This asks the tree itself, so no row can make the second half quiet:
    # the word's module is credited with both reads, the run id is the only key
    # under `ci.` the tree reads apart, and the modules that read it apart are
    # the ones the row names - the word's module among them, through `strip`.
    _ck_ci_reads = M.config_key_reads()[0]
    _ck_ci_status = dict(
        (k, sorted(set(n for r, _l, ns in _ck_ci_reads.get(k, ())
                       if r == "status/_status_facts.py" for n in ns)))
        for k in ("ci.basis", "ci.runId"))
    _ck_ci_credited = all(
        any(r == "status/_status_facts.py" for r, _l, _n in _ck_ci_reads.get(k, ()))
        for k in ("ci.basis", "ci.runId"))
    _ck_ci_divergent = sorted(k for k in _ck_real_div if k.startswith("ci."))
    _ck_ci_declared = sorted(k for k, _r, _w in M.KNOWN_CONFIG_MIRRORS
                             if k.startswith("ci."))
    check("ck16b the status word for a phase's recorded CI run is the one reader "
          "that trims `ci.runId`, a row declares it, and `ci.basis` is no "
          "divergence the tree carries: credited=%r normalisers=%r "
          "divergent=%r declared=%r"
          % (_ck_ci_credited, _ck_ci_status, _ck_ci_divergent, _ck_ci_declared),
          _ck_ci_credited
          and _ck_ci_status["ci.basis"] == []
          and _ck_ci_status["ci.runId"] == ["strip"]
          and _ck_ci_divergent == ["ci.runId"]
          and _ck_ci_declared == ["ci.runId"]
          and "status/_status_facts.py" in _ck_real_div["ci.runId"]
          and "strip" in _ck_real_div["ci.runId"]["status/_status_facts.py"]
          and all(not v for rel, v in _ck_real_div["ci.runId"].items()
                  if rel != "status/_status_facts.py"))

    # --- the merged-block accessor --------------------------------------------
    # THE READER THIS RULE COULD NOT SEE. The panel's Usage payload takes its
    # `usage` block from `usage_cfg(config)`, which leaves no key on the line for
    # the walk to anchor at - so `panel/_panel_usage.py` was absent from the
    # reader list of every key it read off that block. The key that exposed it,
    # served as typed while a flag beside it was decided on the trimmed copy, is
    # no longer served at all; `usage.bands` is still read off the same block
    # and nowhere else in the panel, so it carries the same question. ck17 is the
    # REAL-TREE floor for the widening: every fixture below still passes with
    # the accessor branch deleted, because a fixture proves the shape and not
    # that this tree is still built out of it.
    _ck_bands = sorted(set(r[0] for r in
                           M.config_key_reads()[0].get("usage.bands", ())))
    check("ck17 the panel is among the modules the scan credits with reading "
          "`usage.bands`, which it only can be if a block arriving through "
          "`<root>_cfg(...)` anchors the reads taken off it: %r"
          % (_ck_bands,),
          "panel/_panel_usage.py" in _ck_bands)

    _ck_block = _ck_tree((
        ("_panel_usage.py",
         'def usage_state(project, cfg_mod, config):\n'
         '    ucfg = cfg_mod.usage_cfg(config)\n'
         '    return {"pricingAsOf": ucfg.get("pricingAsOf")}\n'),
        ("_panel_paths.py",
         'def declared_as_of(usage):\n'
         '    return bool((usage.get("pricingAsOf") or "").strip())\n')))
    _ck_block_none = os.path.join(_ck_block, "no-hooks-here")
    try:
        _ck_bhits = M.config_read_violations(_ck_block, _ck_block_none, ())
        check("ck18 THE MERGED-BLOCK BUG ITSELF: one reader takes the block from "
              "`usage_cfg(config)` and serves the value as typed, the other "
              "reaches the same key through the config it was named for and "
              "trims it - and that is now a finding naming both files and both "
              "answers. The call is spelled through a module alias, which is "
              "how this tree reaches the accessor: %r" % (_ck_bhits,),
              len(_ck_bhits) == 1 and _ck_bhits[0][0] == "usage.pricingAsOf"
              and "_panel_usage.py as typed" in _ck_bhits[0][1]
              and "_panel_paths.py through strip" in _ck_bhits[0][1])
        check("ck19 ...and the accessor's own module is credited with the key, "
              "not merely convicted through it - the read has a PATH, which is "
              "what a later reader of `config_key_reads` is served: %r"
              % (M.config_key_reads(_ck_block, _ck_block_none)[0],),
              sorted(set(r[0] for r in M.config_key_reads(
                  _ck_block, _ck_block_none)[0]["usage.pricingAsOf"]))
              == ["_panel_paths.py", "_panel_usage.py"])
    finally:
        shutil.rmtree(_ck_block, ignore_errors=True)

    # THE SECOND DIRECTION, and the one a review cuts. ck18 fails if the accessor
    # is never followed; this fails if following it convicts every reader that
    # uses one - the shape where a widened rule arrives red and buys an exemption
    # on the day it lands. Same pair, same accessor, the trim moved onto a local
    # two lines below the read, which is where the repair actually put it.
    _ck_bagree = _ck_tree((
        ("_panel_usage.py",
         'def usage_state(project, cfg_mod, config):\n'
         '    ucfg = cfg_mod.usage_cfg(config)\n'
         '    raw = ucfg.get("pricingAsOf")\n'
         '    return {"pricingAsOf": raw.strip() if isinstance(raw, str)'
         ' else None}\n'),
        ("_panel_paths.py",
         'def declared_as_of(usage):\n'
         '    return bool((usage.get("pricingAsOf") or "").strip())\n')))
    _ck_bagree_none = os.path.join(_ck_bagree, "no-hooks-here")
    try:
        _ck_bseen = M.config_key_reads(_ck_bagree, _ck_bagree_none)[0]
        check("ck20 the repaired pair is SEEN and stays quiet: both files are "
              "credited with `usage.pricingAsOf` (%r) and both are recorded as "
              "trimming it, so the widening reports the disagreement and not "
              "the accessor: %r"
              % (sorted(set(r[0] for r in
                            _ck_bseen.get("usage.pricingAsOf", ()))),
                 M.config_read_violations(_ck_bagree, _ck_bagree_none, ())),
              len(set(r[0] for r in _ck_bseen.get("usage.pricingAsOf", ()))) == 2
              and M.config_divergences(_ck_bagree, _ck_bagree_none) == {}
              and M.config_read_violations(_ck_bagree, _ck_bagree_none,
                                           ()) == [])
    finally:
        shutil.rmtree(_ck_bagree, ignore_errors=True)

    # THE NAME IS THE ATTRIBUTION, so the suffix alone cannot be the rule - the
    # prefix has to be a TOP-LEVEL property, and `ck7`'s failure is what happens
    # when an anchor admits anything. `_panel_cfg` is the harmless spelling (the
    # real one, in `render-report.py`): its prefix is nowhere in the vocabulary,
    # so a read off it is dropped either way. `pricing_cfg` is the spelling that
    # can actually slip through, because `pricing` IS a property name - just a
    # NESTED one - so dropping the top-level test invents the key path
    # `pricing.currency`, which no schema anchors, in a file that configures
    # nothing on that line. Both are in one fixture because the property asserted
    # is about the file, not about either name.
    _ck_named = _ck_tree((
        ("render-report.py",
         'def context(project, panel):\n'
         '    ui = panel._panel_cfg(project)\n'
         '    pricing = panel.pricing_cfg(project)\n'
         '    return (ui.get("theme"), pricing.get("currency"))\n'),
        ("_usage_load.py",
         'def rates(usage):\n'
         '    return (usage.get("currency") or "USD").strip()\n')))
    _ck_named_none = os.path.join(_ck_named, "no-hooks-here")
    try:
        _ck_nseen = M.config_key_reads(_ck_named, _ck_named_none)[0]
        _ck_norphan = sorted(k for k, v in _ck_nseen.items()
                             if any(r[0] == "render-report.py" for r in v))
        check("ck21 a `<name>_cfg` helper whose prefix is not a TOP-LEVEL "
              "schema property is no anchor: `usage.currency` is credited only "
              "to the file that reaches it through the block's own name (%r) "
              "and no key path is attributed to `render-report.py` at all "
              "(%r) - not `pricing.currency`, which is the path an accessor "
              "test that took any property name would invent: %r"
              % (sorted(set(r[0] for r in _ck_nseen.get("usage.currency", ()))),
                 _ck_norphan,
                 M.config_read_violations(_ck_named, _ck_named_none, ())),
              sorted(set(r[0] for r in _ck_nseen.get("usage.currency", ())))
              == ["_usage_load.py"]
              and _ck_norphan == []
              and M.config_read_violations(_ck_named, _ck_named_none, ()) == [])
    finally:
        shutil.rmtree(_ck_named, ignore_errors=True)


def _dict_key_cases(check):
    """One dict, one set of keys."""
    # --- one dict, one set of keys ------------------------------------------------
    # THE DEFECT IS RECONSTRUCTED, NOT DESCRIBED, for `ck3`'s reason word for
    # word. `_evidence_io.row_for` read `result.get("countsBasis")` while nothing
    # in the tree wrote that key, so every evidence row ever recorded carried
    # `None` in the one field built to explain a count that has three answers,
    # and the panel fell back to a hardcoded string. It was found by hand. A rule
    # that cannot see that case is the wrong rule, so it is a fixture below and
    # not a sentence here - and `dk3` is that fixture, spelled in the two-module
    # shape the real one had.
    _dk_live = M.dict_key_contracts()
    check("dk1 the real tree is scanned and the answer is not empty: %d "
          "producers, %d key reads traced to one, the parameter fixpoint "
          "settled (%s), and no file the scan could not parse (%r). Every case "
          "below asserting an empty list is worthless without this floor, "
          "because a scan that found nothing reports exactly what a clean tree "
          "reports - and `run_gate`/`countsBasis` is named because it is the "
          "producer and the key the whole rule exists for"
          % (len(_dk_live["producers"]), _dk_live["reads"],
             _dk_live["settled"], _dk_live["unreadable"]),
          _dk_live["settled"] and not _dk_live["unreadable"]
          and len(_dk_live["producers"]) > 100 and _dk_live["reads"] > 400
          and "countsBasis" in (_dk_live["producers"].get(
              ("run-test-gate", "run_gate")) or frozenset()))

    check("dk2 the edge is COUNTED rather than swallowed: a producer whose "
          "returns cannot be listed, and a parameter no call site could be "
          "resolved for, are named in `opaque` and `unjudged` instead of being "
          "dropped from the scan - a walk that quietly narrowed while its claim "
          "stayed the same is the failure this whole module is about. "
          "opaque=%d unjudged=%d, each row carrying a reason"
          % (len(_dk_live["opaque"]), len(_dk_live["unjudged"])),
          len(_dk_live["opaque"]) > 10 and len(_dk_live["unjudged"]) > 10
          and all(len(why) > 40 for _s, why in _dk_live["opaque"])
          and all(len(why) > 40 for _s, why in _dk_live["unjudged"]))

    # ASKED OF THE MODULE'S OWN DOOR rather than rebuilt off `_dk_live`, because
    # the two halves of `dict_key_violations()` a caller trips over first - the
    # unreadable file and the blind tree - are added by that function and by no
    # other, so a case reading the picture alone would leave them unasserted on
    # the real tree.
    _dk_verdict = M.dict_key_violations()
    check("dk2b ...and the real tree reads no dict key that nothing writes, "
          "which is what makes this rule shippable rather than an exemption "
          "table written on the day it landed: %r" % (_dk_verdict,),
          _dk_verdict == [])

    def _dk_scan(files):
        """The whole contract picture for a `scripts/`-shaped fixture.

        The picture rather than its `findings` alone, because half these cases
        are about what the scan DECLINED to judge, and a helper handing back
        only the verdict would put `opaque` and `unjudged` out of reach of the
        cases written to keep them honest.
        """
        root = _ck_tree(files)
        try:
            return M.dict_key_contracts(
                root, os.path.join(root, "no-hooks-here"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    _dk_broken = _dk_scan((
        ("producer.py",
         'def run_gate():\n'
         '    return {"status": "passed", "ranTotal": 3}\n'),
        ("consumer.py",
         'import producer\n'
         '\n'
         '\n'
         'def row(result):\n'
         '    return (result.get("status"), result.get("countsBasis"))\n'
         '\n'
         '\n'
         'def main():\n'
         '    return row(producer.run_gate())\n')))
    check("dk3 THE DEFECT ITSELF: a producer in one module, a reader in "
          "another, and a key the reader asks for that the producer never "
          "writes. The finding names the file and the LINE of the read, the "
          "key, and the keys the value does carry - which is the basis a "
          "reader needs to tell a typo from a producer that stopped writing "
          "the field: %r" % (_dk_broken["findings"],),
          len(_dk_broken["findings"]) == 1
          and _dk_broken["findings"][0][0] == "consumer.py:5"
          and "'countsBasis'" in _dk_broken["findings"][0][1]
          and "ranTotal, status" in _dk_broken["findings"][0][1])

    # THE OTHER DIRECTION, and it is the case a review cuts for looking vacuous.
    # dk3 fails if the rule never fires; this fails if it fires unconditionally,
    # which is the second wrong implementation of every rule that adds a
    # comparison and the one the natural case does not cover.
    _dk_whole = _dk_scan((
        ("producer.py",
         'def run_gate():\n'
         '    return {"status": "passed", "countsBasis": "counted"}\n'),
        ("consumer.py",
         'import producer\n'
         '\n'
         '\n'
         'def row(result):\n'
         '    return (result.get("status"), result.get("countsBasis"))\n'
         '\n'
         '\n'
         'def main():\n'
         '    return row(producer.run_gate())\n')))
    check("dk4 ...and the same pair with the key WRITTEN is silent, over a "
          "fixture whose reads were traced rather than missed (%d of them): %r"
          % (_dk_whole["reads"], _dk_whole["findings"]),
          _dk_whole["findings"] == [] and _dk_whole["reads"] == 2)

    _dk_widened = _dk_scan((
        ("producer.py",
         'def gate():\n'
         '    return {"status": "passed"}\n'),
        ("caller.py",
         'import producer\n'
         '\n'
         '\n'
         'def main():\n'
         '    res = producer.gate()\n'
         '    res["gateSource"] = "phase"\n'
         '    return (res.get("gateSource"), res.get("subject"))\n')))
    check("dk5 a subscript assignment with a literal key WIDENS the set rather "
          "than ending the follow - `gateSource` is written on the line above "
          "and is clean, `subject` is not written anywhere and is the one "
          "finding. Refusing to follow the augmentation would lose the whole "
          "recording chain, which is how the real producer reaches the "
          "recorder: %r" % (_dk_widened["findings"],),
          len(_dk_widened["findings"]) == 1
          and "'subject'" in _dk_widened["findings"][0][1]
          and "gateSource" in _dk_widened["findings"][0][1])

    _dk_unpacked = _dk_scan((
        ("mod.py",
         'def _deref(node):\n'
         '    return node, ()\n'
         '\n'
         '\n'
         'def entry(node):\n'
         '    target, _rest = _deref(node)\n'
         '    target = target if isinstance(target, dict) else {}\n'
         '    return {"description": target.get("description") or ""}\n'),))
    check("dk6 a name bound by a TUPLE UNPACK is UNKNOWN, not invisible. This "
          "is the scan's one false positive, kept as a case: `_help._entry` "
          "takes `target` off `_deref` through a two-name unpack and then "
          "guards it with `x if isinstance(x, dict) else {}`, and reading the "
          "guard as the name's only binding convicts a file that is correct: "
          "%r" % (_dk_unpacked["findings"],),
          _dk_unpacked["findings"] == [])

    _dk_adhoc = _dk_scan((
        ("caller.py",
         'import reader\n'
         '\n'
         '\n'
         'def main():\n'
         '    return reader.grade({"kind": "skill"})\n'),
        ("reader.py",
         'def grade(decl):\n'
         '    return {"kind": decl.get("kind"), "ok": decl.get("enabled")}\n')))
    check("dk7 a dict literal at a CALL SITE does not define the callee's "
          "contract - one caller's ad-hoc payload is not a declared shape, and "
          "admitting those convicted `_panel_write` and `_status_facts` by the "
          "handful the first time this ran. The slot is NAMED as unchecked "
          "rather than passed over: %r / %r"
          % (_dk_adhoc["findings"], _dk_adhoc["unjudged"]),
          _dk_adhoc["findings"] == []
          and [s for s, _w in _dk_adhoc["unjudged"]] == ["reader.py.grade(decl)"]
          and "'enabled'" in _dk_adhoc["unjudged"][0][1]
          and "no call site supplied a value" in _dk_adhoc["unjudged"][0][1])

    _dk_mutated = _dk_scan((
        ("producer.py",
         'def gate():\n'
         '    return {"status": "passed"}\n'),
        ("stamper.py",
         'def stamp(row):\n'
         '    row["stampedAt"] = "now"\n'
         '    return row\n'),
        ("caller.py",
         'import producer\n'
         'import stamper\n'
         '\n'
         '\n'
         'def main():\n'
         '    res = producer.gate()\n'
         '    stamper.stamp(res)\n'
         '    return res.get("stampedAt")\n')))
    check("dk8 a callee that WRITES INTO the dict it was handed makes the "
          "caller's name unknown, so `stampedAt` is not a finding. Without "
          "reading the callee this rule would convict every builder that hands "
          "its row to a helper, which is the over-firing that gets a lint "
          "routed around: %r" % (_dk_mutated["findings"],),
          _dk_mutated["findings"] == [])

    _dk_guarded = _dk_scan((
        ("producer.py",
         'def gate():\n'
         '    return {"status": "passed"}\n'),
        ("reader.py",
         'import producer\n'
         '\n'
         '\n'
         'def row(result):\n'
         '    result = result if isinstance(result, dict) else {}\n'
         '    return {"why": result.get("countsBasis")}\n'
         '\n'
         '\n'
         'def main():\n'
         '    return row(producer.gate())\n')))
    check("dk9 the house guard `x = x if isinstance(x, dict) else {}` keeps "
          "what the parameter already carried, so the read behind it is still "
          "checked. TWO rules meet here: a self-normalisation contributes no "
          "key, and `isinstance` is a BUILTIN, which never writes into a dict "
          "it is handed - trusting neither makes the scan blind to exactly the "
          "read it exists for, since this is how the tree opens a defensive "
          "function: %r" % (_dk_guarded["findings"],),
          len(_dk_guarded["findings"]) == 1
          and "'countsBasis'" in _dk_guarded["findings"][0][1])

    _dk_mixed = _dk_scan((
        ("mod.py",
         'def maybe(flag):\n'
         '    if flag:\n'
         '        return {"a": 1}\n'
         '    return None\n'
         '\n'
         '\n'
         'def read_it(flag):\n'
         '    return maybe(flag).get("b")\n'),))
    check("dk10 a function returning a dict on one path and something else on "
          "another is NOT a producer, and it is named in `opaque` rather than "
          "dropped: its readers are unchecked and the report says so, which is "
          "the difference between a stop and a silence: %r / %r"
          % (_dk_mixed["findings"], _dk_mixed["opaque"]),
          _dk_mixed["findings"] == []
          and [s for s, _w in _dk_mixed["opaque"]] == ["mod.maybe"]
          and "some paths" in _dk_mixed["opaque"][0][1])

    _dk_spread = _dk_scan((
        ("mod.py",
         'def merged(other):\n'
         '    return {"a": 1, **other}\n'
         '\n'
         '\n'
         'def read_it(other):\n'
         '    return merged(other).get("zzz")\n'),))
    check("dk11 ...and the same for a dict literal whose keys are not all "
          "there to be listed: `{**other}` carries keys from somewhere this "
          "cannot see, so a partial set read as complete would be a finding "
          "invented out of a shape nobody wrote: %r / %r"
          % (_dk_spread["findings"], _dk_spread["opaque"]),
          _dk_spread["findings"] == []
          and [s for s, _w in _dk_spread["opaque"]] == ["mod.merged"]
          and "cannot be listed" in _dk_spread["opaque"][0][1])

    _dk_chained = _dk_scan((
        ("mod.py",
         'def gate():\n'
         '    return {"status": "passed"}\n'
         '\n'
         '\n'
         'def read_it():\n'
         '    return gate()["nope"]\n'),))
    check("dk12 a key read straight off the call, with no local in between, is "
          "the same finding - and it is the arm that has no name to follow, so "
          "a rule built only on bindings would pass over it: %r"
          % (_dk_chained["findings"],),
          len(_dk_chained["findings"]) == 1
          and "'nope'" in _dk_chained["findings"][0][1]
          and _dk_chained["findings"][0][0] == "mod.py:6")

    _dk_quiet = _ck_tree((("quiet.py", "def f():\n    return 1\n"),))
    _dk_torn = _ck_tree((
        ("producer.py", 'def gate():\n    return {"a": 1}\n'),
        ("reader.py", 'import producer\n\n\ndef f():\n'
                      '    return producer.gate().get("a")\n'),
        ("torn.py", "def f(:\n")))
    try:
        _dk_blind = M.dict_key_violations(
            _dk_quiet, os.path.join(_dk_quiet, "no-hooks-here"))
        check("dk13 a tree this rule traces no key read in is reported as "
              "BLIND rather than as clean - the same distinction "
              "`config_read_violations` draws, and the one that decides whether "
              "an empty list means anything: %r" % (_dk_blind,),
              len(_dk_blind) == 1 and _dk_blind[0][0] == "<tree>"
              and "blind, not clean" in _dk_blind[0][1])
        _dk_unreadable = M.dict_key_violations(
            _dk_torn, os.path.join(_dk_torn, "no-hooks-here"))
        check("dk14 ...and a file that will not parse is NAMED rather than "
              "dropped from the scan, because a module nothing could read is "
              "not a module with no dicts in it: %r" % (_dk_unreadable,),
              [k for k, _p in _dk_unreadable] == ["torn.py"]
              and "will not parse" in _dk_unreadable[0][1])
    finally:
        shutil.rmtree(_dk_quiet, ignore_errors=True)
        shutil.rmtree(_dk_torn, ignore_errors=True)
    _ix_dict_cases(check)


def _writer_cases(check):
    """One JSON encoding, and one way to replace a state file."""
    # --- one JSON encoding ----------------------------------------------------
    # `je*`. The plugin used to take the escaping as an argument, so two writers
    # produced two byte shapes for one document and a title carrying a dash came
    # back re-spelled whenever they alternated. The rule that keeps that from
    # returning is this lint, and the cases below are what keep the lint honest.
    _je_nohooks = lambda root: os.path.join(root, "no-hooks-here")  # noqa: E731

    def _je_dumps_outside_writer():
        """Every `json.dump`/`json.dumps` in the REAL product tree that carries an
        escaping and is NOT inside the plugin's writer. This is the allow corpus
        `je5` needs a floor under: without it, "the widened lint would convict
        them" is a claim about a set that might be empty."""
        found = []
        for _rel, _path in list(_output.lint_py_files(_output.SCRIPTS_DIR)) \
                + list(_output.lint_py_files(_output.HOOKS_DIR)):
            try:
                with open(_path, "r", encoding="utf-8") as _fh:
                    _tree = ast.parse(_fh.read(), filename=_rel)
            except (OSError, SyntaxError):
                continue
            _inside = set()
            for _fn in ast.walk(_tree):
                if isinstance(_fn, ast.FunctionDef) \
                        and _fn.name in (M.JSON_CHOOSING_NAME,) + M.JSON_WRITER_NAMES:
                    for _sub in ast.walk(_fn):
                        _inside.add(id(_sub))
            for _node in ast.walk(_tree):
                if not isinstance(_node, ast.Call) or id(_node) in _inside:
                    continue
                if M._called_name(_node) not in ("dump", "dumps"):
                    continue
                if any(k.arg == "ensure_ascii" for k in _node.keywords):
                    found.append("%s:%d" % (_rel, _node.lineno))
        return found

    _je_real = M.json_encoding_violations()
    check("je1 the real tree decides the escaping in ONE place: %r" % (_je_real,),
          _je_real == [])

    _je_allowed = _je_dumps_outside_writer()
    check("je5 ...and it stays quiet over the dump sites that are NOT the "
          "manifest writer - the journal's canonical row and the hook that "
          "appends to it. Those spell an escaping because the string is a "
          "sha256 INPUT chaining one row to the next, not a document anybody "
          "diffs, so a lint widened to read every `json.dump` carrying the "
          "keyword would convict honest code and be routed around. The corpus "
          "is counted rather than assumed - an allow case over an empty set "
          "proves nothing: %r" % (_je_allowed,),
          len(_je_allowed) > 1 and _je_real == [])

    _je_caller = _ck_tree((
        ("writer.py",
         "import json\n\n\n"
         "def json_document(obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent, ensure_ascii=False)\n\n\n"
         "def atomic_write_json(path, obj, indent=2):\n"
         "    return json_document(obj, indent)\n"),
        ("caller.py",
         "import writer\n\n\n"
         "def save(path, obj):\n"
         "    writer.atomic_write_json(path, obj, ensure_ascii=True)\n")))
    _je_kwargs = _ck_tree((
        ("writer.py",
         "import json\n\n\n"
         "def json_document(obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent, ensure_ascii=False)\n\n\n"
         "def atomic_write_json(path, obj, **kw):\n"
         "    return json_document(obj, 2)\n"),))
    _je_unspelled = _ck_tree((
        ("writer.py",
         "import json\n\n\n"
         "def json_document(obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent)\n\n\n"
         "def atomic_write_json(path, obj, indent=2):\n"
         "    return json_document(obj, indent)\n"),))
    _je_second = _ck_tree((
        ("writer.py",
         "import json\n\n\n"
         "def json_document(obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent, ensure_ascii=False)\n\n\n"
         "def atomic_write_json(path, obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent, ensure_ascii=False)\n"),))
    _je_blind = _ck_tree((("quiet.py", "def f():\n    return 1\n"),))
    _je_torn = _ck_tree((
        ("writer.py",
         "import json\n\n\n"
         "def json_document(obj, indent=2):\n"
         "    return json.dumps(obj, indent=indent, ensure_ascii=False)\n"),
        ("torn.py", "def f(:\n")))
    try:
        _je_c = M.json_encoding_violations(_je_caller, _je_nohooks(_je_caller))
        check("je2 a caller passing the escaping to the writer is reported by "
              "FILE AND LINE - this is the shape the second family arrived in, "
              "copied out of a neighbour: %r" % (_je_c,),
              len(_je_c) == 1 and _je_c[0][0] == "scripts/caller.py"
              and "ensure_ascii" in _je_c[0][1])
        _je_k = M.json_encoding_violations(_je_kwargs, _je_nohooks(_je_kwargs))
        check("je3 a writer that swallows the argument into **kwargs is reported "
              "too. A signature read by eye passes it, and the call site goes on "
              "working - which is the version of this bug that would survive a "
              "rename of the parameter: %r" % (_je_k,),
              len(_je_k) == 1 and "takes ensure_ascii" in _je_k[0][1])
        _je_u = M.json_encoding_violations(_je_unspelled,
                                           _je_nohooks(_je_unspelled))
        check("je4 a choosing site that stops SPELLING the escaping is reported. "
              "Nothing fails when that keyword is deleted - json supplies the "
              "escaped-ASCII default - so the whole migration silently reverts "
              "and no diff shows a decision being taken: %r" % (_je_u,),
              len(_je_u) == 1 and "does not spell" in _je_u[0][1])
        _je_s = M.json_encoding_violations(_je_second, _je_nohooks(_je_second))
        check("je6 ...and a writer that serialises on its own rather than "
              "through the choosing site is reported even when it spells the "
              "SAME escaping today: two spellings in one module is the state "
              "this rule exists to keep the tree out of, not one wrong value: %r"
              % (_je_s,),
              len(_je_s) == 1 and "serialises on its own" in _je_s[0][1])
        _je_b = M.json_encoding_violations(_je_blind, _je_nohooks(_je_blind))
        check("je7 a tree with no choosing site at all is reported BLIND rather "
              "than clean - a rule about one function has nothing to say when "
              "that function is gone, and an empty list would say the opposite: "
              "%r" % (_je_b,),
              len(_je_b) == 1 and _je_b[0][0] == "<tree>"
              and "blind, not clean" in _je_b[0][1])
        _je_t = M.json_encoding_violations(_je_torn, _je_nohooks(_je_torn))
        check("je8 ...and a file that will not parse is NAMED rather than "
              "dropped, because a file nothing could read is not a file with no "
              "decisions in it: %r" % (_je_t,),
              [k for k, _p in _je_t] == ["scripts/torn.py"]
              and "does not parse" in _je_t[0][1])
    finally:
        for _dir in (_je_caller, _je_kwargs, _je_unspelled, _je_second,
                     _je_blind, _je_torn):
            shutil.rmtree(_dir, ignore_errors=True)

    # --- one way to replace a state file -----------------------------------
    # `sw*`. Every lost write between two plugin writers running at once was a
    # state file replaced somewhere other than a writer built for it. The rule is
    # a table of the sites allowed to call `os.replace`/`os.rename`, each with a
    # reason, and these cases keep both the rule and the table honest.
    _sw_reason = ("a reason long enough to say why this site replaces a file "
                  "itself rather than through the plugin's sanctioned writer")
    _sw_real = M.state_write_violations()
    check("sw1 the real tree replaces a state file only at a sanctioned site, "
          "and every row of the table still names a live site with a reason: "
          "%r" % (_sw_real,),
          _sw_real == [])
    _sw_live = M.state_write_sites()
    check("sw2 ...and that answer is about a scan that found the sites: the "
          "writers this rule exists to keep sanctioned are among them, so the "
          "empty list above is not a scan that read nothing: %r"
          % (sorted(set((f, fn) for f, fn, _l, _c in _sw_live)),),
          set([("scripts/manifest/_manifest_io.py", "atomic_write_text"),
               ("hooks/_config.py", "atomic_write_text"),
               ("scripts/panel/_panel_write.py", "restore"),
               ("scripts/governance/_locks.py", "_write_lock")])
          <= set((f, fn) for f, fn, _l, _c in _sw_live)
          and len(M.STATE_WRITERS) == len(set((r[0], r[1])
                                              for r in M.STATE_WRITERS)))

    _sw_src = ("import os\n"
               "from os import rename as _mv\n"
               "import os as _os\n\n\n"
               "def sanctioned(tmp, path):\n"
               "    os.replace(tmp, path)\n\n\n"
               "def save(tmp, path):\n"
               "    text = 'a.tmp'.replace('.tmp', '')\n"
               "    os.replace(tmp, path)\n"
               "    return text\n\n\n"
               "def move(a, b):\n"
               "    os.rename(a, b)\n\n\n"
               "def aliased(a, b):\n"
               "    _os.replace(a, b)\n"
               "    _mv(a, b)\n")
    _sw_tree = _ck_tree((("writer.py", _sw_src),))
    _sw_quiet = _ck_tree((
        ("writer.py",
         "import os\n\n\n"
         "def sanctioned(tmp, path):\n"
         "    os.replace(tmp, path)\n\n\n"
         "def strings(path, text):\n"
         "    path.replace('.tmp', '')\n"
         "    text.rename('x')\n"
         "    return str.replace(text, 'a', 'b')\n"),))
    _sw_torn = _ck_tree((("torn.py", "def f(:\n"),))
    _sw_ok_row = (("scripts/writer.py", "sanctioned", _sw_reason),)
    # `import os.path` binds the name `os` exactly as `import os` does, and a
    # star import from os binds `replace` and `rename` bare - two spellings a
    # reader of the plain `import os` alone never sees.
    _sw_dotted = _ck_tree((
        ("dotted.py",
         "import os.path\n\n\n"
         "def save(tmp, path):\n"
         "    os.replace(tmp, path)\n"),
        ("starred.py",
         "from os import *\n\n\n"
         "def move(a, b):\n"
         "    rename(a, b)\n"),
        ("writer.py",
         "import os\n\n\n"
         "def sanctioned(tmp, path):\n"
         "    os.replace(tmp, path)\n"),))
    try:
        _sw_hits = M.state_write_violations(_sw_tree, _je_nohooks(_sw_tree),
                                            _sw_ok_row)
        _sw_lines = sorted(h[1].split(":", 1)[0] for h in _sw_hits)
        check("sw3 an os.replace or os.rename in a function the table does not "
              "name is reported by FILE, FUNCTION and LINE - through `os.`, "
              "through a module alias and through a name imported from os - "
              "while the sanctioned function in the same file is not: %r"
              % (_sw_hits,),
              [h[0] for h in _sw_hits] == ["scripts/writer.py"] * 4
              and sorted(int(x.split()[1]) for x in _sw_lines)
              == [12, 17, 21, 22]
              and sum("in save()" in h[1] for h in _sw_hits) == 1
              and sum("in move()" in h[1] for h in _sw_hits) == 1
              and sum("in aliased()" in h[1] for h in _sw_hits) == 2
              and not any("sanctioned()" in h[1] for h in _sw_hits),
              "lines %r" % (_sw_lines,))
        _sw_q = M.state_write_violations(_sw_quiet, _je_nohooks(_sw_quiet),
                                         _sw_ok_row)
        check("sw4 ...and a `.replace`/`.rename` that is NOT the os module's - "
              "a string's, a path's, an unbound str method - is not a file "
              "replace and is not reported (the twin of sw3: a rule reading "
              "the method name alone would convict every string edit): %r"
              % (_sw_q,),
              _sw_q == [])
        _sw_bad = M.state_write_violations(
            _sw_quiet, _je_nohooks(_sw_quiet),
            (("scripts/writer.py", "sanctioned", ""),
             ("scripts/writer.py", "gone", _sw_reason),
             ("scripts/nowhere.py", "sanctioned", _sw_reason)))
        _sw_texts = [h[1] for h in _sw_bad]
        check("sw5 a sanctioned row with no reason is reported, and so is a row "
              "naming a site that no longer exists - a function that stopped "
              "replacing, or a file that is gone - so the table cannot carry "
              "permission for code nobody wrote: %r" % (_sw_bad,),
              len(_sw_bad) == 3
              and sum("no reason" in t for t in _sw_texts) == 1
              and sum("no longer exists" in t for t in _sw_texts) == 2
              and sorted(h[0] for h in _sw_bad)
              == ["scripts/nowhere.py", "scripts/writer.py", "scripts/writer.py"])
        _sw_t = M.state_write_violations(_sw_torn, _je_nohooks(_sw_torn), ())
        check("sw6 ...and a file that will not parse is NAMED rather than "
              "dropped, because a file nothing could read is not a file with no "
              "replace in it: %r" % (_sw_t,),
              [k for k, _p in _sw_t] == ["scripts/torn.py"]
              and "does not parse" in _sw_t[0][1])
        _sw_d = M.state_write_violations(_sw_dotted, _je_nohooks(_sw_dotted),
                                         _sw_ok_row)
        _sw_dk = sorted((k, p.split(":", 1)[0]) for k, p in _sw_d)
        check("sw7 an os.replace after `import os.path` is reported - that "
              "statement binds the name `os` - and so is a bare `rename` after "
              "a star import from os, each by file and line: %r" % (_sw_d,),
              _sw_dk == [("scripts/dotted.py", "line 5"),
                         ("scripts/starred.py", "line 5")]
              and sum("in save()" in p for _k, p in _sw_d) == 1
              and sum("in move()" in p for _k, p in _sw_d) == 1)
        check("sw8 ...while the same call through a plain `import os` in the "
              "sanctioned function of the same tree is not (the twin of sw7: "
              "a binding read so widely that it convicts a sanctioned site "
              "would fail here): %r" % (_sw_d,),
              not any(k == "scripts/writer.py" for k, _p in _sw_d))
    finally:
        for _dir in (_sw_tree, _sw_quiet, _sw_torn, _sw_dotted):
            shutil.rmtree(_dir, ignore_errors=True)


GIT_PATH_BASE_CLAUSE = ("git_path_base_violations names "
                        "audit-lookup.py:_phase_diff_paths when reverted to dev "
                        "HEAD in a scratch copy; an empty exempt reason and a "
                        "stale exempt row are reported")

# `_phase_diff_paths` as it stood at dev HEAD `46e9e2ec`: the checkout's paths
# handed back unrebased, with a project-relative exclusion run from the
# checkout's top. Kept as text so the case needs no history in the clone.
_PHASE_DIFF_AT_46E9E2EC = '''def _phase_diff_paths(ctx, base, head):
    """Every path `git diff <base> <head>` names, docs/audit excluded - or
    `(None, why)` when it could not be read."""
    command = "git diff --name-only %s %s -- %s" % (base, head,
                                                     DOCS_AUDIT_EXCLUDE)
    try:
        done = subprocess.run(
            ["git", "-C", ctx["gitRoot"], "diff", "--name-only", base, head,
             "--", DOCS_AUDIT_EXCLUDE],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "`%s` could not be run here (%s)." % (command, exc)
    if done.returncode != 0:
        return None, "`%s` exited %d (%s)." % (
            command, done.returncode,
            _excerpt.excerpt(done.stderr.decode("utf-8", "replace")))
    return [p for p in done.stdout.decode("utf-8", "replace").splitlines()
            if p], None
'''


# A new save helper whose names carry no plan word, and the callers that hand
# it a path: the probe the vocabulary arm alone would have let through.
_PW_HELPER_SRC = (
    "import json\n"
    "import os\n\n\n"
    "def keep(p, doc):\n"
    "    with open(p, 'w') as fh:\n"
    "        json.dump(doc, fh)\n\n\n"
    "def tidy(where, doc):\n"
    "    keep(os.path.join(where, 'phases', 'P1.json'), doc)\n\n\n"
    "def carry(where, doc):\n"
    "    keep(os.path.join(where, shard_name(where)), doc)\n\n\n"
    "def shard_name(where):\n"
    "    return 'P1.json'\n\n\n"
    "def peek(where):\n"
    "    with open(os.path.join(where, 'x.json'), 'r') as fh:\n"
    "        return fh.read()\n\n\n"
    "def relay(p, doc):\n"
    "    keep(p, doc)\n")
_PW_REASON = ("a reason long enough to say what this function writes and why it "
              "is not a plan file")


def _plan_writer_cases(check):
    """(pw) Every function deciding a written path is classified once: the
    real tree clean, a new unlisted writer red by name, and each kind of row
    that is no longer true reported."""
    real = M.plan_writer_violations()
    check("pw1 ALLOW: the committed tree - every function deciding a path it "
          "writes is a plan writer with its case, a state writer, or a writer "
          "of something else saying what: %r" % (real[:4],),
          real == [])
    # The gate-run sidecar (`note_gate_run`) is the drive's own file, a writer
    # of something else: one OTHER_WRITERS row, no plan row. Taking the row out
    # must name that function - the half that fails when the table forgets it.
    gate_rows = [r for r in M.OTHER_WRITERS if r[1] == "note_gate_run"]
    without = M.plan_writer_violations(
        other_table=tuple(r for r in M.OTHER_WRITERS if r[1] != "note_gate_run"))
    check("pw1b THE GATE-RUN SIDECAR IS CLASSIFIED: `note_gate_run` has exactly "
          "one OTHER_WRITERS row, and the table without it is red by that "
          "function's name: %r %r" % (len(gate_rows), without[:2]),
          len(gate_rows) == 1
          and any(f == "scripts/governance/drive-phase.py"
                  and w.startswith("note_gate_run() decides a path it writes")
                  for f, w in without))
    sites = M.plan_writer_sites()
    named = set((f, fn) for f, fn, _s, _h in sites)
    check("pw2 ...and that answer is about a scan that FOUND the writers: the "
          "two repairs, the evidence helper's callers and the verbs' doors are "
          "among them, and every row of both tables names one: %d deciders"
          % (len(sites),),
          set([("scripts/manifest/repair-commits.py", "main"),
               ("scripts/manifest/repair-tests-add.py", "main"),
               ("scripts/governance/_evidence_io.py", "write_record"),
               ("scripts/manifest/audit-task.py", "cmd_note")]) <= named
          and all((r[0], r[1]) in named
                  for r in M.PLAN_WRITERS + M.OTHER_WRITERS))
    tree = _ck_tree((("saver.py", _PW_HELPER_SRC),))
    hooks = os.path.join(tree, "no-hooks-here")
    try:
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=tree)
        flagged = sorted(w.split("()")[0] for _f, w in bare)
        check("pw3 A NEW WRITER NO TABLE NAMES IS RED BY NAME, with no plan word "
              "anywhere: `keep(p, doc)` - a fresh `json.dump` through a "
              "parameter named `p` - forwards, so its callers `tidy` and `carry` "
              "decide the path and each is reported: %r" % (bare,),
              flagged == ["carry", "tidy"]
              and all("no table classifies it" in w for _f, w in bare))
        hinted = dict((w.split("()")[0], "LOOKS like a plan writer" in w)
                      for _f, w in bare)
        check("pw4 ...and the vocabulary is a HINT on that report, never the "
              "verdict: the caller whose path is named by a `shard_name` call "
              "is told it looks like a plan writer, and the one whose path "
              "carries no plan word is reported all the same: %r" % (hinted,),
              hinted == {"carry": True, "tidy": False})
        check("pw5 SECOND DIRECTION (the over-fire the totality must not "
              "cause): `keep` and `relay`, which write only a path their caller "
              "hands in, and `peek`, which only reads, are not reported: %r"
              % (flagged,),
              not set(flagged) & set(["keep", "relay", "peek", "shard_name"]))
        rows = (("scripts/saver.py", "tidy", "<write>",
                 "tests/none.py pw0", _PW_REASON),)
        other = (("scripts/saver.py", "carry", "saver.keep", _PW_REASON),
                 ("scripts/saver.py", "keep", "<write>", _PW_REASON))
        held = M.plan_writer_violations(tree, hooks, rows, other, (), repo=tree)
        said = " | ".join(w for _f, w in held)
        check("pw6 EACH ROW IS HELD TO THE CODE: a plan row whose callee "
              "pattern a write does not match (`tidy` writes through "
              "`saver.keep`, not a primitive), a plan row whose case is gone, "
              "and a row naming a function that decides nothing (`keep` only "
              "forwards) are each reported: %r" % (held,),
              "says it writes through <write>" in said
              and "names case pw0 in tests/none.py, which cannot be read" in said
              and "OTHER_WRITERS row for keep() names no function" in said)
        twice = M.plan_writer_violations(
            tree, hooks, (), (("scripts/saver.py", "tidy", "saver.keep", _PW_REASON),
                              ("scripts/saver.py", "carry", "saver.keep", _PW_REASON)),
            (("scripts/saver.py", "tidy", _PW_REASON),), repo=tree)
        check("pw7 A WRITER IN TWO CLASSES IS REPORTED - an OTHER_WRITERS row "
              "for a function STATE_WRITERS already holds: %r" % (twice,),
              any("tidy() is in OTHER_WRITERS and STATE_WRITERS" in w
                  for _f, w in twice))
        short = M.plan_writer_violations(
            tree, hooks, (), (("scripts/saver.py", "tidy", "saver.keep", "writes"),
                              ("scripts/saver.py", "carry", "saver.keep", _PW_REASON)), (),
            repo=tree)
        check("pw8 a row whose reason is a label is reported: %r" % (short,),
              any("has no reason" in w for _f, w in short))
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    empty = _ck_tree(())
    try:
        blind = M.plan_writer_violations(empty, os.path.join(empty, "none"),
                                         (), (), (), repo=empty)
        check("pw9 A SCAN THAT LOOKED AT NOTHING IS REFUSED, never clean: a "
              "tree with no file to read answers a refusal, not []: %r"
              % (blind,),
              len(blind) == 1 and "looked at nothing" in blind[0][1])
    finally:
        shutil.rmtree(empty, ignore_errors=True)
    _plan_writer_reach_cases(check)


# What a resolved writer is handed when its path argument cannot be located:
# starred, inside `**`, or left out for the default. Each caller is a decision
# the lint has to report, never a call it drops.
_PW_UNLOCATED_SRC = (
    "import json\n"
    "import os\n\n\n"
    "def keep(p, doc):\n"
    "    with open(p, 'w') as fh:\n"
    "        json.dump(doc, fh)\n\n\n"
    "def stash(doc, p=os.path.join('docs', 'audit', 'audit-plan.json')):\n"
    "    with open(p, 'w') as fh:\n"
    "        json.dump(doc, fh)\n\n\n"
    "def starred(where, doc):\n"
    "    keep(*(os.path.join(where, 'a.json'), doc))\n\n\n"
    "def keyworded(where, doc):\n"
    "    keep(**{'p': os.path.join(where, 'b.json'), 'doc': doc})\n\n\n"
    "def defaulted(doc):\n"
    "    stash(doc)\n\n\n"
    "def named(where, doc):\n"
    "    keep(doc=doc, p=os.path.join(where, 'c.json'))\n\n\n"
    "def relay(p, doc):\n"
    "    keep(p, doc)\n\n\n"
    "def relay_kw(p, doc):\n"
    "    keep(doc=doc, p=p)\n\n\n"
    "def relay_default(doc, p):\n"
    "    stash(doc, p)\n")

# The escapes outside a function's own calls: a write at module level, a
# forwarder whose one caller is module level, a primitive imported by bare name
# (aliased, and through a star import), a path object's `open`, `os.open` with
# a writing flag, and a link's destination.
_PW_ESCAPES_SRC = (
    "import os\n"
    "from os import replace as swap\n"
    "from shutil import *\n"
    "from pathlib import Path\n\n\n"
    "def put(p):\n"
    "    with open(p, 'w') as fh:\n"
    "        fh.write('{}')\n\n\n"
    "def renamed(where):\n"
    "    swap(where, os.path.join(where, 'z.json'))\n\n\n"
    "def copied(where):\n"
    "    copy2(where, os.path.join(where, 'y.json'))\n\n\n"
    "def opened(where):\n"
    "    with Path(os.path.join(where, 'o.json')).open('w') as fh:\n"
    "        fh.write('{}')\n\n\n"
    "def flagged(where):\n"
    "    os.close(os.open(os.path.join(where, 'x.json'), os.O_WRONLY | os.O_CREAT))\n\n\n"
    "def linked(where):\n"
    "    os.link(where, os.path.join(where, 'w.json'))\n\n\n"
    "def reads(where):\n"
    "    with Path(where).open('r') as fh:\n"
    "        return fh.read(), os.open(where, os.O_RDONLY)\n\n\n"
    "open(os.path.join('docs', 'audit', 'audit-plan.json'), 'w').close()\n"
    "put(os.path.join('docs', 'audit', 'phases', 'P2.json'))\n")

# The shapes the lint does NOT read, each on its WHAT IT CANNOT SEE list: a
# callee reached through a dict, through getattr and as a method; a delete and
# a truncation of a plan path; a second write added to a classified function
# through the callee its row already names.
_PW_UNREAD_SRC = (
    "import json\n"
    "import os\n\n\n"
    "def keep(p, doc):\n"
    "    with open(p, 'w') as fh:\n"
    "        json.dump(doc, fh)\n\n\n"
    "SAVERS = {'keep': keep}\n\n\n"
    "def tabled(where, doc):\n"
    "    SAVERS['keep'](os.path.join(where, 'phases', 'P1.json'), doc)\n\n\n"
    "def looked_up(where, doc):\n"
    "    getattr(__import__('unread'), 'keep')(os.path.join(where, 'P1.json'), doc)\n\n\n"
    "class Box:\n"
    "    def save(self, p, doc):\n"
    "        keep(p, doc)\n\n\n"
    "def via_method(where, doc):\n"
    "    Box().save(os.path.join(where, 'phases', 'P1.json'), doc)\n\n\n"
    "def removed(where):\n"
    "    os.remove(os.path.join(where, 'phases', 'P1.json'))\n\n\n"
    "def truncated(where):\n"
    "    os.truncate(os.path.join(where, 'phases', 'P1.json'), 0)\n\n\n"
    "def listed(where, doc):\n"
    "    keep(os.path.join(where, 'notes.json'), doc)\n"
    "    keep(os.path.join(where, 'phases', 'P1.json'), doc)\n")


def _pw_names(violations):
    """`{function: [what is said of it]}` of a violation list."""
    found = {}
    for _f, w in violations:
        found.setdefault(w.split("()")[0].split()[-1], []).append(w)
    return found


def _plan_writer_reach_cases(check):
    """(pw10+) What the lint cannot resolve is reported, the escapes are read or
    listed, and a row covers only the callees it names."""
    tree = _ck_tree((("saver2.py", _PW_UNLOCATED_SRC),
                     ("escapes.py", _PW_ESCAPES_SRC),
                     ("unread.py", _PW_UNREAD_SRC)))
    hooks = os.path.join(tree, "no-hooks-here")
    try:
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=tree)
        by = _pw_names([v for v in bare if v[0] == "scripts/saver2.py"])
        check("pw10 A CALL WHOSE PATH ARGUMENT CANNOT BE LOCATED IS A SITE OF THE "
              "CALLER, never dropped: the path passed starred and inside `**` are "
              "each reported with the reason said, the path left to the callee's "
              "default is read from that default, and a keyword path is located: "
              "%r" % (by,),
              sorted(by) == ["defaulted", "keyworded", "named", "starred"]
              and "path not located: starred" in " ".join(by["starred"])
              and "path not located: keywords" in " ".join(by["keyworded"])
              and "saver2.stash" in " ".join(by["defaulted"])
              and "LOOKS like a plan writer" in " ".join(by["defaulted"]))
        check("pw10b SECOND DIRECTION: a forwarder handing its own parameter on - "
              "by position, by keyword, and into the parameter whose default it "
              "overrides - decides nothing and is not reported: %r" % (sorted(by),),
              not set(by) & set(["relay", "relay_kw", "relay_default", "keep",
                                 "stash"]))
        esc = _pw_names([v for v in bare if v[0] == "scripts/escapes.py"])
        check("pw12 EACH ESCAPE IS READ: a write at module level and a forwarder "
              "whose one caller is module level (both `<module>`), a primitive "
              "imported by bare name (aliased, and through a star import), a path "
              "object's `open`, `os.open` with a writing flag and a link's "
              "destination are each reported - and a read-mode `open` and an "
              "`os.open` that only reads are not: %r" % (sorted(esc),),
              sorted(esc) == ["<module>", "copied", "flagged", "linked", "opened",
                              "renamed"]
              and len(esc["<module>"]) == 1
              and "via escapes.put" in esc["<module>"][0]
              and "via <write>" in esc["<module>"][0])
        unread = _pw_names([v for v in bare if v[0] == "scripts/unread.py"])
        cannot = " ".join(M.plan_writer_violations.__doc__.split())
        listed = dict((shape, word in cannot) for shape, word in (
            ("a dict", "a dict"), ("getattr", "`getattr`"), ("a method", "a method"),
            ("a delete", "a delete"), ("a truncation", "a truncation"),
            ("the same callee", "through a callee its row already names")))
        check("pw13 THE LIST OF WHAT IT CANNOT SEE IS TRUE: a callee reached "
              "through a dict, through getattr, a delete and a truncation of a "
              "plan path are not read - only `listed`, whose writes go through a "
              "resolved callee, is reported - and each unread shape is named on "
              "the docstring's list: %r %r" % (sorted(unread), listed),
              sorted(unread) == ["listed"] and all(listed.values()))
        row = (("scripts/unread.py", "listed", "unread.keep", _PW_REASON),)
        counted = M.plan_writer_violations(tree, hooks, (), row, (), repo=tree)
        planned = M.plan_writer_violations(
            tree, hooks, (row[0][:3] + ("tests/none.py pw0", _PW_REASON),), (), (),
            repo=tree)
        counted = [w for _f, w in counted if "listed()" in w]
        planned = [w for _f, w in planned if "listed()" in w]
        check("pw13b ...and that last shape is why it is listed, FOR A PLAN ROW "
              "ONLY: a PLAN_WRITERS row for `listed` naming `unread.keep` covers "
              "its second write through the same callee (only its unreadable "
              "case is said), while an OTHER_WRITERS row naming it once is a "
              "count and the second write is red: %r %r" % (planned, counted),
              len(planned) == 1 and "cannot be read" in planned[0]
              and len(counted) == 1 and "line 40 via unread.keep" in counted[0])
        sites = dict(((f, fn), s) for f, fn, s, _h in M.plan_writer_sites())
        advance = sites.get(("scripts/git/_worktrees.py", "_advance"), [])
        check("pw11 THE INSTANCE IN THE TREE: `_worktrees._advance` hands its "
              "undo helper a starred tuple, and each such call is a site of "
              "`_advance` with the reason said: %r" % (advance,),
              len(advance) >= 1 and all(
                  via == "_worktrees._undo (path not located: starred)"
                  for _l, via in advance))
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    _row_cover_cases(check)


def _row_cover_cases(check):
    """(pw14+) A row covers the callees it names, in both tables."""
    src = _PW_HELPER_SRC + (
        "\n\ndef spill(where, doc):\n"
        "    keep(os.path.join(where, 'notes.json'), doc)\n"
        "    with open(os.path.join(where, 'phases', 'P1.json'), 'w') as fh:\n"
        "        json.dump(doc, fh)\n")
    tree = _ck_tree((("saver.py", src),))
    hooks = os.path.join(tree, "no-hooks-here")
    try:
        other = (("scripts/saver.py", "tidy", "saver.keep", _PW_REASON),
                 ("scripts/saver.py", "carry", "saver.keep", _PW_REASON),
                 ("scripts/saver.py", "spill", "saver.keep", _PW_REASON))
        held = M.plan_writer_violations(tree, hooks, (), other, (), repo=tree)
        spill = [w for _f, w in held if w.startswith("OTHER_WRITERS row for spill()")]
        check("pw14 AN OTHER-WRITERS ROW CARRIES ITS CALLEE: `spill`'s row says "
              "it writes through `saver.keep`, and the raw write added beside "
              "that call is red by name, while `tidy` and `carry`, whose only "
              "writes go through the callee their rows name, are not: %r" % (held,),
              len(spill) == 1 and "via <write>" in spill[0]
              and not [w for _f, w in held if "tidy()" in w or "carry()" in w])
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    bare_plan = [r[:2] for r in M.PLAN_WRITERS
                 if "<write>" in (r[2] if isinstance(r[2], tuple) else (r[2],))]
    converter = [r for r in M.OTHER_WRITERS
                 if r[:2] == ("scripts/manifest/migrate-manifest.py",
                              "_keep_restore_point")]
    check("pw14b NO PLAN ROW ADMITS ANY WRITE: no PLAN_WRITERS row's callee is a "
          "bare primitive - the converter's restore-point copy is a helper with a "
          "row of its own - so a raw write added to a plan writer is red by name: "
          "%r %r" % (bare_plan, converter),
          bare_plan == [] and len(converter) == 1 and converter[0][2] == "<write>")
    # The three-way merge exists once. The row that justified the drive's copy
    # is gone with the copy, and putting it back must be red: a row for a
    # function that no longer writes is a claim about code nobody wrote. The
    # ALLOW half (the one row left stays quiet) is pw1 over the real tree; this
    # is the half that fails when the table keeps a row for a second copy.
    merge_rows = [r[:2] for r in M.OTHER_WRITERS if r[1] in
                  ("merge_bytes", "_integration_merge")]
    stale = ("scripts/governance/drive-phase.py", "_integration_merge", "<write>",
             _PW_REASON)
    kept = M.plan_writer_violations(other_table=M.OTHER_WRITERS + (stale,))
    check("pw14c THE MERGE HAS ONE HOME: the table names `merge_bytes` in "
          "`_merge_bytes.py` once and no `_integration_merge` row, and a row "
          "restored for the drive's old copy is red by name: %r %r"
          % (merge_rows, kept[:2]),
          merge_rows == [("scripts/git/_merge_bytes.py", "merge_bytes")]
          and [w for _f, w in kept] == [
              "OTHER_WRITERS row for _integration_merge() names no function that "
              "decides a written path, so the row is a claim about code nobody "
              "wrote"])
    # The JSON-only resume writes a prompt file beside its dispatch's record. The
    # table holds one row for it, so the real tree is quiet - and the same table
    # without that row is red by that function's name, which is the half that
    # fails when a function the drive gains writes a path no row classifies.
    resume_rows = [r[:2] for r in M.OTHER_WRITERS if r[1] == "resume_for_json"]
    real_pw = M.plan_writer_violations()
    bare_pw = M.plan_writer_violations(other_table=tuple(
        r for r in M.OTHER_WRITERS if r[1] != "resume_for_json"))
    check("pw14d EVERY DECIDER IN THE DRIVE HAS A ROW: `resume_for_json` writes the "
          "JSON-only resume's prompt and is classified once, so the real tree names "
          "nothing, while the table without its row names exactly that function: "
          "%r %r %r" % (resume_rows, real_pw, [w[:40] for _f, w in bare_pw]),
          resume_rows == [("scripts/governance/drive-phase.py", "resume_for_json")]
          and real_pw == []
          and len(bare_pw) == 1 and bare_pw[0][1].startswith("resume_for_json() "))
    _forward_and_count_cases(check)


# A helper writing through TWO of its parameters: a caller handing its own path
# in one slot and deciding the other is a decider whichever slot is its own.
_PW_TWO_SRC = (
    "import os\n\n\n"
    "def _two(a, b, d):\n"
    "    open(a, 'w').write(d)\n"
    "    open(b, 'w').write(d)\n\n\n"
    "def own_first(logp, root, d):\n"
    "    _two(logp, os.path.join(root, 'plan.json'), d)\n\n\n"
    "def own_second(root, logp, d):\n"
    "    _two(os.path.join(root, 'plan.json'), logp, d)\n\n\n"
    "def relay_both(a, b, d):\n"
    "    _two(a, b, d)\n")

# Writers an OTHER_WRITERS row has to count, and ones whose path is the plan's:
# a function writing twice through one callee, one writing an event log and a
# literal plan path, one writing a path held in `mpath`.
_PW_COUNT_SRC = (
    "import os\n\n\n"
    "def keep(p, doc):\n"
    "    with open(p, 'w') as fh:\n"
    "        fh.write(doc)\n\n\n"
    "def twice(where, doc):\n"
    "    keep(os.path.join(where, 'a.log'), doc)\n"
    "    keep(os.path.join(where, 'b.log'), doc)\n\n\n"
    "def gate_event(root, doc):\n"
    "    with open(os.path.join(root, 'events.jsonl'), 'a') as fh:\n"
    "        fh.write(doc)\n"
    "    with open(os.path.join(root, 'docs', 'audit', 'audit-plan.json'), 'w') as fh:\n"
    "        fh.write(doc)\n\n\n"
    "def to_plan(project, doc):\n"
    "    mpath = os.path.join(project, 'm.json')\n"
    "    keep(mpath, doc)\n\n\n"
    "def door(where, doc):\n"
    "    _under_lock(where)\n"
    "    keep(os.path.join(where, 'd.json'), doc)\n\n\n"
    "def main():\n"
    "    keep(os.path.join('x', 'm.log'), '')\n")

# The suites a fixture's plan rows cite: a label naming `twice`, one naming
# nothing in the fixture, one naming the script (for `main`), and the door case.
_PW_SUITE_SRC = (
    "def cases(check):\n"
    "    check('tx1 `twice` keeps both logs', True)\n"
    "    check('tx2 a case about something else', True)\n"
    "    check('tx3 counted, the script run whole', True)\n")
_PW_DOOR_SUITE_SRC = (
    "def cases(check):\n"
    "    check('pa0b the doors, derived', True)\n")


def _forward_and_count_cases(check):
    """(pw15+) Every forwarded parameter is judged; an other-writers row is a
    count and covers no plan path; a plan row's case is about its function."""
    tree = _ck_tree((("two.py", _PW_TWO_SRC), ("counted.py", _PW_COUNT_SRC)))
    hooks = os.path.join(tree, "no-hooks-here")
    repo = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(repo, "tests"))
        for name, src in (("test_x.py", _PW_SUITE_SRC),
                          ("test__evidence_io.py", _PW_DOOR_SUITE_SRC)):
            with open(os.path.join(repo, "tests", name), "w", encoding="utf-8") as fh:
                fh.write(src)
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=repo)
        two = _pw_names([v for v in bare if v[0] == "scripts/two.py"])
        check("pw15 EVERY FORWARDED PARAMETER IS JUDGED AT THE CALL: `_two` writes "
              "through `a` and `b`, so the caller handing its own path in `a` and "
              "deciding `b`, and the one doing the reverse, are both deciders, "
              "while the one handing both of its own on is not: %r" % (sorted(two),),
              sorted(two) == ["own_first", "own_second"])

        def held(rows, plan=()):
            return [w for _f, w in M.plan_writer_violations(
                tree, hooks, plan, rows, (), repo=repo) if "twice()" in w]
        rows = [(("scripts/counted.py", "twice", via, _PW_REASON),)
                for via in (("counted.keep",), ("counted.keep",) * 2,
                            ("counted.keep",) * 3)]
        once, exact, over = [held(r) for r in rows]
        check("pw16 AN OTHER-WRITERS ROW IS A COUNT: `twice` writes through "
              "`counted.keep` twice, so a row naming it once leaves the second "
              "write red by line, a row naming it twice is clean, and a row "
              "naming it three times names a write that is not there: %r"
              % ((once, exact, over),),
              len(once) == 1 and "line 11 via counted.keep" in once[0]
              and exact == []
              and len(over) == 1 and "more than its writes use" in over[0])
        tied = M.plan_writer_violations(tree, hooks, (), (
            ("scripts/counted.py", "gate_event", ("<write>", "<write>"), _PW_REASON),
            ("scripts/counted.py", "to_plan", "counted.keep", _PW_REASON),
            ("scripts/counted.py", "twice", ("counted.keep",) * 2, _PW_REASON)),
            (), repo=repo)
        said = dict((w.split("()")[0].split()[-1], w) for _f, w in tied
                    if w.startswith("OTHER_WRITERS"))
        check("pw16b AN OTHER-WRITERS ROW COVERS NO PLAN PATH, however many "
              "entries it carries: the write of a literal `audit-plan` path "
              "beside an event log, and a write of a path held in `mpath`, are "
              "red as plan writes; `twice`, whose paths are logs, is not: %r"
              % (said,),
              sorted(said) == ["gate_event", "to_plan"]
              and "line 17 via <write>, whose path is the plan's (audit-plan)"
              in said["gate_event"]
              and "(mpath)" in said["to_plan"])
        moved = _ck_tree((("counted.py", _PW_COUNT_SRC.replace(
            "keep(os.path.join(where, 'b.log'), doc)",
            "keep(os.path.join(where, 'plan.json'), doc)")),))
        try:
            swapped = [w for _f, w in M.plan_writer_violations(
                moved, hooks, (), (("scripts/counted.py", "twice",
                                    ("counted.keep",) * 2, _PW_REASON),),
                (), repo=repo) if "twice()" in w]
        finally:
            shutil.rmtree(moved, ignore_errors=True)
        cannot = " ".join(M.plan_writer_violations.__doc__.split())
        check("pw16c ...AND A COUNT IS ALL IT IS, as its docstring says: a write "
              "retargeted in place to a path whose names tie nothing to the plan "
              "keeps the count and is not reported, and the list of what it "
              "cannot see names the retargeted and the swapped write: %r" % (swapped,),
              swapped == [] and "write RETARGETED in place" in cannot
              and "a write SWAPPED" in cannot)

        def case_of(fn, case, via="counted.keep"):
            row = ("scripts/counted.py", fn, via, case, _PW_REASON)
            return [w for _f, w in M.plan_writer_violations(
                tree, hooks, (row,), (), (), repo=repo)
                if "PLAN_WRITERS row for %s()" % (fn,) in w]
        tie = {"own label": case_of("twice", "tests/test_x.py tx1"),
               "another label": case_of("twice", "tests/test_x.py tx2"),
               "main by script": case_of("main", "tests/test_x.py tx3"),
               "main by other": case_of("main", "tests/test_x.py tx1"),
               "door": case_of("door", "tests/test__evidence_io.py pa0b"),
               "not a door": case_of("twice", "tests/test__evidence_io.py pa0b")}
        check("pw17 A PLAN ROW'S CASE IS ABOUT ITS FUNCTION: a case whose label "
              "names the function (the script's name for `main`) is clean, one "
              "naming something else is red, and the door case is cited by a "
              "function that calls `_under_lock` and by nothing else: %r" % (tie,),
              tie["own label"] == [] and tie["main by script"] == []
              and tie["door"] == []
              and len(tie["another label"]) == 1
              and "does not name `twice`" in tie["another label"][0]
              and len(tie["main by other"]) == 1
              and "does not name `counted`" in tie["main by other"][0]
              and len(tie["not a door"]) == 1
              and "it is not a door" in tie["not a door"][0])
    finally:
        shutil.rmtree(tree, ignore_errors=True)
        shutil.rmtree(repo, ignore_errors=True)
    _shape_cases(check)


# Shapes read since a review named them: a sibling's function through a star
# import and through `importlib.import_module`, `os.renames`, numeric `os.open`
# flags, a path object's `open(mode=...)`, `touch` and `rename`. And the reads
# beside them, which are not writes.
_PW_SHAPES_SRC = (
    "import importlib\n"
    "import os\n"
    "from two import *\n"
    "from pathlib import Path\n\n\n"
    "def starred_sibling(where, d):\n"
    "    _two(os.path.join(where, 'q.json'), os.path.join(where, 'r.json'), d)\n\n\n"
    "def imported(where, d):\n"
    "    importlib.import_module('two')._two(os.path.join(where, 'p.json'), where, d)\n\n\n"
    "def moved_tree(where):\n"
    "    os.renames(where, os.path.join(where, 'v.json'))\n\n\n"
    "def numbered(where):\n"
    "    os.close(os.open(os.path.join(where, 'u.json'), 1 | 64))\n\n\n"
    "def keyword_mode(where):\n"
    "    with Path(os.path.join(where, 'k.json')).open(mode='w') as fh:\n"
    "        fh.write('{}')\n\n\n"
    "def touched(where):\n"
    "    Path(os.path.join(where, 't.json')).touch()\n\n\n"
    "def path_renamed(where):\n"
    "    Path(where).rename(os.path.join(where, 's.json'))\n\n\n"
    "def reads(where):\n"
    "    with Path(where).open(mode='r') as fh:\n"
    "        return fh.read(), os.open(where, 0), where.replace('a', 'b')\n")


# Writers that hand their path parameter on through a path-preserving call -
# `str`, `os.fspath`, a re-bound `os.path.abspath`, `pathlib.Path`, a join of
# parameters alone - and so FORWARD it, beside writers that make a path of their
# own from a parameter (a suffix, a loop) and so decide it.
_PW_CARRY_SRC = (
    "import os\n"
    "import pathlib\n\n\n"
    "def atomic_write_text(path, text):\n"
    "    target = str(path)\n"
    "    d = os.path.dirname(target) or '.'\n"
    "    tmp = os.path.join(d, '.%s.tmp' % os.path.basename(target))\n"
    "    with open(tmp, 'w') as fh:\n"
    "        fh.write(text)\n"
    "    os.replace(tmp, target)\n\n\n"
    "def _w(path, d):\n"
    "    target = os.fspath(path)\n"
    "    with open(target, 'w') as fh:\n"
    "        fh.write(d)\n\n\n"
    "def _abs(path, d):\n"
    "    path = os.path.abspath(path)\n"
    "    with open(path, 'w') as fh:\n"
    "        fh.write(d)\n\n\n"
    "def _joined(root, rel, d):\n"
    "    with open(os.path.join(root, rel), 'w') as fh:\n"
    "        fh.write(d)\n\n\n"
    "def _suffixed(path, d):\n"
    "    with open(path + '.bak', 'w') as fh:\n"
    "        fh.write(d)\n\n\n"
    "def _named_here(root, d):\n"
    "    with open(os.path.join(root, 'fixed.json'), 'w') as fh:\n"
    "        fh.write(d)\n\n\n"
    "def via_named_here(root, d):\n"
    "    _named_here(os.path.join(root, 'z'), d)\n\n\n"
    "def _looped(paths, d):\n"
    "    for path in paths:\n"
    "        with open(path, 'w') as fh:\n"
    "            fh.write(d)\n\n\n"
    "def plan_save(root):\n"
    "    atomic_write_text(os.path.join(root, 'docs', 'audit', 'audit-plan.json'), '{}')\n\n\n"
    "def fix(root, d):\n"
    "    _w(os.path.join(root, 'docs', 'audit', 'audit-plan.json'), d)\n\n\n"
    "def fix_abs(root, d):\n"
    "    _abs(os.path.join(root, 'x.json'), d)\n\n\n"
    "def fix_join(root, d):\n"
    "    _joined(root, 'plan.json', d)\n\n\n"
    "def relay(path, text):\n"
    "    atomic_write_text(pathlib.Path(path), text)\n\n\n"
    "def via_suffix(root, d):\n"
    "    _suffixed(os.path.join(root, 'y'), d)\n")
# A hook directory: `_config`'s atomic writer, and a NEW hook whose only write
# goes through it to the plan.
_PW_HOOK_CONFIG_SRC = (
    "import os\n\n\n"
    "def atomic_write_text(path, text):\n"
    "    target = str(path)\n"
    "    tmp = os.path.join(os.path.dirname(target), '.t.tmp')\n"
    "    with open(tmp, 'w') as fh:\n"
    "        fh.write(text)\n"
    "    os.replace(tmp, target)\n")
_PW_NEW_HOOK_SRC = (
    "import os\n"
    "from _config import atomic_write_text\n\n\n"
    "def main(root):\n"
    "    atomic_write_text(os.path.join(root, 'docs', 'audit', 'audit-plan.json'), '{}')\n")


# A writer saving two caller-handed paths through one loop over a display, and
# an optional third path defaulting to None; the callers of each shape.
_PW_DISPLAY_SRC = (
    "import os\n\n\n"
    "def both(first, second, d, extra=None):\n"
    "    for target in (first, second):\n"
    "        with open(target, 'w') as fh:\n"
    "            fh.write(d)\n"
    "    if extra is not None:\n"
    "        with open(extra, 'w') as fh:\n"
    "            fh.write(d)\n\n\n"
    "def mixed(first, d):\n"
    "    for target in (first, os.path.join(first, 'x.json')):\n"
    "        with open(target, 'w') as fh:\n"
    "            fh.write(d)\n\n\n"
    "def relay_both(a, b, d):\n"
    "    both(a, b, d)\n\n\n"
    "def caller(root, d):\n"
    "    both(os.path.join(root, 'p.json'), os.path.join(root, 'q.json'), d)\n\n\n"
    "def caller_extra(a, b, root, d):\n"
    "    both(a, b, d, extra=os.path.join(root, 'r.json'))\n")


def _display_cases(check):
    """(pw20) A loop over a display of parameters writes the paths its caller
    handed in, and a parameter left to a None default hands in none."""
    tree = _ck_tree((("display.py", _PW_DISPLAY_SRC),))
    hooks = os.path.join(tree, "no-hooks-here")
    try:
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=tree)
        found = _pw_names([v for v in bare if v[0] == "scripts/display.py"])
        check("pw20 A LOOP OVER A DISPLAY OF PARAMETERS FORWARDS THEM, AND A "
              "NONE DEFAULT LEFT OMITTED IS NO SITE: `both` saves its two "
              "parameters through one `for` and decides nothing, so the caller "
              "naming them is the decider, as is the one naming `extra`; the "
              "relay handing its own on and leaving `extra` to None is not; a "
              "display holding a path of its own making decides it: %r"
              % (sorted(found),),
              sorted(found) == ["caller", "caller_extra", "mixed"])
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _carry_cases(check):
    """(pw19) A path parameter handed on through a path-preserving call is still
    that parameter: the writer forwards it, and each caller is a site."""
    tree = _ck_tree((("wrap.py", _PW_CARRY_SRC),))
    hooks = tempfile.mkdtemp()
    try:
        for name, src in (("_config.py", _PW_HOOK_CONFIG_SRC),
                          ("zz-new-hook.py", _PW_NEW_HOOK_SRC)):
            with open(os.path.join(hooks, name), "w", encoding="utf-8") as fh:
                fh.write(src)
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=tree)
        wrap = _pw_names([v for v in bare if v[0] == "scripts/wrap.py"])
        hook = _pw_names([v for v in bare if v[0] == "hooks/zz-new-hook.py"])
        check("pw19 A PATH HANDED ON THROUGH `str`, `os.fspath`, A RE-BOUND "
              "`abspath`, `pathlib.Path` OR A JOIN OF PARAMETERS ALONE IS STILL "
              "THE PARAMETER: those writers forward it, so every caller handing "
              "them a path is a site - a plan path through `atomic_write_text` "
              "among them, and a NEW hook whose only write goes through `_config`'s "
              "- while a writer making its own path from a parameter (a suffix, a "
              "loop, a join with a name of its own) decides it, and its caller is "
              "not a site: %r %r" % (sorted(wrap), sorted(hook)),
              sorted(wrap) == ["_looped", "_named_here", "_suffixed",
                               "atomic_write_text", "fix", "fix_abs", "fix_join",
                               "plan_save"]
              and "LOOKS like a plan writer" in " ".join(wrap["plan_save"])
              and "via wrap.atomic_write_text" in " ".join(wrap["plan_save"])
              and sorted(hook) == ["main"]
              and "via _config.atomic_write_text" in " ".join(hook["main"]))
    finally:
        shutil.rmtree(tree, ignore_errors=True)
        shutil.rmtree(hooks, ignore_errors=True)
    _display_cases(check)


def _shape_cases(check):
    """(pw18) The shapes a review found unread are read, and the reads beside
    them stay quiet; `replace` on a path object is named as unread."""
    tree = _ck_tree((("two.py", _PW_TWO_SRC), ("shapes.py", _PW_SHAPES_SRC)))
    hooks = os.path.join(tree, "no-hooks-here")
    try:
        bare = M.plan_writer_violations(tree, hooks, (), (), (), repo=tree)
        shapes = _pw_names([v for v in bare if v[0] == "scripts/shapes.py"])
        cannot = " ".join(M.plan_writer_violations.__doc__.split())
        check("pw18 EACH SHAPE A REVIEW NAMED IS READ: a sibling's function "
              "through a star import and through `importlib.import_module`, "
              "`os.renames`, an `os.open` with numeric flags, a path object's "
              "`open(mode='w')`, `touch` and `rename` are each a decider, the "
              "read beside them (`open(mode='r')`, `os.open(p, 0)`, a string's "
              "`replace`) is not, and a path object's `replace` is on the list "
              "of what it cannot see: %r" % (sorted(shapes),),
              sorted(shapes) == ["imported", "keyword_mode", "moved_tree",
                                 "numbered", "path_renamed", "starred_sibling",
                                 "touched"]
              and "via two._two" in " ".join(shapes["starred_sibling"])
              and "via two._two" in " ".join(shapes["imported"])
              and "a path object's `replace(target)`" in cannot)
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    _carry_cases(check)


def _with_function_replaced(source, name, replacement):
    """`source` with the top-level def `name` swapped for `replacement`."""
    tree = ast.parse(source)
    node = [n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == name][0]
    lines = source.splitlines(True)
    return "".join(lines[:node.lineno - 1] + [replacement]
                   + lines[node.end_lineno:])


def _named_sites(found):
    return sorted(what.split(" ", 1)[0] for _rel, what in found)


def _git_path_base_cases(check):
    import shutil
    import tempfile

    real = M.git_path_base_violations()
    check("gb1 %s (the real scripts/ and hooks/ have no listing call outside "
          "the pair or the table: %r)" % (GIT_PATH_BASE_CLAUSE, real),
          real == [])

    lookup = os.path.join(M._output.SCRIPTS_DIR, "status", "audit-lookup.py")
    with open(lookup, "r", encoding="utf-8") as fh:
        current = fh.read()
    scratch = tempfile.mkdtemp(prefix="deps-gitbase-")
    try:
        sdir, hdir = os.path.join(scratch, "s"), os.path.join(scratch, "h")
        os.makedirs(sdir)
        os.makedirs(hdir)
        target = os.path.join(sdir, "audit-lookup.py")

        def scan_with(text, exempt=None):
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(text)
            return M.git_path_base_violations(
                script_dir=sdir, hooks_dir=hdir,
                exempt=exempt if exempt is not None else M.GIT_PATH_BASE_EXEMPT)

        # The twin of gb2: the copy as it stands is quiet, so gb2's red is the
        # revert's and not something else in the file. Stale rows for files
        # outside the copy are not read: the table is filtered to this file.
        own = tuple(r for r in M.GIT_PATH_BASE_EXEMPT if r[0] == "audit-lookup.py")
        quiet = scan_with(current, own)
        reverted = scan_with(_with_function_replaced(
            current, "_phase_diff_paths", _PHASE_DIFF_AT_46E9E2EC), own)
        check("gb2 %s (the copy as it stands names nothing, and with "
              "_phase_diff_paths reverted it names exactly that function: "
              "%r -> %r)"
              % (GIT_PATH_BASE_CLAUSE, quiet, _named_sites(reverted)),
              quiet == []
              and _named_sites(reverted) == ["audit-lookup.py:_phase_diff_paths"])

        probe = ("import subprocess\n\n"
                 "def listed(root):\n"
                 "    return subprocess.run(['git', '-C', root, 'status', "
                 "'--porcelain'])\n\n"
                 "def rebased(root, project):\n"
                 "    out = subprocess.run(['git', 'ls-files'], cwd=project)\n"
                 "    return _config.git_to_plan(out, root, project, cwd=project)\n\n"
                 "def quiet(root):\n"
                 "    return subprocess.run(['git', '-C', root, 'rev-parse', "
                 "'HEAD'])\n")
        bare = scan_with(probe, ())
        excused = scan_with(probe, (("audit-lookup.py", "listed",
                                     "single base, never meets a plan entry"),))
        check("gb3 %s (a listing call is named unless its function calls the "
              "pair or has a row with a reason, and a call listing no path is "
              "never named: %r / %r)"
              % (GIT_PATH_BASE_CLAUSE, _named_sites(bare), excused),
              _named_sites(bare) == ["audit-lookup.py:listed"] and excused == [])

        empty = scan_with(probe, (("audit-lookup.py", "listed", "  "),))
        check("gb4 %s (an empty exempt reason does not excuse the call and is "
              "itself reported: %r)" % (GIT_PATH_BASE_CLAUSE, empty),
              len(empty) == 2
              and _named_sites(empty) == ["audit-lookup.py:listed"] * 2
              and sum("carries no reason" in what for _rel, what in empty) == 1)

        stale = scan_with(probe, (
            ("audit-lookup.py", "listed", "single base"),
            ("audit-lookup.py", "gone", "a function that no longer exists"),
            ("audit-lookup.py", "quiet", "a function making no listing call"),
            ("nowhere.py", "f", "a file the walk never reads")))
        check("gb5 %s (a row naming a function that no longer exists, one "
              "that makes no listing call, and one for an absent file are each "
              "reported as stale: %r)"
              % (GIT_PATH_BASE_CLAUSE, _named_sites(stale)),
              _named_sites(stale) == ["audit-lookup.py:gone",
                                      "audit-lookup.py:quiet", "nowhere.py:f"]
              and all("stale" in what for _rel, what in stale))

        # A `--` WITH NOTHING AFTER IT hands git no path: it closes a revision
        # list so a revision is never read as a pathspec. Anything after it the
        # lint cannot read as a literal - a name, a starred list, a list added on
        # - may hold a path, so it is still a listing.
        revs = ("import subprocess\n\n"
                "def walked(root, rev):\n"
                "    return subprocess.run(['git', '-C', root, 'log', rev, '--'])\n\n"
                "def literal(root):\n"
                "    return subprocess.run(['git', '-C', root, 'log', '--', "
                "'src/a.py'])\n\n"
                "def variable(root, path):\n"
                "    return subprocess.run(['git', '-C', root, 'log', '--', path])\n\n"
                "def starred(root, paths):\n"
                "    return subprocess.run(['git', '-C', root, 'log', '--', "
                "*paths])\n\n"
                "def joined(root, paths):\n"
                "    return subprocess.run(['git', '-C', root, 'log', '--'] "
                "+ paths)\n")
        found = scan_with(revs, ())
        check("gb8 %s (a `--` with NOTHING after it names no path and is not a "
              "listing - the allow direction - while a `--` followed by a "
              "literal path, a variable, a starred list or a list added on is "
              "still named, because the lint cannot know those are empty: %r)"
              % (GIT_PATH_BASE_CLAUSE, _named_sites(found)),
              _named_sites(found) == ["audit-lookup.py:joined",
                                      "audit-lookup.py:literal",
                                      "audit-lookup.py:starred",
                                      "audit-lookup.py:variable"])
        trail = os.path.join(M._output.SCRIPTS_DIR, "manifest", "_commit_trail.py")
        with open(trail, "r", encoding="utf-8") as fh:
            trail_text = fh.read()
        trail_found = scan_with(trail_text, ())
        check("gb9 %s (the real instance: `_commit_trail.task_verdicts` closes "
              "its revision with an empty `--` and, with NO exemption row, is "
              "not named: %r)" % (GIT_PATH_BASE_CLAUSE, trail_found),
              "\"--\"])" in trail_text and trail_found == [])

        # The identity route's own listing: `_same_content_basis` lists the
        # paths differing between a run's head and a merge, and compares them
        # with the identity's recorded paths, which are spelled the plan's way.
        # It is held by the pair and by no row, so a dropped pair is red by name.
        evidence = os.path.join(M._output.SCRIPTS_DIR, "governance",
                                "_evidence_io.py")
        with open(evidence, "r", encoding="utf-8") as fh:
            evidence_text = fh.read()
        own_rows = tuple(r for r in M.GIT_PATH_BASE_EXEMPT
                         if r[0] == "_evidence_io.py")

        def scan_evidence(text):
            with open(os.path.join(sdir, "_evidence_io.py"), "w",
                       encoding="utf-8") as fh:
                fh.write(text)
            return _named_sites(M.git_path_base_violations(
                script_dir=sdir, hooks_dir=hdir, exempt=own_rows))

        held = scan_evidence(evidence_text)
        dropped_text = evidence_text.replace("hc.git_to_plan(", "hc.keep(")
        dropped = scan_evidence(dropped_text)
        check("gb11 %s (`_evidence_io._same_content_basis` lists a diff and "
              "is held by passing each path through the pair, with no "
              "exemption row: as it stands %r, with the pair call dropped "
              "%r)" % (GIT_PATH_BASE_CLAUSE, held, dropped),
              "git_to_plan(" in evidence_text and not own_rows
              and evidence_text.count("hc.git_to_plan(")
              == dropped_text.count("hc.keep(")
              and held == []
              and "_evidence_io.py:_same_content_basis" in dropped)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    rows = M.GIT_PATH_BASE_EXEMPT
    check("gb6 %s (every row of GIT_PATH_BASE_EXEMPT is (basename, function, "
          "reason) with a reason that is not blank: %r)"
          % (GIT_PATH_BASE_CLAUSE, [r[:2] for r in rows if not r[2].strip()]),
          rows and all(len(r) == 3 and all(isinstance(x, str) for x in r)
                       and r[2].strip() for r in rows))

    # The `tree_changed_paths` row is safe only while every reader rebases the
    # listing through `git_to_plan` before a plan entry meets it, which is a
    # fact about its callers - so the caller set is held here, and a new
    # caller turns this red until it is read and named in the row's reason.
    row = [r for r in rows if r[:2] == ("_config.py", "tree_changed_paths")]
    real = _callers_of("tree_changed_paths", _plugin_sources())
    planted = _callers_of("tree_changed_paths", _plugin_sources() + [(
        "planted.py", "def compare(hc, g, entries):\n"
                      "    return set(hc.tree_changed_paths(g)) & set(entries)\n")])
    check("gb7 the callers of `tree_changed_paths` under hooks/ and scripts/ "
          "are exactly the ones its GIT_PATH_BASE_EXEMPT row names, each by "
          "name in its reason, and a planted second caller is reported: real "
          "%r, planted %r" % (real, planted),
          real == list(_TREE_LISTING_READERS) and row
          and all(fn in row[0][2] for _f, fn in real)
          and planted == sorted(real + [("planted.py", "compare")]))

    # The `head_test_texts` row says it is "asked only by proof_cut"; that is a
    # fact about its callers, held the same way. The planted second caller is
    # the mutation this case is there for: a held-caller check that cannot
    # see a new caller would pass on `real` alone.
    head_row = [r for r in rows if r[:2] == ("drive-phase.py", "head_test_texts")]
    head_real = _callers_of("head_test_texts", _plugin_sources())
    head_planted = _callers_of("head_test_texts", _plugin_sources() + [(
        "planted.py", "def compare(root, rels, entries):\n"
                      "    return set(head_test_texts(root, rels)) & set(entries)\n")])
    check("gb10 the callers of `head_test_texts` under hooks/ and scripts/ are "
          "exactly `proof_cut`, which its GIT_PATH_BASE_EXEMPT row names, and a "
          "planted second caller is reported: real %r, planted %r"
          % (head_real, head_planted),
          head_real == [("drive-phase.py", "proof_cut")] and head_row
          and "proof_cut" in head_row[0][2]
          and head_planted == sorted(head_real + [("planted.py", "compare")]))


# The readers of `tree_changed_paths`' raw git-root listing whose rebasing the
# GIT_PATH_BASE_EXEMPT row's reason vouches for.
_TREE_LISTING_READERS = (("_config.py", "declared_git_rels"),)


def _plugin_sources():
    """`[(basename, source)]` for every `.py` under hooks/ and scripts/."""
    out = []
    for top in (M._output.HOOKS_DIR, M._output.SCRIPTS_DIR):
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for filename in sorted(f for f in filenames if f.endswith(".py")):
                with open(os.path.join(dirpath, filename), "r",
                          encoding="utf-8") as fh:
                    out.append((filename, fh.read()))
    return out


def _callers_of(name, sources):
    """Sorted `(basename, function)` of every function calling `name`, bare or
    as an attribute, over `[(basename, source)]`."""
    found = set()
    for filename, source in sources:
        for fn in ast.walk(ast.parse(source)):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                callee = (call.func.attr if isinstance(call.func, ast.Attribute)
                          else getattr(call.func, "id", None))
                if callee == name:
                    found.add((filename, fn.name))
    return sorted(found)


# Every block, in replay order. Most cases here scan the real tree, so the
# file's time is spent in scans rather than in process starts, and one process
# per block lets them run side by side: a full run starts one per block, a few
# at a time, and replays their cases in this order (`_harness.staged_main`).
# `--stage LABEL` runs only the blocks it names, in this process.
# --- one walk per scope, per module, per file: the indexes are the walks -------
# Four lints used to re-walk the same scope, module or file once per question
# asked of it, and now build one index per scope, module or file and look the
# answer up. An index is the optimisation that can be WRONG rather than slow,
# and the way it goes wrong here has one shape: built for the wrong unit - the
# module's index read for a function, the first file's facts read for a second
# file of the same name - so a fact attributed to one scope quietly answers for
# another and a divergence goes quiet. Each fixture below therefore carries one
# POISONED ENTRY: a name, a module or a literal whose answer differs between
# the unit it belongs to and the unit next to it, so an index built for the
# wrong unit returns a different answer than the recomputation does.
_IX_NORMALISED = (
    'def trimmed(ado):\n'
    '    types = ado.get("types") or {}\n'
    '    name = types.get("bug")\n'
    '    return name.strip()\n'
    '\n'
    '\n'
    'def typed(ado):\n'
    '    types = ado.get("types") or {}\n'
    '    name = types.get("task")\n'
    '    return name\n'
    '\n'
    '\n'
    'def lowered(value):\n'
    '    return value.lower().strip()\n')


def _ix_walk_normalisers(scope):
    """`{local: normalisers}` for `scope`, one `ast.walk` per name asked about -
    the shape `_name_normalisers` had before it became a lookup, kept here as
    the independent recomputation the index is compared against."""
    names = set(n.id for n in ast.walk(scope) if isinstance(n, ast.Name))
    out = {}
    for name in sorted(names):
        found = set()
        for node in ast.walk(scope):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in M._TEXT_NORMALISERS
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == name):
                found.add(node.func.attr)
        if found:
            out[name] = frozenset(found)
    return out


def _ix_config_cases(check):
    """The per-scope normaliser index the config-read scan looks locals up in."""
    _ix_tree = ast.parse(_IX_NORMALISED)
    _ix_scopes = [_ix_tree] + [n for n in ast.walk(_ix_tree)
                               if isinstance(n, ast.FunctionDef)]
    _ix_built = [M._scope_normalisers(s) for s in _ix_scopes]
    _ix_walked = [_ix_walk_normalisers(s) for s in _ix_scopes]
    _ix_typed = _ix_scopes[[getattr(s, "name", None)
                            for s in _ix_scopes].index("typed")]
    check("ix1 the per-scope normaliser index equals a recomputation that "
          "walks the scope once per name, for the module AND every function "
          "in it (%d scopes) - and the poisoned entry tells them apart: "
          "`name` is trimmed in `trimmed` and taken as typed in `typed`, so an "
          "index built for the module and read for a function answers "
          "%r where the function's own answer is %r"
          % (len(_ix_scopes), _ix_built[0].get("name"),
             M._scope_normalisers(_ix_typed).get("name")),
          _ix_built == _ix_walked and len(_ix_scopes) == 4
          and _ix_built[0].get("name") == frozenset(["strip"])
          and "name" not in M._scope_normalisers(_ix_typed)
          and _ix_built[0].get("value") == frozenset(["lower"]))

    _ix_reads = M._module_config_reads(
        _ix_tree, frozenset(["ado"]), frozenset(["ado", "types", "bug", "task"]))
    check("ix2 ...and the scan reading through it attributes each read the "
          "normalisers of the scope that holds it: the `task` read in `typed` "
          "is AS TYPED and the `bug` read in `trimmed` is trimmed. An index "
          "built once for the module and handed to every scope makes both "
          "trimmed, and the divergence between two such readers goes quiet: %r"
          % (_ix_reads,),
          ("ado.types.bug", 3, ("strip",)) in _ix_reads
          and ("ado.types.task", 9, ()) in _ix_reads
          and len([r for r in _ix_reads if r[0] == "ado.types.task"]) == 1)

    _ix_poisoned = M._scope_normalisers(_ix_scopes[0])
    _ix_poisoned["name"] = frozenset(["poison"])
    check("ix3 ...and each call builds its OWN index: poisoning one answer "
          "(the cm1 pattern) leaves the next build equal to the recomputation",
          M._scope_normalisers(_ix_scopes[0]) == _ix_walked[0])

    _ix_pair = dict((name, ast.parse(body)) for name, body in _CK3_PAIR)
    _ix_parent = [n for n in ast.walk(_ix_pair["_ado_parent.py"])
                  if isinstance(n, ast.FunctionDef)][0]
    _ix_conv = [n for n in ast.walk(_ix_pair["_ado_conventions.py"])
                if isinstance(n, ast.FunctionDef)][0]
    check("ix4 `_name_normalisers` still answers the ck3 pair, now as a lookup "
          "in the scope's index: `bug_wit` in `inventory` is taken as typed and "
          "`named` in `unparented_types` is trimmed on a LATER line than the "
          "read - %r / %r"
          % (M._name_normalisers(_ix_parent, "bug_wit"),
             M._name_normalisers(_ix_conv, "named")),
          M._name_normalisers(_ix_parent, "bug_wit") == frozenset()
          and M._name_normalisers(_ix_conv, "named") == frozenset(["strip"])
          and M._name_normalisers(_ix_conv, "types") == frozenset())


_IX_LOADER_TREE = (
    ("_loader.py", "def load(name, filename):\n    return name\n\n\n"
                   "def load_script(filename):\n    return filename\n"),
    ("_base.py", "import _loader\n\n\ndef _load(name, filename):\n"
                 "    return _loader.load(name, filename)\n"),
    ("_mid.py", "import _base\n\n_load = _base._load\n"),
    ("_user.py", "from _mid import _load\n\n\ndef f():\n"
                 "    return _load(\"x\", \"_target.py\")\n"),
    ("_target.py", "pass\n"),
    ("_other.py", "pass\n"),
    (os.path.join("a", "_dup.py"),
     "import _loader\n\n\ndef f():\n"
     "    return _loader.load_script(\"_target.py\")\n"),
    (os.path.join("b", "_dup.py"),
     "import _loader as L\n\n\ndef g():\n"
     "    return L.load_script(\"_other.py\")\n"),
)


def _ix_wrapper_cases(check):
    """The per-module loader facts the wrapper map and the runtime scan read."""
    _ix_root = tempfile.mkdtemp(prefix="audit-deps-ix-")
    try:
        for _name, _body in _IX_LOADER_TREE:
            _path = os.path.join(_ix_root, _name)
            if not os.path.isdir(os.path.dirname(_path)):
                os.makedirs(os.path.dirname(_path))
            with open(_path, "w", encoding="utf-8") as _fh:
                _fh.write(_body)
        _ix_modules, _ix_collisions = M._module_files(_ix_root)
        _ix_sib = set(_ix_modules)
        _ix_parsed = []
        _ix_trees = {}
        for _mod in sorted(_ix_modules):
            for _rel, _path in _ix_modules[_mod]:
                with open(_path, "r", encoding="utf-8") as _fh:
                    _tree = ast.parse(_fh.read())
                _ix_parsed.append((_mod, _tree))
                _ix_trees.setdefault(_mod, _tree)
        _ix_facts = [M._loader_facts(t, _ix_sib) for _m, t in _ix_parsed]
        _ix_bad = []
        _ix_plain_map = M._wrapper_map(_ix_trees)
        for (_mod, _tree), _f in zip(_ix_parsed, _ix_facts):
            _mn, _fn = M._loader_names(_tree)
            _want = {"module_names": _mn, "function_names": _fn,
                     "wrappers": M._loader_wrapper_names(_tree, _mn, _fn),
                     "aliases": M._sibling_module_aliases(_tree, _ix_sib),
                     "borrowed": M._borrowed_wrapper_names(
                         _tree, _ix_sib, _ix_plain_map)}
            _got = {"module_names": _f["module_names"],
                    "function_names": _f["function_names"],
                    "wrappers": _f["wrappers"], "aliases": _f["aliases"],
                    "borrowed": M._borrowed_from_facts(_f, _ix_plain_map)}
            if _got != _want:
                _ix_bad.append((_mod, _got, _want))
        check("ix5 the per-module loader facts equal a recomputation through "
              "the one-question helpers, for every parsed file (%d) - the "
              "collision pair `a/_dup` and `b/_dup` each against ITS OWN tree, "
              "since one binds `_loader` plainly and the other as `L`: %r"
              % (len(_ix_parsed), _ix_bad),
              not _ix_bad and len(_ix_parsed) == 8
              and _ix_collisions == ["_dup"])

        _ix_runtime = M._scan_edges_once(_ix_root)[1]
        _ix_recomputed = set()
        for _mod, _tree in _ix_parsed:
            for _loaded in M._runtime_loaded_sibling_names(
                    _tree, _ix_sib, _mod, _ix_plain_map):
                _ix_recomputed.add((_mod, _loaded))
        check("ix6 ...and the scan reading those facts finds the same runtime "
              "edges a recomputation finds, among them the two-hop borrowed "
              "wrapper and BOTH copies of the colliding module - facts keyed "
              "by module name hand `b/_dup` the first copy's loader names and "
              "lose its `L.load_script` edge: %r" % (sorted(_ix_runtime),),
              _ix_runtime == _ix_recomputed
              and M._wrapper_map(_ix_trees, dict(
                  (m, M._loader_facts(t, _ix_sib))
                  for m, t in _ix_trees.items())) == _ix_plain_map
              and sorted(_ix_runtime) == [("_dup", "_other"),
                                          ("_dup", "_target"),
                                          ("_user", "_target")])
    finally:
        shutil.rmtree(_ix_root, ignore_errors=True)


# The fault-shaped tokens below are this scanner's own fixtures, which is what
# `CITATION_SCAN_EXEMPT`'s row for this file is for.
_IX_CITING = (
    '"""Module doc.\n\nF21 is the module docstring\'s citation.\n"""\n'
    '\n'
    '\n'
    'class Holder(object):\n'
    '    """F22 in a class docstring."""\n'
    '\n'
    '    def method(self):\n'
    '        """F23 in a nested method docstring."""\n'
    '        if self:\n'
    '            "F24 first in an if body is no docstring"\n'
    '        return "F25 in a returned message"\n'
    '\n'
    '\n'
    'def _cases(check, expect):\n'
    '    check("F26 a fault-shaped LABEL is the case id, exempt", True)\n'
    '    check("zz1 this label cites F27 mid message", True)\n'
    '    check("zz2 formatted, citing F28 %r" % ("F29 data",), True)\n'
    '    expect("F30 handed to another helper", True)\n')


def _ix_citation_cases(check):
    """The per-file literal index the three citation readers share."""
    _ix_tree = ast.parse(_IX_CITING)
    _ix_index = M._literal_index(_ix_tree)
    _ix_strings = [n for n in ast.walk(_ix_tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    check("ix7 the per-file literal index equals the recomputation each reader "
          "used to make for itself - the docstring nodes, the check-label "
          "nodes and every string literal in walk order - over a file whose "
          "poisoned entries sit one step from a claim: a string first in an "
          "`if` body (no docstring), a fault-shaped LABEL (claimed, exempt) "
          "and a label handed to a helper not named `check` (unclaimed)",
          _ix_index["doc"] == M._docstring_constant_ids(_ix_tree)
          and _ix_index["label"] == M._check_label_constant_ids(_ix_tree)
          and [id(n) for n in _ix_index["strings"]]
          == [id(n) for n in _ix_strings]
          and len(_ix_index["doc"]) == 3 and len(_ix_index["label"]) == 3)

    _ix_pairs = (
        ("docstring", M._py_docstring_citations),
        ("label", M._check_label_citations),
        ("other", M._py_other_literal_citations))
    _ix_text = dict((k, f(_IX_CITING)) for k, f in _ix_pairs)
    _ix_tree_form = dict((k, f(_IX_CITING, _ix_index)) for k, f in _ix_pairs)
    check("ix8 ...and each reader answers the same from the shared index as "
          "from the text it parses itself, with every reader finding "
          "something, so a reader the index starved would show: %r"
          % (_ix_tree_form,),
          _ix_text == _ix_tree_form
          and [t for _l, t in _ix_text["docstring"]] == ["F21", "F22", "F23"]
          and [t for _l, t in _ix_text["label"]] == ["F27", "F28"]
          and sorted(t for _l, t in _ix_text["other"])
          == ["F24", "F25", "F29", "F30"])

    _ix_tmp = tempfile.mkdtemp(prefix="audit-deps-ix-rc-")
    _ix_parses = []
    _ix_real_parse = ast.parse

    def _ix_counting_parse(source, *args, **kwargs):
        _ix_parses.append(1)
        return _ix_real_parse(source, *args, **kwargs)

    try:
        with open(os.path.join(_ix_tmp, ".gitignore"), "w",
                  encoding="utf-8") as _fh:
            _fh.write("__pycache__/\n")
        for _name in ("one.py", "two.py"):
            with open(os.path.join(_ix_tmp, _name), "w", encoding="utf-8") as _fh:
                _fh.write(_IX_CITING)
        ast.parse = _ix_counting_parse
        try:
            _ix_hits = M.register_citation_violations(_ix_tmp)
        finally:
            ast.parse = _ix_real_parse
        check("ix9 ...and the file walk parses each `.py` ONCE and hands the "
              "tree to all three readers (%d parse(s) for 2 files), finding "
              "the same nine citations in each copy: %d hit(s)"
              % (len(_ix_parses), len(_ix_hits)),
              len(_ix_parses) == 2
              and sorted(t for r, _l, t in _ix_hits if r == "one.py")
              == sorted(t for r, _l, t in _ix_hits if r == "two.py")
              and len([h for h in _ix_hits if h[0] == "one.py"]) == 9)
    finally:
        shutil.rmtree(_ix_tmp, ignore_errors=True)


_IX_DICT_TREE = (
    ("producer.py",
     'def make():\n'
     '    return {"a": 1}\n'
     '\n'
     '\n'
     'def other():\n'
     '    return {"b": 2}\n'),
    ("consumer.py",
     'import producer\n'
     '\n'
     'row = producer.other()\n'
     '\n'
     '\n'
     'def outer():\n'
     '    row = producer.make()\n'
     '\n'
     '    def inner():\n'
     '        row = producer.other()\n'
     '        return row.get("b")\n'
     '    return row.get("a"), row.get("c"), inner()\n'),
)


def _ix_dict_cases(check):
    """The per-scope index the dict-key contract scan reads every round."""
    _ix_root = _ck_tree(_IX_DICT_TREE)
    try:
        _ix_none = os.path.join(_ix_root, "no-hooks-here")
        _ix_scan = M._contract_scan(_ix_root, _ix_none)["scan"]
        _ix_bad = []
        _ix_scopes = 0
        for _rel in sorted(_ix_scan["trees"]):
            for _owner, _scope in M._scopes_of(_ix_scan, _rel):
                _ix_scopes += 1
                _built = M._scope_index(_ix_scan, _rel, _scope)
                _fresh = M._build_scope_index(_ix_scan, _rel, _scope)
                _body = _scope.body
                _nodes = [id(n) for n in M._scope_nodes(_body)]
                if (_built != _fresh
                        or [id(n) for n in _built["nodes"]] != _nodes):
                    _ix_bad.append((_rel, _owner))
        _ix_outer = [s for o, s in M._scopes_of(_ix_scan, "consumer.py")
                     if o == "outer"][0]
        _ix_outer_rows = M._scope_index(_ix_scan, "consumer.py",
                                        _ix_outer)["assigned"].get("row", [])
        check("ix10 the per-scope dict-key index equals a fresh build for every "
              "scope of the fixture (%d), each over that scope's OWN nodes - "
              "and the poisoned entry holds: `row` is bound in the module, in "
              "`outer` and in the `inner` nested inside it, and `outer`'s "
              "index carries its own one binding (%d), not the nested one or "
              "the module's: %r" % (_ix_scopes, len(_ix_outer_rows), _ix_bad),
              not _ix_bad and _ix_scopes == 6 and len(_ix_outer_rows) == 1)

        _ix_key = sorted(_ix_scan["index"])[0]
        _ix_scan["index"][_ix_key] = {"poison": True}
        _ix_seen = [(M._scope_index(_ix_scan, _rel, _s),
                     M._build_scope_index(_ix_scan, _rel, _s))
                    for _rel in sorted(_ix_scan["trees"])
                    for _o, _s in M._scopes_of(_ix_scan, _rel)]
        check("ix11 ...and the index is the one the scan READS: the poisoned "
              "entry is what the next lookup of its scope returns, while every "
              "other scope (%d) still answers its own fresh build - a memo "
              "whose key never matched would rebuild instead and pass every "
              "case above, and one keyed by module would poison its siblings"
              % (len(_ix_seen) - 1,),
              len(_ix_seen) == _ix_scopes
              and len([b for b, _f in _ix_seen if b == {"poison": True}]) == 1
              and len([b for b, f in _ix_seen if b == f]) == _ix_scopes - 1)

        _ix_picture = M.dict_key_contracts(_ix_root, _ix_none)
        check("ix12 ...and the contract scan reading it attributes each read "
              "to its own scope's binding: `row.get(\"c\")` in `outer` is the "
              "one finding and names only `a` as carried - an index built for "
              "the module, or walked into `inner`, would carry no key or both: "
              "%r" % (_ix_picture["findings"],),
              len(_ix_picture["findings"]) == 1
              and _ix_picture["findings"][0][0] == "consumer.py:12"
              and _ix_picture["findings"][0][1].endswith("carry is a")
              and _ix_picture["reads"] == 3)
    finally:
        shutil.rmtree(_ix_root, ignore_errors=True)


# --- sp: a pointer to a numbered step names a step its document holds -----------
# Every pointer these fixtures hold is BUILT by `_sp`, never written out: the lint
# reads this file too, and a fixture pointer spelled as a literal would be a
# pointer into a document the real tree does not keep - which the scan reports,
# correctly, against this suite.
_SP_WORD = "st" + "ep"


def _sp(doc, steps, word=_SP_WORD):
    """`<doc> step <steps>` - one pointer, assembled so the source holds none."""
    return "%s %s %s" % (doc, word, steps)


def _sp_of(steps, doc):
    """`step <steps> of <doc>` - the other word order a pointer is written in."""
    return "%s %s of %s" % (_SP_WORD, steps, doc)


_SP_GUIDE = (
    "# Guide\n"
    "\n"
    "## Do the thing\n"
    "\n"
    "1. a. First half.\n"
    "   b.–c. Second half, one item for two letters.\n"
    "2. **Second.**\n"
    "     a. sub a\n"
    "     b. sub b\n"
    "3. Third.\n"
    "4b. A late insert with no plain 4 before it.\n"
    "\n"
    "```bash\n"
    "7. not a step - it sits in a fence\n"
    "```\n"
    "\n"
    "## 5. Synthesis\n"
    "\n"
    "1. one\n"
    "2. two\n")

_SP_HEADED = (
    "## 0. Preflight\n"
    "### 1. Transport, and 2. identity\n"
    "### 3.5 Workspace\n"
    "## Notes\n"
    "1. only\n")


def _step_pointer_cases(check):
    """Which steps a document holds, which pointers a text carries, and the
    lint that joins the two over a derived tree."""
    check("sp1 a document's steps are its top-level list items, the letters "
          "nested under one (a lettered range included), a lettered top-level "
          "item WITHOUT the plain number, and `<heading>.<item>` under a "
          "numbered heading - while a list inside a fence is code, not a step, "
          "and no letter or number the document never wrote is invented: %r"
          % (sorted(M._md_steps(_SP_GUIDE)),),
          M._md_steps(_SP_GUIDE) == frozenset(
              ("1", "1a", "1b", "1c", "2", "2a", "2b", "3", "4b", "5",
               "5.1", "5.2")))
    check("sp1b a numbered HEADING is a step, two of them in one heading "
          "included, and a decimal heading is held whole: %r"
          % (sorted(M._md_steps(_SP_HEADED)),),
          M._md_steps(_SP_HEADED) == frozenset(("0", "1", "2", "3.5")))
    _sp_text = "\n".join((
        "see `%s` for it" % _sp("reference/guide.md", "2b"),
        "the `guide.md`'s %s %s, possessive" % (_SP_WORD, "4c"),
        "# read `guide.md`",
        "# %s 9 first, wrapped onto a comment line" % _SP_WORD,
        "and %s, a list" % _sp("guide.md", "3, 3b and 5.1", _SP_WORD + "s"),
        "and %s, a range" % _sp("guide.md", "1a–1c", _SP_WORD + "s"),
        "the retry %s prescribes" % _sp_of("2", "`guide.md`"),
        "guide.md, and %s 3 of the run: no pointer at all" % _SP_WORD,
    ))
    _sp_found = M._step_pointers(_sp_text)
    check("sp2 every shape a pointer is written in is read, at the line its "
          "document is named on - backticked, possessive, wrapped across a "
          "comment leader, a comma list, a lettered range expanded letter by "
          "letter, and the `step N of <doc>` order - while a step number with "
          "no document beside it is no pointer: %r" % (_sp_found,),
          _sp_found == [
              (1, "reference/guide.md", "2b"), (2, "guide.md", "4c"),
              (3, "guide.md", "9"), (5, "guide.md", "3"),
              (5, "guide.md", "3b"), (5, "guide.md", "5.1"),
              (6, "guide.md", "1a"), (6, "guide.md", "1b"),
              (6, "guide.md", "1c"), (7, "guide.md", "2")])
    # The word is read in any case: a docstring here writes it in capitals as
    # often as not, and a reader that knew only the lowercase spelling let
    # those pointers rot unread. The last line is the over-fire guard - a
    # capitalised step with no document beside it is still no pointer.
    _sp_up_word = _SP_WORD.upper()
    _sp_upper = M._step_pointers("\n".join((
        "the `guide.md`'s %s %s, possessive" % (_sp_up_word, "4c"),
        "and %s, a list" % _sp("guide.md", "3 and 5.1", _sp_up_word + "S"),
        "the retry %s 2 of `guide.md` prescribes" % _SP_WORD.capitalize(),
        "guide.md, and %s 3 of the run: no pointer at all" % _sp_up_word,
    )))
    check("sp2c the step word is read in ANY case - capitals, plural capitals "
          "and a capitalised `Step N of <doc>` - while a capitalised step with "
          "no document beside it is still no pointer: %r" % (_sp_upper,),
          _sp_upper == [
              (1, "guide.md", "4c"), (2, "guide.md", "3"),
              (2, "guide.md", "5.1"), (3, "guide.md", "2")])

    _sp_root = tempfile.mkdtemp(prefix="audit-deps-sp-")
    try:
        os.makedirs(os.path.join(_sp_root, "reference"))
        _sp_files = {
            ".gitignore": "__pycache__/\n",
            "reference/guide.md": _SP_GUIDE,
            "mod.py": "\n".join((
                '"""Module doc."""',
                "# held: `%s`" % _sp("reference/guide.md", "2b"),
                "# not held: `%s`" % _sp("guide.md", "2c"),
                "# no such document: `%s`" % _sp("nowhere.md", "1"),
                "X = 1", "")),
            "notes.md": "`guide.md`\n%s 9 wrapped, and not held\n" % _SP_WORD,
            "CHANGELOG.md": "- shipped: `%s` at the time\n" % _sp("guide.md", "8"),
        }
        for _rel, _body in _sp_files.items():
            with open(os.path.join(_sp_root, _rel.replace("/", os.sep)), "w",
                      encoding="utf-8") as fh:
                fh.write(_body)
        _sp_hits = M.step_pointer_violations(_sp_root)
        _sp_keys = sorted((r, ln, p) for r, ln, p, _why in _sp_hits)
        check("sp3 END TO END: the derived walk convicts the pointer to a step "
              "its document does not hold, in a module comment and wrapped in a "
              "document, and the pointer naming no document this tree keeps - "
              "and NOTHING ELSE, so the held pointer is quiet: %r" % (_sp_hits,),
              _sp_keys == [
                  ("mod.py", 3, "guide.md %s 2c" % _SP_WORD),
                  ("mod.py", 4, "nowhere.md %s 1" % _SP_WORD),
                  ("notes.md", 1, "guide.md %s 9" % _SP_WORD)])
        _sp_why = dict(((r, ln), w) for r, ln, _p, w in _sp_hits)
        check("sp3b each finding says what is wrong with it in words a reader "
              "can act on - the document's path and that it holds no such step, "
              "or that no kept document has the name: %r" % (_sp_why,),
              "reference/guide.md" in _sp_why.get(("mod.py", 3), "")
              and "holds no" in _sp_why.get(("mod.py", 3), "")
              and "no document" in _sp_why.get(("mod.py", 4), ""))
        check("sp4 the scan's own exemption rows hold: released history in "
              "`CHANGELOG.md` was true of the release that shipped it, so its "
              "pointer is not convicted - while the same tree read with NO rows "
              "does convict it, so the quiet is the table's and not a blind spot",
              not [h for h in _sp_hits if h[0] == "CHANGELOG.md"]
              and [h for h in M.step_pointer_violations(_sp_root, ())
                   if h[0] == "CHANGELOG.md"])
    finally:
        shutil.rmtree(_sp_root, ignore_errors=True)

    _sp_up_root = tempfile.mkdtemp(prefix="audit-deps-sp-up-")
    try:
        os.makedirs(os.path.join(_sp_up_root, "reference"))
        _sp_up_files = {
            ".gitignore": "__pycache__/\n",
            "reference/guide.md": _SP_GUIDE,
            "upper.py": "\n".join((
                '"""Module doc."""',
                "",
                "def f():",
                '    """Held, in capitals: `%s`.' % _sp(
                    "reference/guide.md", "2b", _sp_up_word),
                "",
                "    Not held, in capitals: the `guide.md`'s %s 4c." % _sp_up_word,
                '    """',
                "    return 1", "")),
        }
        for _rel, _body in _sp_up_files.items():
            with open(os.path.join(_sp_up_root, _rel.replace("/", os.sep)), "w",
                      encoding="utf-8") as fh:
                fh.write(_body)
        _sp_up_hits = M.step_pointer_violations(_sp_up_root)
        _sp_up_keys = sorted((r, ln, p.lower()) for r, ln, p, _why in _sp_up_hits)
        check("sp3c END TO END in capitals: a docstring's `STEP 4c` pointer to a "
              "document holding no step 4c is convicted, and the held capitalised "
              "pointer beside it is quiet: %r" % (_sp_up_hits,),
              _sp_up_keys == [
                  ("upper.py", 6, "guide.md %s 4c" % _SP_WORD)])
    finally:
        shutil.rmtree(_sp_up_root, ignore_errors=True)

    _sp_real = M.step_pointer_violations()
    check("sp5 THE GATE: no pointer anywhere in the real tree names a step its "
          "document does not hold, or a document the tree does not keep: %r"
          % (_sp_real,),
          _sp_real == [])


# The owner-evidence fixture: a table module, a reader that asks the predicate,
# a bookkeeping reader of an action the table does not hold, and an empty hooks
# directory. Each case below adds one file or swaps the table.
_OE_TABLE = ('OWNER_EVIDENCE = {\n'
             '    "risk.confirmed": ("rrc", ("reader.confirmed",)),\n'
             '}\n')
_OE_JOURNAL = ('CONFIRMED = "risk.confirmed"\n%s\n\n'
               'def owner_row(row, actions):\n'
               '    actor = row.get("actor") or {}\n'
               '    return actor.get("kind") == "owner"\n')
_OE_READER = ('import _journal_io\n\nRISK = "risk.confirmed"\n\n\n'
              'def confirmed(rows):\n'
              '    return [r for r in rows if _journal_io.owner_row(r, RISK)]\n\n\n'
              'def reopened(rows):\n'
              '    return [r for r in rows if r.get("action") == "task.reopen"]\n')


def _oe_run(table=_OE_TABLE, extra=()):
    """`owner_evidence_drift` over a fixture tree holding the table module,
    the reader and `extra` `(name, source)` files; returns the findings as
    text, one per line."""
    root = _ck_tree((("_journal_io.py", _OE_JOURNAL % (table,)),
                     ("reader.py", _OE_READER)) + tuple(extra))
    hooks = os.path.join(root, "no-hooks-here")
    try:
        return "\n".join("%s: %s" % pair
                         for pair in M.owner_evidence_drift(root, hooks))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _owner_evidence_cases(check):
    """Every reader of owner evidence is held to `_journal_io.OWNER_EVIDENCE`,
    and every row of it to a reader that checks the writer."""
    real = M.owner_evidence_drift()
    import _journal_io as _oe_jio
    check("oe1 THE GATE: every reader of owner evidence in the real tree is a "
          "row's reader and asks owner_row, and every row's readers are "
          "defined and ask it - over a table that holds rows: %r" % (real,),
          real == [] and len(_oe_jio.OWNER_EVIDENCE) > 1)
    clean = _oe_run()
    check("oe2 THE TWIN: a fixture whose one reader asks owner_row for its "
          "row's action, beside a bookkeeping reader and the table module's "
          "own kind check, is quiet: %r" % (clean,), clean == "")
    new = _oe_run(extra=(("bypass.py", (
        "import _journal_io\n\n\ndef armed(rows):\n"
        "    return [r for r in rows\n"
        "            if _journal_io.owner_row(r, \"release.bypass\")]\n")),))
    check("oe3 a new reader of a new kind of owner evidence, added with no "
          "table row, is named twice - as a reader no row lists and for the "
          "action the table does not hold: %r" % (new,),
          new.count("bypass.armed asks owner_row and no OWNER_EVIDENCE row "
                    "names it") == 1
          and new.count("for 'release.bypass', which OWNER_EVIDENCE does not "
                        "hold") == 1 and new.count("\n") == 1)
    orphan = _oe_run(table=(
        'OWNER_EVIDENCE = {\n'
        '    "risk.confirmed": ("rrc", ("reader.confirmed",)),\n'
        '    "owner.prompt": ("hook", ()),\n'
        '    "risk.standing.armed": ("hook", ("reader.gone",)),\n'
        '    "review.diverges.armed": ("hook", ("reader.reopened",)),\n'
        '}\n'))
    check("oe4 a row with no reader, a row naming a reader the tree does not "
          "define, and a row naming a reader that does not ask owner_row are "
          "each named: %r" % (orphan,),
          "row 'owner.prompt' names no reader" in orphan
          and "names reader reader.gone, which the scanned tree does not "
              "define" in orphan
          and "names reader reader.reopened, which does not ask owner_row"
              in orphan and orphan.count("\n") == 2)
    bare = _oe_run(extra=(("bare.py", (
        "import _journal_io\n\nRISK = \"risk.confirmed\"\n\n\n"
        "def by_name(rows):\n"
        "    return [r for r in rows if r.get(\"action\") == RISK]\n\n\n"
        "def by_module(rows):\n"
        "    return [r for r in rows\n"
        "            if str(r.get(\"action\") or \"\") in "
        "(_journal_io.CONFIRMED,)]\n")),))
    check("oe5 a reader that counts a table action by name without asking "
          "owner_row is named - the action spelled by this module's own "
          "constant and by the table module's: %r" % (bare,),
          bare.count("reads owner-evidence action risk.confirmed by name "
                     "without asking owner_row") == 2
          and "bare.by_name" in bare and "bare.by_module" in bare)
    hand = _oe_run(extra=(("hand.py", (
        "def owner_said(row):\n"
        "    return (row.get(\"actor\") or {}).get(\"kind\") == \"owner\"\n")),))
    check("oe6 a function outside the table module comparing an actor's kind "
          "with the owner word by hand is named, once: %r" % (hand,),
          hand.count("hand.owner_said compares an actor kind with 'owner' by "
                     "hand") == 1 and hand.count("\n") == 0)
    blind = _oe_run(table="OTHER = {}\n")
    check("oe7 a tree whose table module defines no table is reported blind, "
          "not clean: %r" % (blind,),
          "defines no OWNER_EVIDENCE - this rule is blind, not clean" in blind)
    book = _oe_run(extra=(("book.py", (
        "TASK_REOPEN = \"task.reopen\"\n\n\n"
        "def reopens(rows):\n"
        "    return [r for r in rows if r.get(\"action\") == TASK_REOPEN]\n")),))
    check("oe8 THE TWIN of oe5: a reader counting an action the table does "
          "not hold, by name and without owner_row - the trail's bookkeeping - "
          "is quiet: %r" % (book,), book == "")
    _owner_decides_cases(check)


# A reader whose `owner_row` call is not what decides: the call's answer
# thrown away beside a by-name filter, and a call asked of a literal row that
# can never match, beside the same filter. The table holds the fixture's own
# reader and two named here, one of which no file defines.
_OE_BARE = ("import _journal_io\n\nRISK = \"risk.confirmed\"\n\n\n"
            "def confirmed(rows):\n"
            "    out = []\n"
            "    for row in rows:\n"
            "        _journal_io.owner_row(row, RISK)\n"
            "        if row.get(\"action\") != RISK:\n"
            "            continue\n"
            "        out.append(row)\n"
            "    return out\n")
_OE_DEAD = ("import _journal_io\n\nRISK = \"risk.confirmed\"\n\n\n"
            "def confirmed(rows):\n"
            "    return [r for r in rows\n"
            "            if _journal_io.owner_row({}, RISK)\n"
            "            or r.get(\"action\") == RISK]\n")
# A grant table spelled by the reader itself, unpacked at run time: the
# second position names the table's action, the third an action it does not.
_OE_UNPACKED = ("import _journal_io\n\n"
                "GRANTS = {\"g\": (\"#arm\", \"risk.confirmed\", \"risk.used\")}\n\n\n"
                "def confirmed(rows, grant):\n"
                "    _kw, armed_action, used_action = GRANTS[grant]\n"
                "    held = [r for r in rows\n"
                "            if _journal_io.owner_row(r, armed_action)]\n"
                "    uses = [r for r in rows if r.get(\"action\") == used_action]\n"
                "    return ([r for r in held if r.get(\"action\") == armed_action],\n"
                "            uses)\n")
# Every shape a deciding call takes, and the unpacked name of a position the
# table does not hold compared by hand: all quiet.
_OE_DECIDING = ("import _journal_io\n\nRISK = \"risk.confirmed\"\n"
                "GRANTS = {\"g\": (\"#arm\", \"risk.confirmed\", \"risk.used\")}\n\n\n"
                "def confirmed(rows, grant):\n"
                "    _kw, armed_action, used_action = GRANTS[grant]\n"
                "    uses = [r for r in rows if r.get(\"action\") == used_action]\n"
                "    kept = list(filter(\n"
                "        lambda r: _journal_io.owner_row(r, RISK), rows))\n"
                "    if not any(_journal_io.owner_row(r, armed_action)\n"
                "               for r in rows):\n"
                "        return [], kept, uses\n"
                "    out = []\n"
                "    for row in rows:\n"
                "        ok = _journal_io.owner_row(row, RISK)\n"
                "        if not ok:\n"
                "            continue\n"
                "        out.append(row)\n"
                "    return out, kept, uses\n\n\n"
                "def one(row):\n"
                "    return _journal_io.owner_row(row, RISK)\n")
_OE_TABLE_TWO = ('OWNER_EVIDENCE = {\n'
                 '    "risk.confirmed": ("rrc", ("reader.confirmed", '
                 '"probe.confirmed", "probe.one")),\n'
                 '}\n')


def _owner_decides_cases(check):
    """`owner_row`'s answer has to be what decides: a call whose answer is
    discarded, or asked of a literal row, holds nothing, and an action read by
    hand against a name bound from owner-evidence actions skips the writer."""
    bare = _oe_run(table=_OE_TABLE_TWO, extra=(("probe.py", _OE_BARE),))
    check("oe9 a reader that asks owner_row as a bare statement and then "
          "filters by the action alone is named for the discarded answer and "
          "for the by-name read, once each: %r" % (bare,),
          bare.count("probe.confirmed asks owner_row and discards the "
                     "answer") == 1
          and bare.count("probe.confirmed reads owner-evidence action "
                         "risk.confirmed by name without asking owner_row") == 1
          and "names reader probe.one, which the scanned tree does not "
              "define" in bare and bare.count("\n") == 2)
    dead = _oe_run(table=_OE_TABLE_TWO, extra=(("probe.py", _OE_DEAD),))
    check("oe10 a reader whose owner_row call is asked of a literal row, beside "
          "a by-name filter, is named for the literal row and the by-name read, "
          "once each: %r" % (dead,),
          dead.count("probe.confirmed asks owner_row of a literal row") == 1
          and dead.count("probe.confirmed reads owner-evidence action "
                         "risk.confirmed by name without asking owner_row") == 1
          and dead.count("\n") == 2)
    unpacked = _oe_run(table=_OE_TABLE_TWO,
                       extra=(("probe.py", _OE_UNPACKED),))
    check("oe11 an action compared by hand with a name unpacked at run time "
          "from a table position holding an owner-evidence action is named, "
          "and the position holding another action is not: %r" % (unpacked,),
          unpacked.count("probe.confirmed compares a row's action with "
                         "armed_action, bound from owner-evidence actions") == 1
          and "used_action" not in unpacked and unpacked.count("\n") == 1)
    quiet = _oe_run(table=_OE_TABLE_TWO, extra=(("probe.py", _OE_DECIDING),))
    check("oe12 THE TWIN of oe9-oe11: owner_row in a filter's lambda, an any() "
          "over a generator, a name assigned and then tested, a returned "
          "predicate, and a non-owner table position compared by hand, are "
          "quiet: %r" % (quiet,), quiet == "")


STAGES = (
    ("dg-graph", "_layer_graph_cases"),
    ("dg-guide", "_guide_cases"),
    ("dg-boundary", "_boundary_cases"),
    ("dg-hook-prose", "_hook_plan_and_prose_cases"),
    ("dg-citation", "_citation_cases"),
    ("dg-scan-memo", "_scan_memo_cases"),
    ("dg-config-memo", "_config_memo_cases"),
    ("dg-config-key", "_config_key_cases"),
    ("dg-dict-key", "_dict_key_cases"),
    ("dg-writer", "_writer_cases"),
    ("dg-plan-writer", "_plan_writer_cases"),
    ("dg-git-path-base", "_git_path_base_cases"),
    ("dg-step-pointer", "_step_pointer_cases"),
    ("dg-owner-evidence", "_owner_evidence_cases"),
)


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "deps-stages-"))
