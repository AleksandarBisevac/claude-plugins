#!/usr/bin/env python3
"""
The cases for `_journal_io.py` — the audit trail library, and the boundary that made it one.

`audit-journal.py`'s own cases live in `test_audit_journal.py` and run over these
same functions through that command's aliases; they are not repeated here. What
this file asserts is what that suite structurally cannot: that there is ONE
implementation of the row shape and the chain, that `audit-journal.py` re-exports
rather than copies, and that the module is small enough to be what
`hooks/_config.py` loads on every tool call — which was half the reason it came
down to layer 1.

THE MONKEYPATCH LESSON LIVES NEXT DOOR AND IS WORTH KNOWING HERE TOO. k5-k8 in
`test_audit_journal.py` swap `_git_anchor_finding` for a counting stub. The stub
has to be installed on the module that DEFINES `verify` — this one — because
`verify` looks the name up as a global of its own module. It was installed on the
command instead when the split happened, k5 (which asserts an empty call list)
went green while measuring nothing, and k6 (which asserts a non-empty one) is what
caught it. That is the second time the same bug has happened to that pair.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import errno
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (posix_rel: the one path spelling)
import _loader                                     # noqa: E402
import _journal_io as M                            # noqa: E402
import _excerpt                                    # noqa: E402

_CMD = _loader.load_script("audit-journal.py", modname="audit_journal_boundary")


# --- what the re-export list must hold, derived rather than remembered --------
def _module_consts_and_funcs(tree):
    """({public module-level constant names}, {name: FunctionDef}) for a module.

    MODULE LEVEL ONLY -- `tree.body`, not `ast.walk`. A name bound inside a
    function is a local with a different lifetime, and folding the two together
    would call a three-line loop variable part of the row's shape."""
    consts, funcs = set(), {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and not tgt.id.startswith("_"):
                    consts.add(tgt.id)
        elif isinstance(node, ast.FunctionDef):
            funcs[node.name] = node
    return consts, funcs


def _scripts_modules(root=None):
    """Every `.py` under `scripts/`, wherever it sits.

    Goes through `_output.lint_py_files()`, the walk that skips the loader's probe
    directories, so a probe file that is planted and removed is never listed here.
    `root` is a seam for the case that plants one."""
    return sorted(path for _rel, path in
                  _output.lint_py_files(root if root is not None
                                        else _harness.SCRIPTS_DIR))


def _journal_append_sites(path):
    """[(lineno, name)] for every JOURNAL append in `path`, and for no list.

    THE ARITY IS THE DISCRIMINATOR, not the name. `list.append` takes exactly one
    argument and a journal append takes `(project, entry)`, so a call to `append`,
    `_append` or `append_from_cli` carrying two or more arguments is one of these
    and a one-argument call never is. A name test alone would call every list in
    the tree a journal writer; pw7 is the case that says this one does not."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    sites = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or len(node.args) < 2:
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            name = func.attr
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        if name in _JOURNAL_APPENDS:
            sites.append((node.lineno, name))
    return sites


# Every journal append's name, the `_why` siblings included: a writer that
# appended only through a sibling this walk did not know would drop out of
# pw6 - and its anchors - without anyone removing it.
_JOURNAL_APPENDS = ("append", "_append", "append_from_cli", "append_why",
                    "append_from_cli_why")
# The appends that file the write guard's claim themselves.
_CLAIMING_APPENDS = ("append_from_cli", "append_from_cli_why")


def _names_used(path):
    """Every identifier a module NAMES, plus the strings it hands `getattr`.

    PROSE IS EXCLUDED ON PURPOSE and that is the whole reason this reads the AST:
    a docstring saying a file leaves a claim is not a file leaving one, and every
    writer this rule is about explains itself in prose. `getattr` is in because
    `_panel_write` reaches its recorder through one - an older journal module has
    no `record_plugin_write`, and that miss is the fail-soft branch."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id == "getattr" and len(node.args) >= 2
              and isinstance(node.args[1], ast.Constant)
              and isinstance(node.args[1].value, str)):
            used.add(node.args[1].value)
    return used


def _unclaimed_journal_writers(owner):
    """Journal appends under `scripts/` that leave the write guard nothing to
    subtract, as `path:line`. Also returns every site it derived, so an empty
    finding list cannot be read as "all clear" by a walk that found nothing.

    THE RULE: a journal append puts its file into `git status`, and
    `guard-bash-writes` reports a journal file no writer claimed as a shell write
    into the append-only trail. So a site is settled when it goes through
    `append_from_cli`, or when the file files the claim by hand - which
    `audit-journal.py` does because it needs the ROW that only the raising
    `_append` returns, and `_panel_write` does under the panel's own key. `owner`
    is where both entry points are defined and is settled by definition."""
    findings, sites = [], []
    for path in _scripts_modules():
        found = _journal_append_sites(path)
        if not found:
            continue
        sites.extend((path, line, name) for line, name in found)
        if os.path.basename(path) == owner:
            continue
        claims = "record_plugin_write" in _names_used(path)
        for line, name in found:
            if name not in _CLAIMING_APPENDS and not claims:
                findings.append("%s:%d" % (os.path.basename(path), line))
    return findings, sites


def _row_shape_constants(path, root="_normalise"):
    """(names, rooted): every public module-level constant of `path` that
    BUILDING A ROW can read, found by walking out from `root` over the module's
    own functions.

    WHY THIS IS DERIVED AT ALL. `audit-journal.py` re-exports the row shape by
    hand and a case pins each LISTED name to be this module's own object -- which
    says nothing about a name nobody listed, so the two files drift and only a
    human notices. Deriving the set means a constant a row can carry and the
    command does not re-export fails a case BY NAME.

    WHERE THE LINE IS DRAWN, and why here: a constant is part of the row's shape
    exactly when producing a row can read it. That takes in the bounds, the
    versions, the allow-lists and the redaction vocabulary a row ends up carrying
    (`OUTSIDE_TOKEN`, `UNNAMED_PROGRAM` are values a row really holds); it leaves
    out the writer-state vocabulary, which names a gitignored scratch file no row
    has ever read, and the file-layout and lock constants, which say where a
    journal lives rather than what a row says.

    `rooted` is False when `root` is GONE from the module -- a rename would
    otherwise narrow the walk to nothing and read as "no constant is missing",
    which is the same lie as an empty filter reporting all clear."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    consts, funcs = _module_consts_and_funcs(tree)
    found, seen, queue = set(), set(), [root]
    while queue:
        name = queue.pop()
        if name in seen or name not in funcs:
            continue
        seen.add(name)
        for read in set(n.id for n in ast.walk(funcs[name])
                        if isinstance(n, ast.Name)):
            if read in consts:
                found.add(read)
            elif read in funcs:
                queue.append(read)
    return sorted(found), root in funcs


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the boundary ---------------------------------------------------------
    _shared = ("ROW_VERSION", "DETAILS_VERSION", "DETAILS_KEYS", "CHANGE_KEYS",
               "MAX_CHANGES", "MAX_VALUE_CHARS", "MAX_DETAILS_BYTES",
               "MAX_SUMMARY_CHARS", "SUMMARY_TRUNCATED", "VALUE_TRUNCATED",
               "OUTSIDE_TOKEN", "UNNAMED_PROGRAM",
               "ENV_SESSION_VAR", "MAX_SESSION_ID_CHARS", "MAX_AGENT_CHARS",
               "ACTOR_KINDS", "WRITER_SESSION_ENV", "WRITER_ROLES", "MAIN_ROLE",
               "DRIVE_ORIGIN_ENV", "DRIVE_ORIGIN_OWNER", "CI_ENV_VARS",
               "ACTOR_ENV_VARS", "process_actor", "actor_kind",
               "MERGE_ACTION", "MERGE_VIA",
               "DEFAULT_DIRNAME", "ARCHIVE_DIRNAME", "DEFAULT_MANIFEST",
               "GENESIS", "LOCK_STALE_SECONDS", "LOCK_WAIT_SECONDS",
               "load_config", "enabled", "journal_dir", "in_journal", "canonical",
               "row_hash", "genesis_prev", "file_hash", "writer_id",
               "env_session_id", "month_of",
               "file_for", "rows_from_text", "read_file", "journal_files",
               "read_all", "writer_of", "session_index",
               "normalise_details", "append", "row_content", "rows_digest",
               "merge_rows", "merge_text", "write_merged", "anchor_verdict",
               "rows_unaccounted",
               "deleted_from_worktree", "tracked_but_gone",
               "gone_finding", "gone_findings",
               "verify", "_normalise", "_append",
               "_git_status_sets", "_git_anchor_finding")

    # Every variable the actor's kind is derived from. Written out rather than
    # read off the module, so `ak0` can say the module's list grew without
    # the suite pinning the new one.
    _actor_vars = ("CLAUDE_CODE_SESSION_ID", "AUDIT_WRITER_SESSION",
                   "AUDIT_DRIVE_ORIGIN", "CI", "GITHUB_ACTIONS", "TF_BUILD")

    def with_env(value, fn, extra=None):
        """Run `fn()` with `$CLAUDE_CODE_SESSION_ID` pinned, then put it back.

        EVERY CASE THAT WRITES A ROW DEPENDS ON THIS VARIABLE, and
        the suite runs both where it is set (inside a Claude Code session) and
        where it is not (CI). A case reading whatever the machine happened to
        export would assert a different shape on each, which is exactly the
        platform-shaped silent pass this repository is arranged against - and it
        is not hypothetical: `r10` went red the moment the field landed, on this
        machine only. `None` pins the variable ABSENT, which is the state every
        case written before the field assumed.

        The other variables `actor.kind` is derived from are pinned ABSENT too,
        unless `extra` names a value for one: CI exports `CI`, a writer session
        exports its marker, and a row's kind would otherwise differ by where the
        suite ran."""
        pinned = dict((n, None) for n in _actor_vars)
        pinned.update(extra or {})
        pinned["CLAUDE_CODE_SESSION_ID"] = value
        held = dict((n, os.environ.get(n)) for n in pinned)

        def put(values):
            for name, val in values.items():
                if val is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = val
        try:
            put(pinned)
            return fn()
        finally:
            put(held)
    _forked = sorted(n for n in _shared
                     if getattr(_CMD, n, None) is not getattr(M, n))
    check("b1 audit-journal.py re-exports all %d shared names as THIS module's "
          "own objects - not one is a second implementation: %r"
          % (len(_shared), _forked), _forked == [])
    _missing = sorted(n for n in _shared if not hasattr(_CMD, n))
    check("b2 ...and every one is actually present on audit-journal.py, so b1 "
          "cannot pass over a list that quietly got shorter: %r" % (_missing,),
          _missing == [])
    check("b3 `verify` is DEFINED here, not merely reachable from here - which "
          "is the fact k5-k8 next door depend on when they install a stub, and "
          "the one that silently stopped being true of `audit-journal.py`",
          M.verify.__module__ == M.__name__
          and _CMD.verify.__module__ == M.__name__)
    check("b4 the subcommands and `main` stayed with the command - what came "
          "down is the trail, not the CLI",
          callable(getattr(_CMD, "main", None)) and not hasattr(M, "main")
          and hasattr(_CMD, "cmd_verify") and not hasattr(M, "cmd_verify"))
    check("b5 ...and neither did argparse. hooks/_config.py resolves this file "
          "by path on every tool call to ask one question (`journal_dir`); an "
          "argument parser it never calls is pure startup cost",
          not hasattr(M, "argparse") and hasattr(_CMD, "argparse"))

    # THE LIST ABOVE IS HAND-WRITTEN, WHICH IS WHAT b1 CANNOT SEE. b1 proves each
    # LISTED name is this module's own object; nothing proved the list named
    # everything, so a release that added a row-shape constant here and did not
    # re-export it left the two files disagreeing with every case still green.
    # b6 derives the row-shape set from THIS module's source instead, so the
    # missing name is reported by name rather than noticed by a reader.
    _derived, _rooted = _row_shape_constants(M.__file__)
    _unexported = sorted(n for n in _derived
                         if getattr(_CMD, n, None) is not getattr(M, n))
    _unlisted = sorted(set(_derived) - set(_shared))
    # The anchors are the guard against the derivation narrowing to nothing: an
    # empty set would satisfy both comparisons above and read as "no constant is
    # missing", which is the failure this whole case exists to stop.
    _anchors = set(["ROW_VERSION", "DETAILS_KEYS", "MAX_VALUE_CHARS",
                    "MAX_SUMMARY_CHARS"])
    check("b6 every public constant `_journal_io` can read while BUILDING a row "
          "is re-exported by audit-journal.py as this module's own object, and "
          "is in the list b1 counts - derived from the source, so a constant "
          "nobody re-exported fails by name. Not re-exported %r, not listed %r, "
          "walk rooted %r, anchors found %r"
          % (_unexported, _unlisted, _rooted,
             sorted(_anchors & set(_derived))),
          _rooted and _unexported == [] and _unlisted == []
          and _anchors <= set(_derived))
    # A DERIVATION THAT TOOK EVERYTHING PUBLIC would pass b6 only by dragging
    # names into the re-export list that have no business there, and this is the
    # case that says so. The writer-state vocabulary is public, is read by this
    # module, and names a gitignored scratch file no ROW has ever carried; the
    # second arm asserts those names still exist, so an exclusion list that had
    # rotted into typos could not pass by excluding nothing.
    _state_vocab = set(["WRITER_TOKEN_FILE", "PLUGIN_WRITE_SIDECAR",
                        "PLUGIN_WRITE_KEY", "MAX_WRITER_KEY_CHARS",
                        "CLI_JOURNAL_WRITER"])
    check("b7 SECOND-DIRECTION CASE: the derivation is NARROW - the writer-state "
          "vocabulary is public and reachable, and stays out of the row shape "
          "because no row reads it: %r" % (sorted(_state_vocab & set(_derived)),),
          not (_state_vocab & set(_derived))
          and _state_vocab <= set(dir(M)))

    # --- where a journal lives (the question the hook asks) -------------------
    tmp = tempfile.mkdtemp(prefix="audit-journal-io-")
    try:
        proj = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(proj, "docs", "audit"))
        cfg = {"manifestPath": "docs/audit/audit-plan.json"}
        check("d1 the journal sits beside the manifest, derived rather than "
              "hardcoded - a repo that moved its plan must not leave the record "
              "of it somewhere else",
              M.journal_dir(proj, cfg)
              == os.path.join(proj, "docs", "audit", "journal"))
        check("d2 journal.dir overrides it",
              M.journal_dir(proj, {"journal": {"dir": "trail"}})
              == os.path.join(proj, "trail"))
        check("d3 enabled defaults true, an explicit false is honoured, and a "
              "NON-BOOL is ignored rather than trusted",
              M.enabled({}) is True
              and M.enabled({"journal": {"enabled": False}}) is False
              and M.enabled({"journal": {"enabled": "false"}}) is True)

        # --- the chain --------------------------------------------------------
        p1 = M.append(proj, {"action": "task.start", "target": "P1.1",
                             "actor": {"sessionId": "s1"}}, config=cfg)
        check("c1 append reports the PATH it wrote, not a bare True - the "
              "journal-writes hook records it so guard-bash-writes can tell the "
              "plugin's own append from a shell write",
              isinstance(p1, str) and os.path.isfile(p1), repr(p1))
        M.append(proj, {"action": "task.done", "target": "P1.1",
                        "actor": {"sessionId": "s1"}}, config=cfg)
        rows, torn = M.read_file(p1)
        check("c2 the second row chains to the first, and neither is torn",
              len(rows) == 2 and rows[1]["prev"] == rows[0]["hash"] and not torn)
        check("c3 the first row's prev is derived from the FILE NAME, so a file "
              "cannot be renamed into another writer's slot and still verify",
              rows[0]["prev"] == M.genesis_prev(os.path.basename(p1)))
        res = M.verify(proj, cfg)
        check("c4 a clean chain verifies", res["ok"] and res["rows"] == 2
              and not res["findings"], repr(res["findings"]))

        # The fixture that separates a real chain check from one that only counts
        # rows: the forged row is well-formed JSON with a plausible shape, so
        # anything less than recomputing the hash would accept it.
        with open(p1, "a", encoding="utf-8") as fh:
            fh.write(M.canonical({"v": 1, "ts": rows[1]["ts"],
                                  "action": "task.done", "target": "P1.1",
                                  "actor": rows[1]["actor"], "summary": "",
                                  "stateHash": None, "prev": rows[1]["hash"],
                                  "hash": "0" * 64}) + "\n")
        res = M.verify(proj, cfg)
        check("c5 a forged row - valid JSON, right shape, right `prev`, wrong "
              "hash - is a FINDING. A check that only walked `prev` links would "
              "pass this fixture",
              not res["ok"] and res["findings"], repr(res["findings"])[:200])

        check("c6 append() never raises, even into a directory it cannot use: a "
              "save that SUCCEEDED must not be reported as failed because the "
              "journal was unwritable",
              M.append(os.path.join(tmp, "nope", "deeper"),
                       {"action": "x", "target": "y"},
                       config={"journal": {"dir": "\0bad"}}) is False)


        # --- r: what a committed row is allowed to say ------------------------
        # A user found their own user name and their whole directory layout in a
        # COMMITTED row of this trail (CWE-532). The journal is committed on
        # purpose -- `_doctor_trail` warns when it is not -- so these are not log
        # lines that rotate away; they are artifacts that ship to whoever gets the
        # repository. Every case below is about the write side, because the hash
        # is computed immediately after and a committed row can never be corrected
        # without breaking `verify()` on every clone.
        _user = "aleksandarbisevac"
        _leak = ("SCRATCH=/private/tmp/claude-501/-Users-%s-Desktop-personal-"
                 "lisje-memento-4f2a/scratchpad/probe.py python3 probe.py" % _user)
        _leak_cwd = "/private/tmp/claude-501/-Users-%s-Desktop-personal" % _user

        _d1 = M.normalise_details({"command": "npm ci", "taskId": "P1.1"},
                                  project=proj)
        check("r1 a details block carrying a command stores a DIGEST and not the "
              "command - the allow-list is what closes the channel, so no writer "
              "can put command text in a row by mistake or on purpose: %r"
              % (sorted(_d1),),
              "command" not in _d1 and len(_d1["commandSha256"]) == 64
              and _d1["taskId"] == "P1.1")

        # LOOKS VACUOUS, IS NOT. It is the second-direction mutation: a splice
        # written unconditionally would pass r1 forever while stamping a digest of
        # the empty string onto every task.move and config.edit row in the trail.
        # This is the only case that fails when the branch becomes a blanket.
        _d2 = M.normalise_details({"taskId": "P1.1"}, project=proj)
        check("r2 a details block with NO command gains no digest, no byte count "
              "and no program - a row about the plan says nothing about a shell: "
              "%r" % (sorted(_d2),),
              set(_d2) == {"taskId"})

        _long = "echo " + ("y" * 400)
        _d3 = M.normalise_details({"command": _long}, project=proj)
        _whole = hashlib.sha256(_long.encode("utf-8")).hexdigest()
        _clipped = hashlib.sha256(
            _long[:M.MAX_VALUE_CHARS].encode("utf-8")).hexdigest()
        check("r3 the digest is of the command AS RECEIVED, never of the clipped "
              "form - a digest of a truncated command answers a different "
              "question from the one its reader believes they are asking, and "
              "afterwards the two are indistinguishable",
              _d3["commandSha256"] == _whole and _whole != _clipped
              and _d3["commandBytes"] == len(_long))

        # THE ROW THAT STARTED THIS, counted over the WHOLE canonical row rather
        # than asserted absent from one field: the leak was in `details.command`,
        # and a fix that moved it into `summary`, into `program` or into the file
        # name would pass any per-field assertion.
        _scratch = M._normalise(
            {"action": "bash.unsandboxed", "target": "",
             "summary": "Bash ran outside the harness sandbox",
             "details": {"command": _leak, "cwd": _leak_cwd},
             "actor": {"via": "hook", "host": "MacBook-Pro.local"}},
            project=proj)
        _text = M.canonical(_scratch)
        _counts = dict((frag, _text.count(frag))
                       for frag in (_user, "/private/tmp", "-Users-",
                                    "MacBook-Pro", "SCRATCH"))
        check("r4 the reported row, normalised, holds ZERO occurrences of the "
              "user name, of the temp root, of the dash-joined home spelling and "
              "of the machine name: %r" % (_counts,),
              set(_counts.values()) == set([0]))

        check("r5 `program` is the first token only when it is plainly a program "
              "name; the leaking row's first token is a shell assignment whose "
              "value is an absolute path, so it becomes the safe constant rather "
              "than the whole leak in the one field meant to be safe: %r"
              % (M.program_token(_leak),),
              M.program_token("pnpm test --filter api") == "pnpm"
              and M.program_token(_leak) == M.UNNAMED_PROGRAM
              and M.program_token("/usr/local/bin/node app.js")
              == M.UNNAMED_PROGRAM
              and M.program_token("") == M.UNNAMED_PROGRAM)

        # The fixture is chosen so the two spellings DISAGREE: over pure ASCII a
        # character count and a byte count are the same number, and the case would
        # pass against either implementation.
        _cafe = "brew install caf\u00e9"
        _d6 = M.normalise_details({"command": _cafe}, project=proj)
        check("r6 `commandBytes` counts UTF-8 BYTES, which is what was hashed - "
              "not characters: %r vs %r"
              % (_d6["commandBytes"], len(_cafe)),
              _d6["commandBytes"] == len(_cafe.encode("utf-8"))
              and _d6["commandBytes"] != len(_cafe))

        _outside = M.repo_relative_or_token(proj, _leak_cwd)
        check("r7 a cwd inside the repo becomes repo-relative, the root itself "
              "becomes `.`, and anything outside becomes EXACTLY the token - with "
              "no part of the path body surviving into it: %r" % (_outside,),
              M.repo_relative_or_token(proj, os.path.join(proj, "docs", "audit"))
              == "docs/audit"
              and M.repo_relative_or_token(proj, proj) == "."
              and _outside == M.OUTSIDE_TOKEN
              and _outside.count(_user) == 0)

        check("r8 a cwd that cannot be resolved at all lands on the token and "
              "NEVER on the input - `within_root` answers True when it cannot "
              "tell, which is right for a gate and exactly backwards here",
              M.repo_relative_or_token(None, "/Users/%s/x" % _user)
              == M.OUTSIDE_TOKEN
              and M.repo_relative_or_token(proj, "/private/tmp/\0/-Users-%s"
                                           % _user) == M.OUTSIDE_TOKEN
              and M.repo_relative_or_token(proj, "") == M.OUTSIDE_TOKEN)

        # CLIP ORDERING, which has its own case because both orderings look
        # correct in review and neither raises. Two arms, because the wrong order
        # fails in two different ways.
        _long_root = os.path.join(tmp, "root" + ("r" * 130))
        os.makedirs(os.path.join(_long_root, "work"))
        _d9a = M.normalise_details({"cwd": os.path.join(_long_root, "work")},
                                   project=_long_root)
        # Arm one: clipping FIRST cuts inside the root itself, so what reaches the
        # redactor is a path that is no longer inside anything and the row loses a
        # cwd it could have had.
        check("r9 a cwd under a root longer than the clip still resolves to its "
              "short relative form - the redaction runs BEFORE the bound, not "
              "after it: %r" % (_d9a,),
              _d9a["cwd"] == "work")
        # Arm two, and the one that is a LEAK rather than a loss: `_clip` spells a
        # structured value canonically, so clipping first hands the redactor a
        # STRING that is not absolute - which joins onto the repo root and comes
        # back looking repo-relative with the home directory still inside it.
        _d9b = M.normalise_details({"cwd": ["/Users/%s/secret" % _user]},
                                   project=proj)
        check("r9b a cwd that is not a string lands on the token, and no spelling "
              "of it survives into the row: %r"
              % (M.canonical(_d9b).count(_user),),
              _d9b["cwd"] == M.OUTSIDE_TOKEN
              and M.canonical(_d9b).count(_user) == 0)

        # --- rt: the same question asked of a SENTENCE ------------------------
        # `redacted_text` is what admits a runner's own output into a committed
        # row, so every case above has a counterpart here: the field it guards is
        # the only one on an evidence row whose content this plugin did not
        # compose, and it is hash-chained like the rest.
        _frame = ("    at Object.<anonymous> (/Users/%s/work/shop/src/a.test.ts"
                  ":12:5)" % _user)
        _rt1 = M.redacted_text(proj, _frame)
        check("rt1 a path token inside a sentence is answered by the same map "
              "that answers one standing alone - the outside path becomes the "
              "token, the words around it survive, and the user name is gone "
              "from the whole line: %r" % (_rt1,),
              M.OUTSIDE_TOKEN in _rt1 and _rt1.count(_user) == 0
              and _rt1.startswith("    at Object.")
              # ...and the allow arm, which is the half that decides whether
              # anybody can read a redacted row: a repo-relative path a runner
              # printed is information, and a redactor that swallowed it too
              # would leave the field as useless as the silence it replaces.
              and M.redacted_text(proj, "FAILED tests/a_test.py::t - boom")
              == "FAILED tests/a_test.py::t - boom")

        _rt2 = [M.redacted_text(proj, t) for t in
                ("~/work/shop/src/a.ts blew up",
                 "C:\\Users\\%s\\shop\\a.ts blew up" % _user,
                 "\\\\build01\\share\\a.ts blew up")]
        check("rt2 the three spellings `repo_relative_or_token` would have taken "
              "for RELATIVE land on the token instead. It asks `os.path.isabs`, "
              "which is False on posix for a `~` path, a drive-letter path and a "
              "UNC share - so each would have been joined onto the repo root and "
              "handed back looking local with the machine still inside it. "
              "Measured: before that arm existed the first came back unchanged "
              "and the second came back as `C:/Users/...`: %r" % (_rt2,),
              [t.split(" ", 1)[0] for t in _rt2]
              == [M.OUTSIDE_TOKEN] * 3
              and sum(t.count(_user) for t in _rt2) == 0
              and all(t.endswith("blew up") for t in _rt2))

        # REDACT, THEN BOUND. The first fixture written for this asserted the
        # LEAK - that bounding first would keep a prefix of a home directory -
        # and the mutation battery reported it SURVIVED, because the claim is
        # false of a tail clip: the head of a token is what makes it
        # recognisable, and a tail cut never removes it. What the order really
        # decides is what the budget is SPENT on, so that is what this asserts.
        _far = ("at fn (/Users/%s/work/%s/a.ts) expected 90 received 100"
                % (_user, "d" * M.MAX_VALUE_CHARS))
        _rt3 = M.redacted_text(proj, _far)
        check("rt3 a long outside path collapses BEFORE the bound is spent, so "
              "the sentence after it - the part naming what actually went wrong "
              "- survives and the line is never cut at all. Bounding first would "
              "spend `MAX_VALUE_CHARS` on bytes that are about to become a "
              "token, and hand the reader a truncated frame with the finding "
              "missing off the end: %r" % (_rt3,),
              _rt3 == "at fn (%s) expected 90 received 100" % (M.OUTSIDE_TOKEN,)
              and not _rt3.endswith(M.VALUE_TRUNCATED)
              and len(_far) > M.MAX_VALUE_CHARS
              # ...and the leak is gone in EITHER order, which is why it is
              # asserted here and not claimed as this ordering's doing.
              and _rt3.count(_user) == 0)

        check("rt4 a lone separator is not a path, so ordinary prose survives - "
              "the over-firing direction, which is how a redactor stops being "
              "read as careful and starts being read as broken. And a value that "
              "is not a string is spelled before it is judged rather than "
              "reaching the regex as an object: %r"
              % (M.redacted_text(proj, "1 / 2 is not a path"),),
              M.redacted_text(proj, "1 / 2 is not a path")
              == "1 / 2 is not a path"
              and M.redacted_text(proj, "suite > renders a/b split")
              == "suite > renders a/b split"
              and M.redacted_text(proj, None) == ""
              and M.redacted_text(proj, 12) == "12")

        # ONE GRAMMAR, TWO BUDGETS. The evidence ledger's basis sentences carry
        # no value-sized bound and never did, so the second reader of this rule
        # could either clip a field it does not own or copy the substitution
        # into a table of its own. Neither is a choice worth offering, so the
        # rule and the bound are separate functions and this is what says the
        # bounded one is still the unbounded one wearing a cut.
        _rt5 = M.redacted_paths(proj, _far)
        check("rt5 `redacted_paths` answers every token the bounded form does "
              "and stops there: the same substitution, no cut, and the bounded "
              "form is that result clipped rather than a second pass over the "
              "text: %r" % (len(_rt5),),
              _rt5 == _rt3 and _rt5.count(_user) == 0
              and M.redacted_paths(proj, _frame) == M.redacted_text(proj,
                                                                    _frame))
        _rt6 = M.redacted_paths(proj, "x " + ("d" * (M.MAX_VALUE_CHARS * 2)))
        check("rt6 ...and a sentence longer than a journal value's budget comes "
              "back whole from it while the bounded form announces its cut - "
              "the case that fails if the two are collapsed back together: %r"
              % (len(_rt6),),
              len(_rt6) > M.MAX_VALUE_CHARS
              and not _rt6.endswith(M.VALUE_TRUNCATED)
              and M.redacted_text(
                  proj, "x " + ("d" * (M.MAX_VALUE_CHARS * 2))
              ).endswith(M.VALUE_TRUNCATED))

        # The environment is pinned ABSENT so this asserts the actor's key set
        # exactly, on a machine inside a session and on one that is not. `sa2`
        # next door is the other direction, with it set.
        _r10 = with_env(None, lambda: M._normalise(
            {"action": "config.write", "target": "x",
             "actor": {"host": "MacBook-Pro.local", "via": "panel",
                       "sessionId": "s1"}}, project=proj))
        check("r10 the actor carries NO `host`. It was written on every row and "
              "read by nothing - not `verify`, not the report, not the panel - "
              "while naming the machine of whoever ran the plugin. The rest of "
              "the actor is asserted too, so this cannot pass by dropping the "
              "block: %r" % (sorted(_r10["actor"]),),
              "host" not in _r10["actor"]
              and set(_r10["actor"]) == set(["author", "sessionId", "via",
                                             "kind"])
              and _r10["actor"]["via"] == "panel"
              and _r10["actor"]["sessionId"] == "s1"
              and M.canonical(_r10).count("MacBook-Pro") == 0)

        # THE FILE NAME IS THE ONE FIELD WITH NO REPAIR PATH: `genesis_prev()`
        # seeds the chain from the base name, so a machine name committed there
        # cannot be corrected afterwards without breaking `verify` on every clone.
        _nosess = os.path.join(tmp, "nosession")
        os.makedirs(_nosess)
        _np = M.append(_nosess, {"action": "config.write", "target": "",
                                 "actor": {"via": "cli"}},
                       config={"journal": {"dir": "j"}})
        _node = platform.node()
        check("r11 a writer with no session gets a pid, and the file it writes is "
              "named by a persisted random token - neither carries this machine's "
              "name: %r" % (os.path.basename(_np),),
              bool(_node) and _node not in M.writer_id({})
              and _node not in os.path.basename(_np)
              and M.writer_id({}) == "writer-%d" % os.getpid())
        # The arm a hostname could not pass. A host-derived id - digested or not -
        # gives two checkouts on one machine the SAME writer id; a per-checkout
        # random token gives them different ones, which is also the property that
        # keeps two clones from colliding on one file name after a merge.
        _nosess2 = os.path.join(tmp, "nosession2")
        os.makedirs(_nosess2)
        _np2 = M.append(_nosess2, {"action": "config.write", "target": "",
                                   "actor": {"via": "cli"}},
                        config={"journal": {"dir": "j"}})
        check("r11b two checkouts on one machine get DIFFERENT writer ids, which "
              "is what nothing derived from the machine can do: %r vs %r"
              % (os.path.basename(_np), os.path.basename(_np2)),
              os.path.basename(_np) != os.path.basename(_np2))
        _np3 = M.append(_nosess, {"action": "config.write", "target": "",
                                  "actor": {"via": "cli"}},
                        config={"journal": {"dir": "j"}})
        check("r11c ...and the token is STABLE within a checkout, so a month's "
              "rows stay one chain in one file rather than scattering across a "
              "file per process", _np3 == _np)

        # The other direction of r11c: state that is minted eagerly is state a
        # user finds in a repository that never needed it. An append WITH a
        # session id must leave no token behind at all.
        _sess = os.path.join(tmp, "withsession")
        os.makedirs(_sess)
        M.append(_sess, {"action": "config.write", "target": "",
                         "actor": {"sessionId": "3f33caa7-c0c9-4a4e-9c3b-a6db",
                                   "via": "hook"}},
                 config={"journal": {"dir": "j"}})
        check("r11d an append that HAS a session id neither reads nor creates a "
              "writer token - the fallback's state is resolved only where the "
              "fallback is used: %r" % (sorted(os.listdir(_sess)),),
              not os.path.exists(os.path.join(_sess, ".claude", "state",
                                              M.WRITER_TOKEN_FILE)))

        # --- pw: the claim that keeps the plugin's own append off the shell ----
        # The journal-writes hook and the panel each file that claim in
        # `stateDir`, and guard-bash-writes subtracts it before it reads the
        # journal class; a MISSING claim looks like this from the operator's
        # chair - a warning about a write into the audit trail, a chain that
        # verifies clean, and no way to tell the two apart without checking by
        # hand.
        _pwp = os.path.join(tmp, "claim")
        os.makedirs(_pwp)
        _pwcfg = {"journal": {"dir": "j"}}
        _pw1 = M.append(_pwp, {"action": "config.write", "target": "",
                               "actor": {"via": "panel"}}, config=_pwcfg)
        _slot = M.record_plugin_write(_pwp, _pwcfg, "panel", _pw1)

        def _claimed(slot):
            with open(slot, "r", encoding="utf-8") as fh:
                return json.load(fh)

        _held = _claimed(_slot) if _slot else {}
        # The agreement, driven rather than asserted by a comment: `journal-writes`
        # still carries its own copy of this derivation (a hook may not import
        # `scripts/`, though it already loads THIS module to append at all), and a
        # sidecar written where the guard does not look is indistinguishable from
        # a plugin that appended nothing - the same missing-claim gap reopened in
        # the quiet direction.
        _jw = _loader.load(os.path.join(_harness.HOOKS_DIR, "journal-writes.py"),
                           modname="journal_writes_for_pw", cache=False)
        _hookslot = _jw._sidecar_path(_pwp, {}, {"session_id": "panel"})
        check("pw1 the claim names the appended file REPO-RELATIVE, in the slot "
              "`journal-writes.py` would have used for the same key - one slot "
              "shape, two writers, and the guard looks in one place: %r"
              % (_held,),
              _held.get(M.PLUGIN_WRITE_KEY)
              == [_output.posix_rel(_pw1, _pwp)]
              # normpath on BOTH sides, not string equality: the hook joins the
              # config's `.claude/state` as one segment while this module goes
              # through pathlib, and on Windows those two spellings differ by a
              # separator while naming one file. A case that only ever ran on
              # posix would call that agreement.
              and os.path.normpath(_slot) == os.path.normpath(_hookslot))

        # COUNTED, not merely found: a writer that truncated the list on every
        # append would pass a presence assertion for ever, and the entry it
        # dropped is exactly the file a shell command then gets blamed for.
        _pw2 = M.append(_pwp, {"action": "config.write", "target": "",
                               "actor": {"sessionId": "s-other"}},
                        config=_pwcfg)
        M.record_plugin_write(_pwp, _pwcfg, "panel", _pw2)
        M.record_plugin_write(_pwp, _pwcfg, "panel", _pw1)
        _held2 = _claimed(_slot)
        check("pw2 a second append is ADDED and a repeat of the first is not - "
              "the claim accumulates without growing a duplicate: %r" % (_held2,),
              len(_held2.get(M.PLUGIN_WRITE_KEY) or []) == 2
              and _pw1 != _pw2
              and sorted(_held2[M.PLUGIN_WRITE_KEY])
              == sorted(_output.posix_rel(p, _pwp)
                        for p in (_pw1, _pw2)))

        check("pw3 a writer key made of separators names NO file rather than a "
              "file outside the state directory, and one carrying a traversal is "
              "sanitised into it - the key goes into a PATH: %r"
              % (os.path.basename(M.plugin_write_sidecar(_pwp, _pwcfg,
                                                         "../../etc/x") or ""),),
              M.plugin_write_sidecar(_pwp, _pwcfg, " . ") is None
              and M.record_plugin_write(_pwp, _pwcfg, "", _pw1) is None
              and os.path.dirname(M.plugin_write_sidecar(_pwp, _pwcfg,
                                                         "../../etc/x"))
              == os.path.dirname(_slot))

        check("pw4 nothing to claim is None and never an exception: `append` "
              "returning False, or an older one returning True, must not turn a "
              "save that SUCCEEDED into a save that failed",
              M.record_plugin_write(_pwp, _pwcfg, "panel", False) is None
              and M.record_plugin_write(_pwp, _pwcfg, "panel", "") is None)

        # THE KEY A CLI FILES UNDER AND THE KEY THE HOOK READS ARE TWO
        # LITERALS IN TWO FILES that may not share an import - `guard-bash-writes`
        # is a hook and the layer rule forbids it reaching into `scripts/` - so the
        # mirror is pinned the way `PLUGIN_SIDECAR` already is. DRIVEN, not
        # compared: `append_from_cli` is run and the slot it produced is the one
        # the hook's own template names for the hook's own constant, so a rename on
        # either side is red rather than quiet. Quiet is the direction that bites,
        # because a claim filed under a key nobody reads is indistinguishable from
        # a plugin that appended nothing.
        _gbw = _loader.load(os.path.join(_harness.HOOKS_DIR,
                                         "guard-bash-writes.py"),
                            modname="guard_bash_writes_for_pw", cache=False)
        _cliproj = os.path.join(tmp, "cliclaim")
        os.makedirs(_cliproj)
        _clipath = M.append_from_cli(_cliproj, {
            "action": "state.committed", "target": "",
            "actor": {"via": "commit-task-work"}}, config=_pwcfg)
        _clislot = M.plugin_write_sidecar(_cliproj, _pwcfg, M.CLI_JOURNAL_WRITER)
        _cliheld = _claimed(_clislot) if _clislot and os.path.exists(_clislot) \
            else {}
        _clihook = os.path.join(os.path.dirname(_clislot or ""),
                                _gbw.PLUGIN_SIDECAR % _gbw.CLI_WRITER)
        check("pw5 a CLI's append files its claim under the key the HOOK reads: "
              "`append_from_cli` wrote %r and guard-bash-writes looks for %r - "
              "two literals in two files a hook may not import across, so the "
              "mirror is driven rather than asserted"
              % (os.path.basename(_clislot or ""), os.path.basename(_clihook)),
              bool(_clipath)
              and _gbw.CLI_WRITER == M.CLI_JOURNAL_WRITER
              and os.path.normpath(_clislot) == os.path.normpath(_clihook)
              and _cliheld.get(M.PLUGIN_WRITE_KEY)
              == [_output.posix_rel(_clipath, _cliproj)])

        # THE RULE, NOT THE INSTANCE. The gap was reported against one command and
        # was true of every script that appends: only the journal-writes hook and the
        # panel had ever filed a claim, so each of the others made the next Bash
        # command draw a notice about a write this plugin had just made. A case
        # pinning that one command would have left the class open and the next
        # writer added would reopen it in silence.
        _unclaimed, _sites = _unclaimed_journal_writers(os.path.basename(M.__file__))
        _anchors = set(["commit-task-work.py", "audit-task.py",
                        "close-phase.py", "_panel_write.py"])
        _seen = set(os.path.basename(p) for p, _l, _n in _sites)
        check("pw6 every journal append under `scripts/` leaves the write guard "
              "something to subtract - through `append_from_cli`, or by filing "
              "the claim by hand where the ROW is needed too. Unclaimed %r, "
              "anchors found %r" % (_unclaimed, sorted(_anchors & _seen)),
              _unclaimed == [] and _anchors <= _seen)
        # SECOND-DIRECTION CASE, and the one that stops pw6 being satisfied by a
        # walk that swept the whole tree in: the discriminator is the ARITY, so a
        # module that appends to lists all day and never to the journal is not a
        # journal writer and is not being asked for a claim it does not owe.
        _lists = os.path.join(_harness.SCRIPTS_DIR, "_output.py")
        check("pw7 ...and the derivation is NARROW: `_output.py` appends to lists "
              "and never to the trail, so it is not in the writer set and pw6 is "
              "not passing by demanding a claim of every file: %r"
              % (_journal_append_sites(_lists),),
              _journal_append_sites(_lists) == []
              and os.path.basename(_lists) not in _seen)
        # THE WALK HOLDS NO LOADER PROBE: a file planted under a probe directory
        # (what another suite creates and removes mid-run) is not listed, while a
        # sibling file beside it is - so the exclusion is narrow, not a walk of nothing.
        _probe_root = tempfile.mkdtemp(prefix="journal-walk-")
        try:
            os.makedirs(os.path.join(_probe_root, _output.LOADER_PROBE_DIR + "_x"))
            _planted = os.path.join(_probe_root, _output.LOADER_PROBE_DIR + "_x",
                                    "planted.py")
            _kept = os.path.join(_probe_root, "kept.py")
            for _p in (_planted, _kept):
                with open(_p, "w", encoding="utf-8") as _fh:
                    _fh.write("X = 1\n")
            _walked = _scripts_modules(_probe_root)
            check("pw8 a planted _loader_probe_x file under the walk root is not "
                  "listed, and the ordinary file beside it is: %r" % (_walked,),
                  _walked == [_kept])
        finally:
            _harness.remove_tree(_probe_root)

        _uuid = "3f33caa7-c0c9-4a4e-9c3b-a6dbf4d111b9"
        check("r12 a real session id is byte-identical to what it always was, and "
              "a fallback never wins over one - the redaction is confined to the "
              "path that had no session at all",
              M.writer_id({"sessionId": _uuid}) == "3f33caa7-c0c9-4a4e-9c3b"
              and M.writer_id({"sessionId": _uuid}, fallback="deadbeefdeadbeef")
              == "3f33caa7-c0c9-4a4e-9c3b")

        # --- compatibility: old rows and new rows in one file -----------------
        _old = os.path.join(tmp, "oldrows")
        os.makedirs(os.path.join(_old, "j"))
        _fp = os.path.join(_old, "j", "%s.s-old.jsonl"
                           % time.strftime("%Y-%m", time.gmtime()))
        _orow = {"v": 2, "ts": "2026-01-01T00:00:00Z",
                 "actor": {"author": None, "sessionId": "s-old", "via": "hook",
                           "host": "MacBook-Pro.local"},
                 "action": "bash.unsandboxed", "target": "", "summary": "old",
                 "details": {"command": _leak, "cwd": _leak_cwd},
                 "stateHash": None, "prev": M.genesis_prev(os.path.basename(_fp))}
        _orow["hash"] = M.row_hash(_orow)
        with open(_fp, "w", encoding="utf-8") as fh:
            fh.write(M.canonical(_orow) + "\n")
        _ocfg = {"journal": {"dir": "j"}}
        M.append(_old, {"action": "bash.unsandboxed", "target": "",
                        "summary": "new", "details": {"command": "npm ci"},
                        "actor": {"sessionId": "s-old", "via": "hook"}},
                 config=_ocfg)
        _ov = M.verify(_old, _ocfg)
        check("r13 a row written before this change and a row written after it "
              "share one file and the chain still holds - `row_hash` sorts keys, "
              "so nothing about the old row's shape had to change: %r"
              % (_ov["findings"],),
              _ov["ok"] and _ov["rows"] == 2 and not _ov["findings"])

        # ALSO LOOKS VACUOUS, ALSO IS NOT: it asserts the leak is still there, on
        # purpose. Normalisation is a WRITE-side rule. A reader that helpfully
        # redacted an old row would change the bytes the hash was taken over and
        # turn `verify` into a liar about the only thing it exists to prove.
        _oread, _torn = M.read_file(_fp)
        check("r14 the old row is read back UNCHANGED, command and host and all - "
              "redacting on read would break its hash and make `verify` report "
              "tampering that never happened",
              not _torn and len(_oread) == 2
              and (_oread[0].get("details") or {}).get("command") == _leak
              and (_oread[0].get("actor") or {}).get("host")
              == "MacBook-Pro.local"
              and _oread[0].get("hash") == M.row_hash(_oread[0]),
              repr(sorted((_oread[0].get("details") or {}))))

        # THE OLD FILE NAMES KEEP VERIFYING, and that is a constraint rather than
        # a nicety. The panel used to hand its lock identity to the journal
        # as a session id, so its committed file was named `<month>.panel-<pid>`;
        # `genesis_prev()` seeds the chain from exactly those bytes, so a project
        # that already holds one cannot have it renamed or rewritten without
        # breaking `verify()` on every clone that has it. The repair is therefore
        # forward-only: what the panel names NEXT changes, and the two generations
        # have to sit in one directory and both hold.
        _mixed = os.path.join(tmp, "mixedwriters")
        os.makedirs(os.path.join(_mixed, "j"))
        _mcfg = {"journal": {"dir": "j"}}
        _oldpanel = "%s.panel-51555.jsonl" % time.strftime("%Y-%m", time.gmtime())
        _oldpp = os.path.join(_mixed, "j", _oldpanel)
        _prow = {"v": 1, "ts": "2026-08-01T00:00:00Z",
                 "actor": {"author": None, "sessionId": "panel-51555",
                           "via": "panel"},
                 "action": "config.write", "target": "",
                 "summary": "written by a panel that named its own file",
                 "stateHash": None, "prev": M.genesis_prev(_oldpanel)}
        _prow["hash"] = M.row_hash(_prow)
        with open(_oldpp, "w", encoding="utf-8") as fh:
            fh.write(M.canonical(_prow) + "\n")
        # The actor the panel passes NOW: no session id, so the name comes from
        # the persisted token. Same month, same directory, same writer in every
        # sense a human would mean.
        _newpp = M.append(_mixed, {"action": "config.write", "target": "",
                                   "summary": "written by a panel that does not",
                                   "actor": {"author": None, "via": "panel"}},
                          config=_mcfg)
        _mv = M.verify(_mixed, _mcfg)
        check("r14b a directory holding the old `panel-<pid>` file AND the "
              "token-named file the panel writes now verifies clean, chain and "
              "all - the fix could not rename what is already committed: %r"
              % (_mv["findings"] + _mv["warnings"],),
              _mv["ok"] and not _mv["findings"] and not _mv["warnings"]
              and _mv["rows"] == 2 and len(_mv["files"]) == 2)
        check("r14c ...and the new file is NOT the old one under another name: "
              "the old chain is still seeded from its own basename, which is why "
              "appending beside it rather than into it is the only safe move: %r"
              % (os.path.basename(_newpp),),
              os.path.basename(_newpp) != _oldpanel
              and "panel-" not in os.path.basename(_newpp)
              and M.read_file(_oldpp)[0][0]["prev"] == M.genesis_prev(_oldpanel))

        # --- ag: which AGENT of the session, and which is not an agent at all --
        # `sessionId` is shared by an orchestrator and every subagent it spawns,
        # so the trail could name the SESSION that changed the plan and never the
        # WRITER inside it. Two guards refuse a subagent the manifest; a refusal
        # with no record of who tripped it is half an answer.
        _ag_sub = with_env(None, lambda: M._normalise(
            {"action": "manifest.edit", "target": "",
             "actor": {"sessionId": "s1", "via": "hook",
                       "agent": "a6773d750dcfc821b"}}))
        _ag_orc = with_env(None, lambda: M._normalise(
            {"action": "manifest.edit", "target": "",
             "actor": {"sessionId": "s1", "via": "hook", "agent": "main"}}))
        check("ag1 a row caused by a SUBAGENT names it, and a row caused by the "
              "ORCHESTRATOR says so in words - two values in one field, not one "
              "value and a blank, because a reader of a committed file cannot "
              "tell 'the orchestrator did it' from 'nobody recorded it': "
              "%r vs %r" % (_ag_sub["actor"].get("agent"),
                            _ag_orc["actor"].get("agent")),
              _ag_sub["actor"]["agent"] == "a6773d750dcfc821b"
              and _ag_orc["actor"]["agent"] == "main"
              and _ag_sub["actor"]["agent"] != _ag_orc["actor"]["agent"])
        check("ag2 SECOND DIRECTION for r10: an agent adds exactly ONE key to "
              "the actor and no other, so a field that started carrying "
              "anything else fails here rather than being noticed by a reader",
              set(_ag_orc["actor"]) == set(["author", "sessionId", "via",
                                            "kind", "agent"]),
              repr(sorted(_ag_orc["actor"])))
        # THE WRITERS THAT ARE NOT AGENTS. The panel and the CLI append rows too
        # and no agent made them, so this module invents nothing: naming one
        # would be a guess, and the guess it would make is the orchestrator.
        _ag_panel = with_env(None, lambda: M._normalise(
            {"action": "config.write", "target": "",
             "actor": {"sessionId": "s1", "via": "panel"}}))
        check("ag3 a writer that names no agent gets no field - the panel and "
              "the CLI are not agents, and a default here would put a writer's "
              "name on a row it did not write: %r"
              % (sorted(_ag_panel["actor"]),),
              "agent" not in _ag_panel["actor"])
        for _blank in ("", "   ", None, "///"):
            _ag_b = with_env(None, lambda: M._normalise(
                {"action": "config.write", "target": "",
                 "actor": {"sessionId": "s1", "via": "hook",
                           "agent": _blank}}))
            check("ag4 an agent name that is blank or sanitises away leaves NO "
                  "field rather than an empty one: a row repeating a blank back "
                  "at its reader is the ambiguity the word exists to close "
                  "(%r)" % (_blank,),
                  "agent" not in _ag_b["actor"])
        _ag_junk = with_env(None, lambda: M._normalise(
            {"action": "config.write", "target": "",
             "actor": {"sessionId": "s1", "via": "hook",
                       "agent": "../../etc/passwd"}}))
        check("ag5 an agent name is sanitised and bounded before it reaches a "
              "COMMITTED row, exactly as the session ids beside it are - no "
              "separator and no traversal survives: %r"
              % (_ag_junk["actor"]["agent"],),
              _ag_junk["actor"]["agent"] == "etc-passwd"
              and len(M.agent_token("c" * 300)) == M.MAX_AGENT_CHARS)

        # --- ak: which KIND of actor wrote the row, read off the process -------
        # The trail has to answer "who did it" for every row, and the payload
        # cannot answer it: the payload is what the model's side produced. So
        # the kind is derived from the environment the writing process runs in,
        # and a caller may only name one word of the closed list - the panel
        # and the owner's prompt hook are the callers that know more than the
        # environment does.
        def _ak(sid, extra=None, kind=None, role=None):
            actor = {"sessionId": "s1", "via": "hook"}
            if kind is not None:
                actor["kind"] = kind
            if role is not None:
                actor["role"] = role
            return with_env(sid, lambda: M._normalise(
                {"action": "manifest.edit", "target": "", "actor": actor}),
                extra=extra)["actor"]

        check("ak0 the suite pins every variable the kind is derived from - a "
              "variable the module reads and this suite does not pin would "
              "make a row's kind depend on the machine: module %r, suite %r"
              % (getattr(M, "ACTOR_ENV_VARS", None), _actor_vars),
              tuple(sorted(getattr(M, "ACTOR_ENV_VARS", ()) or ()))
              == tuple(sorted(_actor_vars)))
        _ak_w = _ak("env-sid", {"AUDIT_WRITER_SESSION": "writer"})
        _ak_r = _ak("env-sid", {"AUDIT_WRITER_SESSION": "reviewer"})
        check("ak1 a row appended under the writer-session marker says kind "
              "`session` role `writer` (and `reviewer` for a reviewer), even "
              "though the session id is set too - the marker is what says the "
              "runner started this session, so the row is no longer the "
              "orchestrator's: %r / %r" % (_ak_w, _ak_r),
              _ak_w.get("kind") == "session" and _ak_w.get("role") == "writer"
              and _ak_r.get("kind") == "session"
              and _ak_r.get("role") == "reviewer")
        _ak_main = _ak("env-sid")
        check("ak2 `CLAUDE_CODE_SESSION_ID` alone gives kind `session` role "
              "`main`: the orchestrating session's Bash ran it, and nothing "
              "more - the owner's `!cmd` and the model's look the same: %r"
              % (_ak_main,),
              _ak_main.get("kind") == "session"
              and _ak_main.get("role") == "main")
        _ak_shell = _ak(None)
        check("ak3 neither variable gives kind `shell` and NO role - a role "
              "here would be a guess: %r" % (_ak_shell,),
              _ak_shell.get("kind") == "shell" and "role" not in _ak_shell)
        _ak_owner = _ak("env-sid", kind="owner")
        _ak_panel = _ak(None, {"CI": "true"}, kind="panel")
        check("ak4 a caller naming a word of the closed list keeps it - the "
              "prompt hook knows the owner typed the words, the panel server "
              "knows it saved - and a kept kind borrows no role from the "
              "environment: %r / %r" % (_ak_owner, _ak_panel),
              _ak_owner.get("kind") == "owner" and "role" not in _ak_owner
              and _ak_panel.get("kind") == "panel" and "role" not in _ak_panel)
        _ak_inv = _ak("env-sid", kind="admin")
        _ak_inv2 = _ak(None, kind="Owner ")
        check("ak5 an invented kind is replaced by the derived one, not kept "
              "and not dropped - a row that may say anything says nothing: "
              "%r / %r" % (_ak_inv, _ak_inv2),
              _ak_inv.get("kind") == "session" and _ak_inv.get("role") == "main"
              and _ak_inv2.get("kind") == "shell")
        _ak_claim = _ak(None, role="writer")
        _ak_claim2 = _ak("env-sid", kind="session", role="reviewer")
        check("ak6 SECOND DIRECTION for ak1: a role is never read from the "
              "caller - a payload naming itself `writer` with no marker gets no "
              "role, and one naming `reviewer` in the orchestrator's session "
              "gets `main`: %r / %r" % (_ak_claim, _ak_claim2),
              _ak_claim.get("kind") == "shell" and "role" not in _ak_claim
              and _ak_claim2.get("role") == "main")
        _ak_drive = _ak("env-sid", {"AUDIT_DRIVE_ORIGIN": "owner-prompt"})
        _ak_nodrive = _ak("env-sid", {"AUDIT_DRIVE_ORIGIN": "something"})
        _ak_drive_w = _ak("env-sid", {"AUDIT_DRIVE_ORIGIN": "owner-prompt",
                                      "AUDIT_WRITER_SESSION": "writer"})
        check("ak7 the drive marker gives kind `drive` over the session it was "
              "started in; any other value of it is no mark; and a writer "
              "session the drive started is still the writer's: %r / %r / %r"
              % (_ak_drive, _ak_nodrive, _ak_drive_w),
              _ak_drive.get("kind") == "drive" and "role" not in _ak_drive
              and _ak_nodrive.get("kind") == "session"
              and _ak_nodrive.get("role") == "main"
              and _ak_drive_w.get("role") == "writer")
        _ak_ci = [_ak(None, {name: "true"}).get("kind")
                  for name in ("CI", "GITHUB_ACTIONS", "TF_BUILD")]
        _ak_noci = [_ak(None, {"CI": val}).get("kind")
                    for name, val in (("CI", "false"), ("CI", "0"),
                                      ("CI", ""))]
        check("ak8 a CI environment gives kind `ci`, and a CI variable set to "
              "a false value is no CI: %r / %r" % (_ak_ci, _ak_noci),
              _ak_ci == ["ci", "ci", "ci"]
              and _ak_noci == ["shell", "shell", "shell"])
        _ak_odd = _ak("env-sid", {"AUDIT_WRITER_SESSION": "nonsense"})
        check("ak9 a writer marker with a value the runner never writes is "
              "still a runner session - kind `session` - but names no role, "
              "rather than the orchestrator's `main`: %r" % (_ak_odd,),
              _ak_odd.get("kind") == "session" and "role" not in _ak_odd)
        # THE MARKER IS MIRRORED, not imported: a committed row's shape may not
        # hang on a fail-soft import of hooks/. So the two copies are pinned.
        import _config as _ak_cfg
        check("ak10 the writer-session marker this module reads is the one the "
              "runner sets and the hooks read - name and roles both: %r %r vs "
              "%r %r" % (getattr(M, "WRITER_SESSION_ENV", None),
                         getattr(M, "WRITER_ROLES", None),
                         _ak_cfg.WRITER_SESSION_ENV, _ak_cfg.WRITER_ROLES),
              getattr(M, "WRITER_SESSION_ENV", None)
              == _ak_cfg.WRITER_SESSION_ENV
              and tuple(getattr(M, "WRITER_ROLES", ()) or ())
              == tuple(_ak_cfg.WRITER_ROLES))
        _ak_refused = dict(
            (label, M.owner_only_refusal("--answer override", env=env))
            for label, env in (
                ("marker", {M.WRITER_SESSION_ENV: "writer"}),
                ("subject", {M.SESSION_SUBJECT_ENV: "P1.1"}),
                ("blank", {M.WRITER_SESSION_ENV: " ",
                           M.SESSION_SUBJECT_ENV: ""}),
                ("none", {})))
        check("ak11 an answer only the owner gives is refused inside a "
              "runner-started session - told by the writer marker or by the "
              "session subject alone, the subject's name the one the runner "
              "sets and the hooks read - and the refusal says it is the "
              "owner's; THE TWINS, blank marks and no marks, refuse nothing: %r"
              % (_ak_refused,),
              M.SESSION_SUBJECT_ENV == _ak_cfg.SESSION_SUBJECT_ENV
              and all("owner's answer" in (_ak_refused[k] or "")
                      for k in ("marker", "subject"))
              and _ak_refused["blank"] is None and _ak_refused["none"] is None)
        # OWNER EVIDENCE HAS ONE WRITER EACH. The append refuses a table action
        # under any other via or kind, or inside a runner-started session; the
        # owner kind on any other action; a table writer's via on any other
        # action. The twins are the writer's own row and an ordinary row.
        _ow_proj = os.path.join(tmp, "owner-evidence")
        os.makedirs(_ow_proj)
        _ow_cfg = {"journal": {"dir": "j"}}

        def _ow_append(action, via, kind, extra=None):
            return with_env("env-sid", lambda: M.append_why(_ow_proj, {
                "action": action, "target": "P1", "summary": "s",
                "actor": {"sessionId": "s1", "via": via, "kind": kind}},
                config=_ow_cfg), extra=extra)

        _ow_writer = M.OWNER_EVIDENCE["risk.confirmed"][0]
        _ow_refused = dict((label, _ow_append(*argv)) for label, argv in (
            ("other via", ("risk.confirmed", "cli", "owner")),
            ("no owner kind", ("risk.confirmed", _ow_writer, None)),
            ("padded action", (" Risk.Confirmed ", "cli", "owner")),
            ("owner kind elsewhere", ("task.move", "cli", "owner")),
            ("writer via elsewhere", ("task.move", "owner-prompt", None)),
            ("in a session", ("risk.confirmed", _ow_writer, "owner",
                              {"AUDIT_SESSION_SUBJECT": "P1.1"}))))
        check("ow1 the append refuses an owner-evidence row under another "
              "writer's via, without the owner kind, or spelled padded and "
              "recased; the owner kind on an action the table does not hold; "
              "an owner-evidence writer's via on one; and the writer's own row "
              "from inside a runner-started session - each with a reason that "
              "says refused, and no row written: %r" % (_ow_refused,),
              all(path is False and "refused" in str(why)
                  for path, why in _ow_refused.values())
              and "owner's answer" in str(_ow_refused["in a session"][1])
              and not os.path.isdir(os.path.join(_ow_proj, "j")))
        _ow_ok = _ow_append("risk.confirmed", _ow_writer, "owner")
        _ow_plain = _ow_append("task.move", "cli", None)
        _ow_rows = M.read_all(_ow_proj, config=_ow_cfg)
        check("ow2 THE TWINS: the table writer's own row, as the owner kind "
              "outside a session, lands and reads as the owner's; an ordinary "
              "row lands and does not: %r / %r"
              % (_ow_ok, [(r.get("action"), r.get("actor")) for r in _ow_rows]),
              bool(_ow_ok[0]) and bool(_ow_plain[0]) and len(_ow_rows) == 2
              and [M.owner_row(r, "risk.confirmed") for r in _ow_rows]
              == [True, False])
        _ow_planted = [
            {"action": "risk.confirmed", "actor": {"via": "cli", "kind": "owner"}},
            {"action": "risk.confirmed", "actor": {"via": _ow_writer,
                                                   "kind": "session"}},
            {"action": "task.move", "actor": {"via": _ow_writer, "kind": "owner"}},
            {"action": "risk.confirmed", "actor": {"via": _ow_writer,
                                                   "kind": "owner"}}]
        check("ow3 owner_row reads a row as the owner's only when the table "
              "holds its action, its via is that action's writer and its kind "
              "is the owner's - a hand-written row naming another via, the "
              "session kind, or an action off the table is not: %r"
              % ([M.owner_row(r, ("risk.confirmed", "task.move"))
                  for r in _ow_planted],),
              [M.owner_row(r, ("risk.confirmed", "task.move"))
               for r in _ow_planted] == [False, False, False, True]
              and M.owner_row(_ow_planted[3], "owner.prompt") is False)
        import _config as _ow_hooks
        _ow_hook_rows = set(a for g in _ow_hooks.STANDING_GRANTS.values()
                            for a in g[2:4]) | set([_ow_hooks.OWNER_PROMPT_ACTION])
        check("ow4 every row the prompt hook writes as the owner's - each "
              "grant's arm and revoke, and the typed stop word - is a table row "
              "naming the hook's via, so the hook's own append is not refused: "
              "%r" % (sorted(_ow_hook_rows),),
              all(M.OWNER_EVIDENCE.get(a, (None,))[0] == _ow_hooks.STANDING_VIA
                  for a in _ow_hook_rows)
              and M.owner_evidence_refusal(
                  sorted(_ow_hook_rows)[0], _ow_hooks.STANDING_VIA,
                  M.OWNER_ACTOR_KIND, env={}) is None)
        # THE CHAIN OVER A MIXED FILE. The field changes a row's BYTES, and the
        # hash covers whatever fields are present - so the question is not
        # whether a new row verifies but whether a file holding both generations
        # does. Same writer, same month, same file: an append reads the tail it
        # is chaining onto, and that tail is a row written before the field.
        _agp = os.path.join(tmp, "agentmix")
        os.makedirs(os.path.join(_agp, "j"))
        _agcfg = {"journal": {"dir": "j"}}
        _agactor = {"author": None, "sessionId": "ag-sess-1", "via": "hook"}
        _agname = "%s.ag-sess-1.jsonl" % time.strftime("%Y-%m", time.gmtime())
        _agold = {"v": 1, "ts": time.strftime("%Y-%m-%dT00:00:00Z",
                                              time.gmtime()),
                  "actor": dict(_agactor), "action": "manifest.edit",
                  "target": "", "summary": "written before the field existed",
                  "stateHash": None, "prev": M.genesis_prev(_agname)}
        _agold["hash"] = M.row_hash(_agold)
        with open(os.path.join(_agp, "j", _agname), "w",
                  encoding="utf-8") as fh:
            fh.write(M.canonical(_agold) + "\n")
        _agnewp = with_env(None, lambda: M.append(
            _agp, {"action": "manifest.edit", "target": "",
                   "summary": "written by a subagent",
                   "actor": dict(_agactor, agent="a6773d750dcfc821b")},
            config=_agcfg))
        _agver = M.verify(_agp, _agcfg)
        _agrows = M.read_file(os.path.join(_agp, "j", _agname))[0]
        check("ag6 one file holding a row from before the field and a row "
              "carrying it verifies clean, chain and all - the new row's `prev` "
              "is the OLD row's hash, so the two generations are one chain and "
              "not two: %r" % (_agver["findings"] + _agver["warnings"],),
              _agver["ok"] and not _agver["findings"]
              and not _agver["warnings"] and _agver["rows"] == 2
              and os.path.basename(_agnewp or "") == _agname
              and _agrows[1]["prev"] == _agold["hash"]
              and _agrows[0]["hash"] == _agold["hash"])
        check("ag7 ...and the old row is still readable as what it is: no "
              "agent, so nothing was back-filled onto a row nobody could ask. "
              "A migration that guessed here would have written the "
              "orchestrator over an unknown writer",
              "agent" not in _agrows[0]["actor"]
              and _agrows[1]["actor"]["agent"] == "a6773d750dcfc821b")

        # --- target: absolute-inside collapses, absolute-outside does not ------
        _tin = os.path.join(proj, "docs", "audit", "audit-plan.json")
        _tout = os.path.join(tmp, "elsewhere", "f.json")
        check("r15 an absolute target INSIDE the repo is stored repo-relative - "
              "before `file_hash`, which resolves both spellings to one file",
              M._normalise({"action": "x", "target": _tin},
                           project=proj)["target"]
              == "docs/audit/audit-plan.json"
              and M._normalise({"action": "x", "target": "docs/x.json"},
                               project=proj)["target"] == "docs/x.json")
        check("r15b an absolute target OUTSIDE the repo is left ALONE, against "
              "the instinct: it is `verify`'s drift-map KEY and `file_hash`'s "
              "argument, so collapsing it to a constant would make two files "
              "collide on one key and invent drift between them. The lint reports "
              "that case instead",
              M._normalise({"action": "x", "target": _tout},
                           project=proj)["target"] == _tout)

        # THE TRAP, NAMED RATHER THAN DISCOVERED: one file keyed twice in the
        # drift map, once absolutely by an old row and once relatively by a new
        # one. Worst case one spurious WARNING; never a finding, and never `ok`
        # going false.
        _dproj = os.path.join(tmp, "drifttrap")
        os.makedirs(os.path.join(_dproj, "docs"))
        _dfile = os.path.join(_dproj, "docs", "plan.json")
        with open(_dfile, "w", encoding="utf-8") as fh:
            fh.write("{}")
        M.append(_dproj, {"action": "manifest.edit", "target": _dfile,
                          "actor": {"sessionId": "s-d"}}, config=_ocfg)
        _dv = M.verify(_dproj, _ocfg)
        check("r16 a repo whose old rows keyed a target absolutely still verifies "
              "clean once new rows key it relatively - the cost is at most a "
              "warning about one file counted twice: %r" % (_dv["findings"],),
              _dv["ok"] and not _dv["findings"])

        check("v1 verify on a project with no journal is not a failure - "
              "'there is nothing to check' and 'the chain is broken' are "
              "different answers and must not print the same way",
              M.verify(os.path.join(tmp, "empty"))["exists"] is False)
    finally:
        _harness.remove_tree(tmp)

    # --- the row shape --------------------------------------------------------
    row = M._normalise({"action": "config.write", "target": ".claude/x.json"})
    check("n1 a normalised row carries the contract's fields and nothing invented",
          set(row) >= {"v", "ts", "action", "target", "summary", "actor"},
          repr(sorted(row)))
    check("n2 canonical() is stable across key order, which is what makes a hash "
          "over it mean anything",
          M.canonical({"b": 1, "a": 2}) == M.canonical({"a": 2, "b": 1}))
    check("n3 details are bounded: a value is evidence, not a payload",
          len(M.normalise_details({"changes": [{"id": "1", "field": "f",
                                                "from": "x" * 500,
                                                "to": "y"}]})["changes"][0]["from"])
          <= M.MAX_VALUE_CHARS + 8)

    # --- `reason` joined the allow-list ---------------------------------------
    # `/audit:task cancel` and `/audit:phase cancel` both pass one and
    # `commands/task.md` says the row carries it; the allow-list dropped it in
    # silence, so it was written, discarded and believed. rs3 is the half that
    # keeps the addition from turning the allow-list into a pass-through.
    _cancel = {"taskId": "P2.3", "phaseId": "P2",
               "reason": "search rewrite dropped; the endpoint stays as-is"}
    check("rs1 a cancel's reason SURVIVES into the row's details, spelled the "
          "way it was given",
          M.normalise_details(_cancel).get("reason")
          == "search rewrite dropped; the endpoint stays as-is",
          repr(M.normalise_details(_cancel)))
    # Read through `.get` with a default rather than by indexing: with the key
    # off the list again `normalise_details` returns None here, and a TypeError
    # would take the rest of this suite down instead of failing one case.
    _bounded = (M.normalise_details({"reason": "x" * 500}) or {}).get("reason")
    check("rs2 ...bounded like every other value. A key added to the list and "
          "not to the bound would be the one field a caller could use to put a "
          "payload in a committed file",
          len(_bounded or "") == M.MAX_VALUE_CHARS, repr(_bounded)[:40])
    check("rs3 SECOND-DIRECTION CASE: a key that is NOT on the list is still "
          "dropped. This passes on the pre-change code by construction and is "
          "the only case that fails if the loop stops consulting DETAILS_KEYS - "
          "`cancelledId` and `cascaded` are the two the cancel writer used to "
          "send into this silence, and they stay off the list on purpose: the "
          "cascade rides `changes`, and `phaseId` already carries the id",
          M.normalise_details({"phaseId": "P2", "cancelledId": "P2",
                               "cascaded": ["P2.1"], "nonsense": 1})
          == {"phaseId": "P2"},
          repr(M.normalise_details({"phaseId": "P2", "cancelledId": "P2",
                                    "cascaded": ["P2.1"], "nonsense": 1})))

    # --- `attempt` joined the allow-list ---------------------------------------
    # `/audit:task scope` now accepts a WIDENING of `files` on a task that is
    # already running, and without the attempt on the row a trail cannot tell a
    # scope written BEFORE the work from one that grew DURING it - every reader
    # would take the second for the first. Same three tests `reason` and `runId`
    # passed: `task.attempts` is a field of the PLAN and not something observed
    # about the machine, the value is bounded like every other, and the number is
    # already in the manifest the row is about.
    _widen = {"taskId": "P2.3", "phaseId": "P2", "attempt": 2,
              "changes": [{"id": "P2.3", "field": "files",
                           "from": ["a.ts"], "to": ["a.ts", "b.ts"]}]}
    check("wa1 a widening's attempt SURVIVES into the row's details as a "
          "number, beside the changes it dates",
          M.normalise_details(_widen).get("attempt") == 2,
          repr(M.normalise_details(_widen)))
    # A RECORDED ZERO IS A VALUE, which is `_manifest_io.recorded_attempt`'s whole
    # shape: two documented paths take the count back down, so 0 is a thing the
    # plan SAYS. A clip or a truthiness test that dropped it would leave the row
    # unable to tell "scoped before any attempt" from "nobody recorded one", and
    # those are the two readings this key exists to separate.
    check("wa2 ...and a recorded ZERO survives too - the one value a truthiness "
          "test would silently turn into an absent key, which is the exact "
          "ambiguity the key was added to remove",
          M.normalise_details({"taskId": "P2.3", "attempt": 0})
          == {"taskId": "P2.3", "attempt": 0},
          repr(M.normalise_details({"taskId": "P2.3", "attempt": 0})))

    # ROWS WRITTEN BEFORE THE KEY WAS ADDED, captured from the pre-change tree
    # (`git archive HEAD`) rather than regenerated here -- a fixture the current
    # code produced could not tell "old rows still verify" from "the current code
    # agrees with itself". The hashes below are the bytes that were on disk. The
    # middle row is a `task.cancel` whose caller PASSED a reason: its `details`
    # carries `phaseId` and `taskId` and no reason at all, which is the defect
    # itself preserved, and it is why rs6 can tell the two versions apart.
    _PRE_CHANGE_FILE = "2026-01.s-old.jsonl"
    _PRE_CHANGE_ROWS = [
        ('{"action":"task.add","actor":{"author":"ada","sessionId":"s-old","'
         'via":"cli"},"details":{"phaseId":"P1","taskId":"P1.1"},"hash":"d05'
         '25a6b60f561f6001dec1f13e0f3816f92f8730568cd7cd562f46df162a030","pr'
         'ev":"genesis:84631db4c1e0fe9950fe7e365ef42e8f207d369c6003958b671ca'
         '7ab079a5fe1","stateHash":"sha256:a30ba769a3fb334ae854f96e7261f4528'
         '8ed17e8f1fd1f37177b3c9b870dcb85","summary":"P1.1 added to P1: seed'
         '","target":"docs/audit/audit-plan.json","ts":"2026-01-05T09:00:00Z'
         '","v":2}'),
        ('{"action":"task.cancel","actor":{"author":"ada","sessionId":"s-old'
         '","via":"cli"},"details":{"phaseId":"P1","taskId":"P1.1"},"hash":"'
         'ddc93bebff08968ce1bb742f9e30db767effad75fae66464663e622c7b5f9e58",'
         '"prev":"d0525a6b60f561f6001dec1f13e0f3816f92f8730568cd7cd562f46df1'
         '62a030","stateHash":"sha256:a30ba769a3fb334ae854f96e7261f45288ed17'
         'e8f1fd1f37177b3c9b870dcb85","summary":"P1.1 cancelled: endpoint '
         'stays as-is","target":"docs/audit/audit-plan.json","ts":"2026-01-0'
         '5T09:05:00Z","v":2}'),
        ('{"action":"phase.update","actor":{"author":"ada","sessionId":"s-ol'
         'd","via":"cli"},"details":{"field":"status","from":"pending","phas'
         'eId":"P1","to":"done"},"hash":"4134cc7d360214b946ca856752c2c1cdc02'
         'b47f1483df0915599e03735d434b8","prev":"ddc93bebff08968ce1bb742f9e3'
         '0db767effad75fae66464663e622c7b5f9e58","stateHash":"sha256:a30ba76'
         '9a3fb334ae854f96e7261f45288ed17e8f1fd1f37177b3c9b870dcb85","summar'
         'y":"P1 status pending -> done","target":"docs/audit/audit-plan.jso'
         'n","ts":"2026-01-05T09:09:00Z","v":2}'),
    ]
    _rtmp = tempfile.mkdtemp(prefix="audit-journal-oldrows-")
    try:
        _rproj = os.path.join(_rtmp, "repo")
        os.makedirs(os.path.join(_rproj, "docs", "audit"))
        # The bytes the fixture's `stateHash` was taken over. Written first, so
        # `verify` compares the world against the row rather than warning about
        # drift it cannot explain.
        with open(os.path.join(_rproj, "docs", "audit", "audit-plan.json"),
                  "w", encoding="utf-8") as fh:
            fh.write('{"phases": []}\n')
        _rcfg = {"journal": {"enabled": True,
                             "dir": os.path.join(_rproj, "journal")}}
        _rdir = os.path.join(_rproj, "journal")
        os.makedirs(_rdir)
        with open(os.path.join(_rdir, _PRE_CHANGE_FILE), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(_PRE_CHANGE_ROWS) + "\n")
        _rrows = M.read_file(os.path.join(_rdir, _PRE_CHANGE_FILE))[0]
        check("rs4 the fixture really is PRE-change: its cancel row carries no "
              "reason, so rs6 below is measuring the addition and not the "
              "current code agreeing with itself",
              len(_rrows) == 3
              and "reason" not in _rrows[1]["details"]
              and _rrows[1]["action"] == "task.cancel",
              repr(_rrows[1].get("details")))
        _rver = M.verify(_rproj, _rcfg)
        check("rs5 every pre-change row STILL HASHES to the hex it was written "
              "with. The row hash covers whatever is in the row, so a key added "
              "to the allow-list must be invisible to a row that never had it",
              _rver["ok"] and not _rver["findings"] and _rver["rows"] == 3,
              repr(_rver["findings"] + _rver["warnings"]))
        _rhashes = [r["hash"] for r in _rrows]
        check("rs5b ...recomputed, not merely read back: `row_hash` over each "
              "stored row reproduces the stored hex. rs5 alone would pass on a "
              "verify that had quietly stopped hashing anything",
              [M.row_hash(r) for r in _rrows] == _rhashes, repr(_rhashes))
        # A NEW row appended onto the OLD chain, which is the migration that
        # actually happens: one journal file holding both.
        M.append(_rproj, {"ts": "2026-01-05T09:20:00Z", "action": "phase.cancel",
                          "actor": {"author": "ada", "sessionId": "s-old",
                                    "via": "cli"},
                          "target": "docs/audit/audit-plan.json",
                          "summary": "P1 cancelled: superseded",
                          "details": {"phaseId": "P1",
                                      "reason": "superseded"}},
                 config=_rcfg)
        _rrows2 = M.read_file(os.path.join(_rdir, _PRE_CHANGE_FILE))[0]
        check("rs6 a row written NOW carries the reason in its details...",
              len(_rrows2) == 4
              and _rrows2[3]["details"].get("reason") == "superseded",
              repr(_rrows2[3].get("details")))
        _rver2 = M.verify(_rproj, _rcfg)
        check("rs7 ...and the whole file still verifies with old and new rows "
              "chained together - the new row's `prev` is the old tail's hash, "
              "which is the only shape a live journal ever takes",
              _rver2["ok"] and not _rver2["findings"]
              and _rrows2[3]["prev"] == _rhashes[-1],
              repr(_rver2["findings"]))
    finally:
        _harness.remove_tree(_rtmp)

    # --- the cascade moved onto `changes`, and old cancel rows did not --------
    # A phase cancel closes the work still open inside it and handed those ids
    # over as `details.cascaded`, which the allow-list drops: the trail said a
    # phase had ended and never said what ended with it. The repair spells the
    # cascade as `changes` rather than putting a new key on the list, so
    # DETAILS_KEYS is unchanged -- and the row hash covers whatever is in the
    # row, so that has to be MEASURED against rows written before it rather
    # than reasoned about.
    #
    # THE ROW BELOW WAS WRITTEN BY THE PRE-CHANGE TREE and its hash is the hex
    # that was on disk. Its `details` are what that tree produced from a caller
    # passing `cancelledId` and `cascaded` as well -- both gone, the cascade
    # surviving only as prose in the summary, which is the defect preserved and
    # what lets cd3 tell the two versions apart. Regenerating it here would
    # compare the current code with itself and could not fail.
    _CASCADE_FILE = "2026-01.s-cascade.jsonl"
    _CASCADE_ROW = (
        ('{"action":"phase.cancel","actor":{"author":"ada","sessionId":"'
         's-cascade","via":"cli"},"details":{"phaseId":"P2","reason":"sh'
         'elved"},"hash":"00540ee78e6be7a0c3328efd0acabe09cf9dc70a9743b2'
         'd5376abea0d2cd4209","prev":"genesis:9716da542bf4f164d40135e08e'
         'f595d52119aff271d01cefff3a4f14ec4e3f17","stateHash":"sha256:a3'
         '0ba769a3fb334ae854f96e7261f45288ed17e8f1fd1f37177b3c9b870dcb85'
         '","summary":"P2 cancelled: shelved (also P2.2, P2.3, P2.4)","t'
         'arget":"docs/audit/audit-plan.json","ts":"2026-01-06T11:00:00Z'
         '","v":2}'))
    _ctmp = tempfile.mkdtemp(prefix="audit-journal-cascade-")
    try:
        _cproj = os.path.join(_ctmp, "repo")
        os.makedirs(os.path.join(_cproj, "docs", "audit"))
        with open(os.path.join(_cproj, "docs", "audit", "audit-plan.json"),
                  "w", encoding="utf-8") as fh:
            fh.write('{"phases": []}\n')
        _ccfg = {"journal": {"enabled": True,
                             "dir": os.path.join(_cproj, "journal")}}
        _cdir = os.path.join(_cproj, "journal")
        os.makedirs(_cdir)
        _cpath = os.path.join(_cdir, _CASCADE_FILE)
        with open(_cpath, "w", encoding="utf-8") as fh:
            fh.write(_CASCADE_ROW + "\n")
        _crows = M.read_file(_cpath)[0]
        check("cd1 the fixture really is PRE-change: the cascaded ids are in "
              "its SUMMARY and nowhere in its details, which is the silent drop "
              "itself and what makes cd3 a measurement of the repair",
              len(_crows) == 1
              and _crows[0]["action"] == "phase.cancel"
              and "P2.2" in _crows[0]["summary"]
              and "changes" not in _crows[0]["details"]
              and "cascaded" not in _crows[0]["details"],
              repr(_crows[0].get("details")))
        _cver = M.verify(_cproj, _ccfg)
        _chash = _crows[0]["hash"]
        check("cd2 ...and it STILL HASHES to the hex it was written with, "
              "recomputed by `row_hash` rather than read back - a cancel row "
              "already committed must not be disturbed by the writer above it "
              "learning a new shape",
              _cver["ok"] and not _cver["findings"] and _cver["rows"] == 1
              and M.row_hash(_crows[0]) == _chash,
              repr(_cver["findings"] + _cver["warnings"]))
        # A NEW-shape cancel row appended onto the OLD chain, which is the
        # migration that actually happens: one journal file holding both.
        M.append(_cproj, {"ts": "2026-01-06T11:30:00Z",
                          "action": "phase.cancel",
                          "actor": {"author": "ada", "sessionId": "s-cascade",
                                    "via": "cli"},
                          "target": "docs/audit/audit-plan.json",
                          "summary": "P3 cancelled: shelved (also P3.1)",
                          "details": {"phaseId": "P3", "reason": "shelved",
                                      "cancelledId": "P3",
                                      "changes": [{"id": "P3.1",
                                                   "field": "status",
                                                   "from": "in_progress",
                                                   "to": "cancelled"}]}},
                 config=_ccfg)
        _crows2 = M.read_file(_cpath)[0]
        _cdet2 = _crows2[1]["details"] if len(_crows2) > 1 else {}
        check("cd3 a row written NOW carries the cascade as a `changes` entry "
              "naming the status the task held - and `cancelledId` is STILL "
              "dropped beside it, so the repair added no vocabulary: %r"
              % (_cdet2,),
              len(_crows2) == 2
              and _cdet2.get("changes") == [{"id": "P3.1", "field": "status",
                                             "from": "in_progress",
                                             "to": "cancelled"}]
              and "cancelledId" not in _cdet2)
        _cver2 = M.verify(_cproj, _ccfg)
        check("cd4 ...and the whole file still verifies with the old and new "
              "cancel rows chained together - the new row's `prev` is the old "
              "one's hash, which is the only shape a live journal ever takes",
              _cver2["ok"] and not _cver2["findings"]
              and _crows2[1]["prev"] == _chash,
              repr(_cver2["findings"]))
    finally:
        _harness.remove_tree(_ctmp)

    # --- `summary` got a bound, and a cut one says so ------------------------
    # `details` is bounded three ways -- an allow-list, a clip per value, a cap
    # on the block -- and a block that hits the cap writes `truncated`, which
    # sends the reader to `summary`. `summary` had no bound at all, so the row
    # pointed at a field nothing had checked. A phase cancel is the case that
    # made it concrete: it names every task the cancel cascaded to.
    _long = "P4 cancelled: " + ("x" * M.MAX_SUMMARY_CHARS)
    _cut = M._clip_summary(_long)
    check("sm1 a summary past the bound is cut TO the bound, marker included - "
          "the marker is spent out of MAX_SUMMARY_CHARS rather than added on "
          "top of it, so the constant is a fact about the field a reader can "
          "measure: %r" % (len(_cut),),
          len(_cut) == M.MAX_SUMMARY_CHARS
          and _cut.endswith(M.SUMMARY_TRUNCATED)
          and _cut.count(M.SUMMARY_TRUNCATED) == 1)
    # A QUOTED TOOL OUTPUT is the one value kept past that bound, because its two
    # ends and its failure lines ARE the evidence and a second head-only cut would
    # lose the line that names the failure. The pair is the point: the quoted
    # value survives whole, and the same length of free text, one marker short of
    # an excerpt, is still cut -- so the exception cannot become "reason is long".
    _quoted = "git refused the commit (%s)" % (
        _excerpt.excerpt("p" * 400 + "\n\u2716 lint failed in lib/store.ts\n"
                         + "q" * 900 + "\nTAILEND"),)
    _kept = (M.normalise_details({"reason": _quoted}) or {}).get("reason")
    _plain = (M.normalise_details({"reason": "x" * len(_quoted)}) or {}).get("reason")
    check("vt1b a value carrying an excerpt's elision marker is kept whole, the "
          "failure line and the tail included, while free text of the same length "
          "is cut at MAX_VALUE_CHARS: %r / %r" % (_kept, len(_plain or "")),
          _kept == _quoted and len(_quoted) > M.MAX_VALUE_CHARS
          and "lib/store.ts" in _kept and _kept.endswith("TAILEND)")
          and len(_plain) == M.MAX_VALUE_CHARS)
    # Exactly AT the bound, not merely under it: an off-by-one here is the
    # difference between a field that is never cut for nothing and one that is.
    _exact = "y" * M.MAX_SUMMARY_CHARS
    _short = "P1.1 cancelled: endpoint stays as-is"
    check("sm2 SECOND-DIRECTION CASE: a summary that FITS comes back byte for "
          "byte and carries no marker, at the bound as well as under it. This "
          "passes on the pre-change code by construction and is the only case "
          "here that fails if the clip becomes unconditional - a marker on an "
          "uncut summary is the same lie as no marker on a cut one",
          M._clip_summary(_short) == _short
          and M._clip_summary(_exact) == _exact
          and M.SUMMARY_TRUNCATED not in M._clip_summary(_exact))
    _rowlong = M._normalise({"action": "phase.cancel", "summary": _long,
                             "target": "docs/audit/audit-plan.json"})
    check("sm3 ...and the bound is on the ROW, not on a helper nothing calls: "
          "`_normalise` is the one funnel every writer reaches `append` through, "
          "so the panel, the hook and audit-task all get it without asking",
          len(_rowlong["summary"]) == M.MAX_SUMMARY_CHARS
          and _rowlong["summary"].count(M.SUMMARY_TRUNCATED) == 1
          and M._normalise({"action": "a", "summary": _short})["summary"]
          == _short)

    # THE ROW BELOW WAS WRITTEN BY THE PRE-CHANGE TREE and its hash is the hex
    # that was on disk. Its summary is a phase cancel naming every cascaded task
    # id, unbounded, which is the defect preserved -- and it is what lets sm6
    # tell the two versions apart on ONE input. Regenerating it here would
    # compare the current code with itself and could not fail. The row hash
    # covers whatever is in the row, so "old rows still verify" has to be
    # measured against bytes this code did not produce.
    _SUM_FILE = "2026-01.s-wide.jsonl"
    _SUM_ROW = (
        '{"action":"phase.cancel","actor":{"author":"ada","sessionId":"'
        's-wide","via":"cli"},"details":{"phaseId":"P4","reason":"aband'
        'oned after the spike"},"hash":"b4c9f06129aa64e3d8ef7940006cc8b'
        '2134d145672859cea76a4503a958ee275","prev":"genesis:d1696f3c05a'
        'adffe1608eb45e3600f8149a85b46589943756a2118399f94c252","stateH'
        'ash":"sha256:a30ba769a3fb334ae854f96e7261f45288ed17e8f1fd1f371'
        '77b3c9b870dcb85","summary":"P4 cancelled: the whole approach w'
        'as abandoned after the spike (also P4.1, P4.2, P4.3, P4.4, P4.'
        '5, P4.6, P4.7, P4.8, P4.9, P4.10, P4.11, P4.12, P4.13, P4.14, '
        'P4.15, P4.16, P4.17, P4.18, P4.19, P4.20, P4.21, P4.22, P4.23,'
        ' P4.24, P4.25, P4.26, P4.27, P4.28, P4.29, P4.30, P4.31, P4.32'
        ', P4.33, P4.34, P4.35, P4.36, P4.37, P4.38, P4.39, P4.40, P4.4'
        '1, P4.42, P4.43, P4.44, P4.45, P4.46, P4.47, P4.48, P4.49, P4.'
        '50, P4.51, P4.52, P4.53, P4.54, P4.55, P4.56, P4.57, P4.58, P4'
        '.59, P4.60)","target":"docs/audit/audit-plan.json","ts":"2026-'
        '01-07T08:00:00Z","v":2}')
    _stmp = tempfile.mkdtemp(prefix="audit-journal-summary-")
    try:
        _sproj = os.path.join(_stmp, "repo")
        os.makedirs(os.path.join(_sproj, "docs", "audit"))
        with open(os.path.join(_sproj, "docs", "audit", "audit-plan.json"),
                  "w", encoding="utf-8") as fh:
            fh.write('{"phases": []}\n')
        _scfg = {"journal": {"enabled": True,
                             "dir": os.path.join(_sproj, "journal")}}
        _sdir = os.path.join(_sproj, "journal")
        os.makedirs(_sdir)
        _spath = os.path.join(_sdir, _SUM_FILE)
        with open(_spath, "w", encoding="utf-8") as fh:
            fh.write(_SUM_ROW + "\n")
        _srows = M.read_file(_spath)[0]
        _sfix = _srows[0]["summary"]
        check("sm4 the fixture really is PRE-change: its summary is past the "
              "bound and says nothing about being cut, which is the one-sided "
              "bound itself and what makes sm6 a measurement of the repair: %r"
              % (len(_sfix),),
              len(_srows) == 1 and len(_sfix) > M.MAX_SUMMARY_CHARS
              and M.SUMMARY_TRUNCATED not in _sfix
              and _srows[0]["action"] == "phase.cancel")
        _sver = M.verify(_sproj, _scfg)
        _shash = _srows[0]["hash"]
        check("sm5 ...and it STILL HASHES to the hex it was written with, "
              "recomputed by `row_hash` rather than read back. A bound added to "
              "a field changes how a NEW row hashes and must be invisible to "
              "one already committed",
              _sver["ok"] and not _sver["findings"] and _sver["rows"] == 1
              and M.row_hash(_srows[0]) == _shash,
              repr(_sver["findings"] + _sver["warnings"]))
        # The SAME summary the fixture was written from, through the current
        # normaliser: one input, two versions, two answers.
        _snow = M._normalise({"action": "phase.cancel", "summary": _sfix,
                              "target": "docs/audit/audit-plan.json"})["summary"]
        check("sm6 a row written NOW from the fixture's own summary is cut and "
              "SAYS it was cut, where the committed one was neither - and it "
              "still names the phase it opened with, because the cut takes the "
              "tail: %r" % (_snow[-40:],),
              _snow != _sfix and len(_snow) == M.MAX_SUMMARY_CHARS
              and _snow.count(M.SUMMARY_TRUNCATED) == 1
              and _snow.startswith("P4 cancelled:"))
        M.append(_sproj, {"ts": "2026-01-07T08:30:00Z",
                          "action": "phase.cancel",
                          "actor": {"author": "ada", "sessionId": "s-wide",
                                    "via": "cli"},
                          "target": "docs/audit/audit-plan.json",
                          "summary": _sfix,
                          "details": {"phaseId": "P4", "reason": "shelved"}},
                 config=_scfg)
        _srows2 = M.read_file(_spath)[0]
        _sver2 = M.verify(_sproj, _scfg)
        check("sm7 ...and the file verifies with the unbounded old row and the "
              "bounded new one chained together - the new row's `prev` is the "
              "old one's hash, which is the only shape a live journal takes",
              len(_srows2) == 2 and _sver2["ok"] and not _sver2["findings"]
              and _srows2[1]["prev"] == _shash
              and _srows2[1]["summary"] == _snow,
              repr(_sver2["findings"]))
    finally:
        _harness.remove_tree(_stmp)

    # --- ...and so did a `details` value -------------------------------------
    # `summary` got a bound AND a marker above. `_clip` had the bound and no
    # marker, one level down and inside the one block that ALSO writes
    # `truncated` when it drops change entries -- so a reader of these rows has
    # been taught that this row type announces a cut, and then a value the clip
    # shortened said nothing at all. A short value and a shortened one were
    # indistinguishable in a file that is committed on purpose.
    _vlong = "z" * (M.MAX_VALUE_CHARS * 3)
    _vcut = (M.normalise_details({"reason": _vlong}) or {}).get("reason") or ""
    check("vt1 a details value past the bound is cut TO the bound, marker "
          "included - spent out of MAX_VALUE_CHARS the way the summary's is, so "
          "the constant stays a fact about the field a reader can measure: %r"
          % (len(_vcut),),
          len(_vcut) == M.MAX_VALUE_CHARS
          and _vcut.endswith(M.VALUE_TRUNCATED)
          and _vcut.count(M.VALUE_TRUNCATED) == 1)
    # Exactly AT the bound, not merely under it: an off-by-one here is the
    # difference between a value that is never marked for nothing and one that is.
    _vexact = (M.normalise_details({"reason": "w" * M.MAX_VALUE_CHARS})
               or {}).get("reason")
    _vshort = (M.normalise_details({"reason": "endpoint stays as-is"})
               or {}).get("reason")
    check("vt2 SECOND-DIRECTION CASE: a value that FITS comes back byte for "
          "byte and carries no marker, at the bound as well as under it. This "
          "passes on the pre-change code by construction and is the only case "
          "here that fails if the clip becomes unconditional - a marker on an "
          "uncut value is the same lie as no marker on a cut one",
          _vshort == "endpoint stays as-is"
          and _vexact == "w" * M.MAX_VALUE_CHARS
          and M.VALUE_TRUNCATED not in (_vexact or ""))
    # COUNTED OVER THE WHOLE CANONICAL BLOCK, not asserted of the one field the
    # repair was written against: `changes` entries go through the same clip, and
    # a marker added at a single call site would pass any per-field assertion.
    _vdet = M.normalise_details({"reason": _vlong, "taskId": "P5.2",
                                 "changes": [{"id": "P5.1", "field": "outcome",
                                              "from": _vlong, "to": "done"}]})
    _vtext = M.canonical(_vdet)
    check("vt3 every value the block clips carries the marker, and every value "
          "that fits still does not: %r"
          % (_vtext.count(M.VALUE_TRUNCATED),),
          _vtext.count(M.VALUE_TRUNCATED) == 2
          and _vdet["changes"][0]["to"] == "done"
          and _vdet["taskId"] == "P5.2")
    _vstruct = (M.normalise_details({"reason": ["y" * 400]})
                or {}).get("reason") or ""
    check("vt3b a structured value is spelled canonically and THEN bounded, so "
          "the marker lands on what would actually be written - a canonical "
          "spelling cut mid-brace is not JSON any more and had nothing on it to "
          "say why: %r" % (_vstruct[-16:],),
          len(_vstruct) == M.MAX_VALUE_CHARS
          and _vstruct.startswith('["y')
          and _vstruct.endswith(M.VALUE_TRUNCATED))
    # THE TWO MARKERS MUST NOT ANSWER EACH OTHER'S QUESTION. `truncated` is a
    # claim about the change LIST; the in-band marker is a claim about ONE value.
    # Both arms are needed: a per-value marker that raised the flag would tell
    # every reader that entries were dropped when none were, and a flag that
    # stopped being written would lose the only thing that says entries WERE.
    _vflagless = M.normalise_details({"reason": _vlong,
                                      "changes": [{"id": "P5.1", "field": "f",
                                                   "from": "a", "to": "b"}]})
    _vflagged = M.normalise_details(
        {"reason": _vlong,
         "changes": [{"id": "P5.%d" % i, "field": "f", "from": "a", "to": "b"}
                     for i in range(M.MAX_CHANGES + 4)]})
    check("vt4 a value marked as cut does NOT set the block's `truncated` flag, "
          "and a change list that was cut still does - the two are never the "
          "same statement, so they cannot contradict each other: %r"
          % (sorted(_vflagless),),
          "truncated" not in _vflagless
          and _vflagless["reason"].endswith(M.VALUE_TRUNCATED)
          and _vflagged.get("truncated") is True
          and len(_vflagged["changes"]) == M.MAX_CHANGES)

    # THE ROW BELOW WAS WRITTEN BY THE PRE-CHANGE TREE and its hash is the hex
    # that was on disk. Its `reason` is a cancel justification the clip cut at
    # the bound and said nothing about, which is the silence itself preserved --
    # and it is what lets vt7 tell the two versions apart on ONE input.
    # Regenerating it here would compare the current code with itself and could
    # not fail. The row hash covers whatever is in the row, so "old rows still
    # verify" has to be measured against bytes this code did not produce.
    _VAL_FILE = "2026-01.s-value.jsonl"
    _VAL_REASON = ("the search rewrite is dropped: the endpoint stays as it is "
                   "until the ranking work lands, and the two teams agreed to "
                   "revisit it after the index migration")
    _VAL_ROW = (
        '{"action":"task.cancel","actor":{"author":"ada","sessionId":"s-value",'
        '"via":"cli"},"details":{"phaseId":"P5","reason":"the search rewrite is '
        'dropped: the endpoint stays as it is until the ranking work lands, and '
        'the two teams agreed to rev","taskId":"P5.2"},"hash":"a6a03341f148b7e6'
        'b8ed86382912b2f4b99f8545d172d88f920da9b98f151adc","prev":"genesis:5ae0'
        'b4d100d361fec025eb1a7074e0d546df3e64cacd02c9991d8b1b7354bd6d","stateHa'
        'sh":"sha256:a30ba769a3fb334ae854f96e7261f45288ed17e8f1fd1f37177b3c9b87'
        '0dcb85","summary":"P5.2 cancelled: superseded by the ranking work","ta'
        'rget":"docs/audit/audit-plan.json","ts":"2026-01-08T07:00:00Z","v":2}')
    _vtmp = tempfile.mkdtemp(prefix="audit-journal-value-")
    try:
        _vproj = os.path.join(_vtmp, "repo")
        os.makedirs(os.path.join(_vproj, "docs", "audit"))
        with open(os.path.join(_vproj, "docs", "audit", "audit-plan.json"),
                  "w", encoding="utf-8") as fh:
            fh.write('{"phases": []}\n')
        _vcfg = {"journal": {"enabled": True,
                             "dir": os.path.join(_vproj, "journal")}}
        _vdir = os.path.join(_vproj, "journal")
        os.makedirs(_vdir)
        _vpath = os.path.join(_vdir, _VAL_FILE)
        with open(_vpath, "w", encoding="utf-8") as fh:
            fh.write(_VAL_ROW + "\n")
        _vrows = M.read_file(_vpath)[0]
        _vfix = _vrows[0]["details"]["reason"]
        check("vt5 the fixture really is PRE-change: its reason sits exactly ON "
              "the bound with no marker, ending mid-word - which reads as a "
              "reason that ended there, and is the silent clip itself: %r"
              % (_vfix[-14:],),
              len(_vrows) == 1
              and _vfix == _VAL_REASON[:M.MAX_VALUE_CHARS]
              and M.VALUE_TRUNCATED not in _vfix
              and _vrows[0]["action"] == "task.cancel")
        _vver = M.verify(_vproj, _vcfg)
        _vhash = _vrows[0]["hash"]
        check("vt6 ...and it STILL HASHES to the hex it was written with, "
              "recomputed by `row_hash` rather than read back. A marker changes "
              "how a NEW row hashes and must be invisible to one already "
              "committed",
              _vver["ok"] and not _vver["findings"] and _vver["rows"] == 1
              and M.row_hash(_vrows[0]) == _vhash,
              repr(_vver["findings"] + _vver["warnings"]))
        # The SAME reason the fixture was written from, through the current
        # normaliser: one input, two versions, two answers.
        _vnow = M.normalise_details({"reason": _VAL_REASON})["reason"]
        check("vt7 a row written NOW from the fixture's own reason is cut and "
              "SAYS it was cut, where the committed one was cut and silent - "
              "and it still opens on the sentence, because the cut takes the "
              "tail: %r" % (_vnow[-24:],),
              _vnow != _vfix and len(_vnow) == M.MAX_VALUE_CHARS
              and _vnow.count(M.VALUE_TRUNCATED) == 1
              and _vnow.startswith("the search rewrite is dropped:"))
        M.append(_vproj, {"ts": "2026-01-08T07:30:00Z", "action": "task.cancel",
                          "actor": {"author": "ada", "sessionId": "s-value",
                                    "via": "cli"},
                          "target": "docs/audit/audit-plan.json",
                          "summary": "P5.3 cancelled: superseded",
                          "details": {"phaseId": "P5", "taskId": "P5.3",
                                      "reason": _VAL_REASON}},
                 config=_vcfg)
        _vrows2 = M.read_file(_vpath)[0]
        _vver2 = M.verify(_vproj, _vcfg)
        check("vt8 ...and the file verifies with the silently-clipped old row "
              "and the marked new one chained together - the new row's `prev` "
              "is the old one's hash, which is the only shape a live journal "
              "takes",
              len(_vrows2) == 2 and _vver2["ok"] and not _vver2["findings"]
              and _vrows2[1]["prev"] == _vhash
              # Measured against the BOUND and the marker, not against `_vnow`:
              # comparing the appended row with a value this same code just
              # produced is the current code agreeing with itself, and would
              # hold on the silent version too.
              and len(_vrows2[1]["details"]["reason"]) == M.MAX_VALUE_CHARS
              and _vrows2[1]["details"]["reason"].endswith(M.VALUE_TRUNCATED),
              repr(_vver2["findings"]))
    finally:
        _harness.remove_tree(_vtmp)

    # --- mu/av/sa: a divergence, its merge, and the session a file belongs to --
    def _merge_cases(check):
        """One journal file on two branches, both written by the REAL writer.

        A hand-composed chain proves nothing about what `append` produces, so
        both sides here start from the same copied bytes -- which is what a
        branch actually is -- and every row on either side goes through
        `append`."""
        mcfg = {"journal": {"dir": "j"}}
        mtmp = tempfile.mkdtemp(prefix="journal-merge-")
        try:
            def put(root, action, summary, ts):
                return M.append(root, {"action": action, "target": "",
                                       "summary": summary, "ts": ts,
                                       "actor": {"sessionId": "s-div",
                                                 "via": "hook"}}, config=mcfg)

            def only(root):
                return M.journal_files(M.journal_dir(root, mcfg))[0]

            base = os.path.join(mtmp, "base")
            os.makedirs(base)
            put(base, "manifest.edit", "base-1", "2026-05-01T00:00:00Z")
            put(base, "manifest.edit", "base-2", "2026-05-01T00:00:01Z")
            name = os.path.basename(only(base))
            ours_root = os.path.join(mtmp, "ours")
            theirs_root = os.path.join(mtmp, "theirs")
            for root in (ours_root, theirs_root):
                shutil.copytree(base, root)
            # `theirs-1` sits BETWEEN ours' two rows, which is the shape the old
            # byte-prefix anchor could not survive: ours' second row keeps its
            # content and gets a new `prev`, so HEAD's bytes stop being a prefix
            # of a sound resolution. av4 is that half.
            put(ours_root, "task.complete", "ours-1", "2026-05-02T00:00:00Z")
            put(ours_root, "task.commit", "ours-2", "2026-05-05T00:00:00Z")
            put(theirs_root, "task.complete", "theirs-1", "2026-05-03T00:00:00Z")
            ours = M.read_file(only(ours_root))[0]
            theirs = M.read_file(only(theirs_root))[0]
            check("mu0 the fixture is a real divergence written by the real "
                  "writer: two shared rows, then two on one side and one on the "
                  "other, and neither file is a prefix of the other",
                  len(ours) == 4 and len(theirs) == 3
                  and M._common_prefix(ours, theirs) == 2
                  and ours[2]["hash"] != theirs[2]["hash"],
                  repr((len(ours), len(theirs))))

            res = M.merge_rows(ours, theirs, name)
            _sums = [r.get("summary") for r in res["rows"]]
            check("mu1 the union comes out in TIMESTAMP order with the other "
                  "side's row interleaved, and a `%s` row last: %r"
                  % (M.MERGE_ACTION, _sums),
                  res["ok"] and not res["refusals"]
                  and _sums[:5] == ["base-1", "base-2", "ours-1", "theirs-1",
                                    "ours-2"]
                  and res["rows"][-1]["action"] == M.MERGE_ACTION,
                  repr(res["refusals"] or _sums))
            check("mu2 nothing is dropped and nothing is added but the marker: "
                  "%d in, %d out" % (len(ours) + len(theirs) - res["shared"],
                                     len(res["rows"])),
                  res["shared"] == 2 and res["oursOnly"] == 2
                  and res["theirsOnly"] == 1
                  and len(res["rows"]) == len(ours) + len(theirs)
                  - res["shared"] + 1, repr(res))
            # SECOND DIRECTION, and the one that says re-chaining is not forgery:
            # a merge that rewrote a row's content would still produce a file
            # that verifies, so the assertion has to be about CONTENT and not
            # about the chain holding.
            #
            # COUNTED, NOT MERELY FOUND. This asserted `set(_in) <= set(_out)`
            # while its label claimed every row survives byte for byte, and set
            # inclusion cannot see a row that arrived twice or a duplicate that
            # was dropped -- the shape the label was promising to catch. The
            # expectation is spelled out instead: ours' rows plus the rows
            # theirs holds BEYOND the shared prefix, each exactly once, which is
            # what a union of two divergent copies is. The shared rows come
            # through `ours[:shared]` and equal-hash rows have equal content, so
            # which side they are read off does not matter. The marker is the
            # one row the merge adds, and mu1 is what pins it last.
            #
            # WHAT THIS FIXTURE CANNOT SHOW, said rather than implied: every row
            # in it says something different, so no duplicate exists here to be
            # dropped. mu14 is the fixture that carries one -- the same content
            # recorded by both copies -- and counts it out loud. What the count
            # buys HERE is the other half inclusion could not see: a row the
            # merge emitted more times than it was handed.
            _in = ([M.row_content(r) for r in ours]
                   + [M.row_content(r) for r in theirs[res["shared"]:]])
            _out = [M.row_content(r) for r in res["rows"][:-1]]
            _drift = sorted([(_in.count(c), _out.count(c), c[:48])
                             for c in set(_in) | set(_out)
                             if _in.count(c) != _out.count(c)])
            check("mu3 every input row's CONTENT survives byte for byte and "
                  "arrives exactly as often as it went in - only `prev`/`hash` "
                  "were recomputed, which is the whole claim re-chaining rests "
                  "on. Rows whose count moved: %r" % (_drift,),
                  sorted(_in) == sorted(_out))
            check("mu4 ...and `relinked` counts only the rows whose link "
                  "actually moved, so it is smaller than the tail: %d re-linked "
                  "of %d rows" % (res["relinked"], len(res["rows"])),
                  res["relinked"] == 2, repr(res["relinked"]))
            _stretch = [res.get("relinkedAfter"), res.get("relinkedThrough")]
            check("mu4b ...and the result says WHERE the re-chained stretch "
                  "lies - after the last row both copies held, through the last "
                  "re-chained row, the marker added after it not counted: %r"
                  % (_stretch,),
                  _stretch == [ours[1]["hash"], res["rows"][-2]["hash"]]
                  and all(key in M.DETAILS_KEYS
                          for key in ("relinkedAfter", "relinkedThrough")))
            # `.get` and a guarded index THROUGHOUT this group, because a case
            # that raises is a case that took every case after it down with it
            # and named none of them: proving these red means deleting the
            # marker and deleting the field, and both make a key absent.
            _marker = res["rows"][-1] if res["rows"] else {}
            check("mu5 the marker row says what was done to the file and names "
                  "both inputs by a digest, so the trail itself records the "
                  "re-chaining rather than leaving it to git alone",
                  (_marker.get("actor") or {}).get("via") == M.MERGE_VIA
                  and name in (_marker.get("summary") or "")
                  and M.rows_digest(ours) in (_marker.get("summary") or "")
                  and M.rows_digest(theirs) in (_marker.get("summary") or "")
                  and _marker.get("target") == ""
                  and _marker.get("stateHash", "unset") is None,
                  repr(_marker))
            # The half that makes the verb usable rather than merely present:
            # the file it writes has to be one `verify` calls clean.
            M.write_merged(only(ours_root), M.merge_text(res["rows"]))
            _mver = M.verify(ours_root, mcfg)
            check("mu6 the merged file WRITES BACK and verifies clean - every "
                  "row hashes to its own contents and follows the row before "
                  "it, from the genesis the file name seeds",
                  _mver["ok"] and not _mver["findings"]
                  and _mver["rows"] == len(res["rows"]),
                  repr(_mver["findings"]))

            # --- the three refusals, each on its own fixture ------------------
            # An abandoned first attempt at the tie fixture stood here: two
            # locals and a whole `merge_rows` whose result nothing read, which
            # is a case that looks like coverage and is none. `ruff`'s own
            # unused-local rule cannot see it either, because the underscore
            # prefix every local in
            # this suite wears matches its dummy-variable pattern. The tie
            # fixture that works is the one below, built one row DEEPER.
            _same_ts = os.path.join(mtmp, "same-ts")
            shutil.copytree(base, _same_ts)
            put(_same_ts, "task.cancel", "collides", "2026-05-02T00:00:00Z")
            _collide = M.read_file(only(_same_ts))[0]
            _res_tie = M.merge_rows(ours, _collide, name)
            check("mu7 REFUSAL 1: two rows at ONE timestamp saying different "
                  "things is refused, and the refusal names both and says why "
                  "nothing can order them: %s"
                  % (_output.some_of(_res_tie["refusals"]),),
                  not _res_tie["ok"] and not _res_tie["rows"]
                  and len(_res_tie["refusals"]) == 1
                  and "2026-05-02T00:00:00Z" in _res_tie["refusals"][0]
                  and "task.complete(" in _res_tie["refusals"][0]
                  and "task.cancel(" in _res_tie["refusals"][0],
                  repr(_res_tie["refusals"]))
            _broken = [dict(r) for r in theirs]
            _broken[2] = dict(_broken[2])
            _broken[2]["summary"] = "edited after it was written"
            _res_broken = M.merge_rows(ours, _broken, name)
            check("mu8 REFUSAL 2: a row that does not hash to its own contents "
                  "is refused and SAID to have been already broken - a merge "
                  "would have recomputed that hash and laundered it: %s"
                  % (_output.some_of(_res_broken["refusals"]),),
                  not _res_broken["ok"] and not _res_broken["rows"]
                  and any("does not hash to its own contents" in f
                          and "already broken" in f
                          for f in _res_broken["refusals"]),
                  repr(_res_broken["refusals"]))
            _other = os.path.join(mtmp, "stranger")
            os.makedirs(_other)
            put(_other, "manifest.edit", "not-related-1",
                "2026-05-01T00:00:00Z")
            put(_other, "manifest.edit", "not-related-2",
                "2026-05-01T00:00:01Z")
            _stranger_file = only(_other)
            _stranger = M.read_file(_stranger_file)[0]
            _res_far = M.merge_rows(ours, _stranger, name)
            check("mu9 REFUSAL 3: two files that share no leading row are two "
                  "unrelated chains rather than one divergence, and unioning "
                  "them would invent a common past: %s"
                  % (_output.some_of(_res_far["refusals"]),),
                  not _res_far["ok"] and not _res_far["rows"]
                  and any("share no leading row" in f
                          for f in _res_far["refusals"]),
                  repr(_res_far["refusals"]))
            # THE FIXTURE HAD TO BE CHECKED, not assumed: the stranger is a
            # different PROJECT but the same writer and month, so it carries the
            # same file name and begins at the SAME genesis. That is what makes
            # mu9 the no-common-prefix refusal rather than the genesis one -
            # two whole files, both valid under this name, sharing no history.
            check("mu9b ...and mu9 is that refusal and not the genesis one: the "
                  "stranger is a whole file under this very name, so only its "
                  "history is unrelated: %r"
                  % ([f[:32] for f in _res_far["refusals"]],),
                  os.path.basename(_stranger_file) == name
                  and _stranger[0]["prev"] == M.genesis_prev(name)
                  and len(_res_far["refusals"]) == 1,
                  repr(os.path.basename(_stranger_file)))

            _res_torn = M.merge_rows(ours, theirs, name, torn=("theirs",))
            check("mu10 a TORN input is refused: a partial line is not a row, "
                  "so a merge that read past it would drop those bytes with "
                  "nothing in the output to say they were ever there",
                  not _res_torn["ok"]
                  and any("partial line" in f for f in _res_torn["refusals"]),
                  repr(_res_torn["refusals"]))
            _undated = [dict(r) for r in theirs]
            _undated[2] = dict(_undated[2])
            del _undated[2]["ts"]
            _undated[2]["hash"] = M.row_hash(_undated[2])
            _res_undated = M.merge_rows(ours, _undated, name)
            check("mu11 a divergent row with NO timestamp is refused - "
                  "timestamp order is the only order a merge has between two "
                  "copies, so there is nowhere to put it",
                  not _res_undated["ok"]
                  and any("carry no timestamp" in f
                          for f in _res_undated["refusals"]),
                  repr(_res_undated["refusals"]))
            _res_name = M.merge_rows(ours, theirs, "2026-05.someone-else.jsonl")
            check("mu12 a name that does not seed these chains is refused: the "
                  "genesis is derived from the BASENAME, so writing the result "
                  "under the wrong name would produce a file that cannot verify",
                  not _res_name["ok"]
                  and any("does not begin at the genesis" in f
                          for f in _res_name["refusals"]),
                  repr(_res_name["refusals"]))

            # --- and the answers that are NOT refusals ------------------------
            _res_ff = M.merge_rows(ours, ours[:2], name)
            check("mu13 one side being a PREFIX of the other is no divergence "
                  "and no error: the longer copy already holds every row, "
                  "nothing is re-chained and no marker row is added",
                  _res_ff["ok"] and _res_ff["relinked"] == 0
                  and not _res_ff["divergent"]
                  and len(_res_ff["rows"]) == len(ours)
                  and _res_ff["rows"][-1]["action"] != M.MERGE_ACTION
                  and any("no divergence" in n for n in _res_ff["notes"]),
                  repr((_res_ff["notes"], _res_ff["relinked"])))
            check("mu13b ...and a merge that re-chained nothing names no "
                  "re-chained stretch: %r"
                  % ([_res_ff.get("relinkedAfter"),
                      _res_ff.get("relinkedThrough")],),
                  "relinkedAfter" in _res_ff
                  and _res_ff.get("relinkedAfter") is None
                  and _res_ff.get("relinkedThrough") is None)
            # A row both sides recorded IDENTICALLY right after the split folds
            # into the common prefix instead (same content, same `prev`, so the
            # same hash) - which is why the tie has to be built one row DEEPER,
            # where the two copies place the same content on different pasts.
            _twin = os.path.join(mtmp, "twin")
            shutil.copytree(base, _twin)
            put(_twin, "task.cancel", "twin-only", "2026-05-03T00:00:00Z")
            put(_twin, "task.commit", "ours-2", "2026-05-05T00:00:00Z")
            _res_twin = M.merge_rows(ours, M.read_file(only(_twin))[0], name)
            check("mu14 a row BOTH copies recorded at one timestamp, saying the "
                  "same thing, is kept TWICE and counted out loud - dropping "
                  "one is a guess that two identical rows were one event, and a "
                  "union guesses nothing: %r" % (_res_twin["notes"],),
                  _res_twin["ok"] and _res_twin["identical"] == 2
                  and [r.get("summary")
                       for r in _res_twin["rows"]].count("ours-2") == 2
                  and any("BOTH copies are kept" in n
                          for n in _res_twin["notes"]),
                  repr((_res_twin["identical"], _res_twin["notes"])))
            # `a` is deliberately NOT in timestamp order: a stable sort on `ts`
            # would emit a2, b1, a1 and thereby reorder `a` against itself,
            # which is the one thing a merge of two recorded chains may not do.
            _a = [{"ts": "2026-05-09T00:00:00Z", "side": "a1"},
                  {"ts": "2026-05-04T00:00:00Z", "side": "a2"}]
            _b = [{"ts": "2026-05-06T00:00:00Z", "side": "b1"}]
            _order = [r["side"] for r in M._merge_tails(_a, _b)]
            check("mu15 the interleave is a MERGE and never a sort: each side "
                  "comes out in the order it went in even when its own rows are "
                  "not in timestamp order, where a sort would have reordered "
                  "one against itself: %r" % (_order,),
                  [s for s in _order if s.startswith("a")] == ["a1", "a2"]
                  and _order == ["b1", "a1", "a2"])

            # `write_merged` RAISES where `append` returns False, and the two
            # contracts are opposite on purpose: `append` records a write that
            # already succeeded, so a failure there must not be reported as the
            # write failing - while this IS the write, and a caller told it went
            # fine would go on to commit a conflicted file.
            #
            # THE FIXTURE HAS TO REACH `os.replace`, AND THE FIRST ONE DID NOT.
            # It named a path under a directory that does not exist, so
            # `_acquire` died opening the lock beside it and the try/except this
            # case is named for was never entered - proved by mutation: turning
            # that block's `raise` into a `return` of the path, which reports a
            # write that failed as one that succeeded, left the whole suite
            # green. The leftover half could not fail either, because it
            # searched the temp ROOT while the temporary would have been written
            # one directory down, in a directory that was not there.
            #
            # A destination that EXISTS AS A DIRECTORY reaches it: the lock is
            # taken beside it, the temporary is written, and no platform will
            # rename a file onto a directory. The three properties of that
            # branch then fail apart, which is why they are three cases.
            _blocked = os.path.join(mtmp, "blocked")
            os.makedirs(_blocked)
            _dest = os.path.join(_blocked, "x.jsonl")
            os.makedirs(_dest)
            _bad = _harness.attempt(M.write_merged, _dest, "{}")
            check("mu16 a merge that could not be written says so by RAISING, "
                  "where `append` in the same position returns False - and the "
                  "destination it could not replace is untouched: %r" % (_bad,),
                  _bad[0] is False and os.path.isdir(_dest))
            check("mu16b ...and it leaves no half-written temporary behind IN "
                  "THE DIRECTORY IT WOULD HAVE WRITTEN ONE INTO - `.jsonl` is "
                  "what `journal_files` matches, so such a file would never be "
                  "read, but it would sit in `git status` as an untracked file "
                  "in the trail's own directory, which is exactly the shape "
                  "`guard-bash-writes` reports: %r"
                  % (sorted(os.listdir(_blocked)),),
                  not [n for n in os.listdir(_blocked)
                       if n.endswith(".merged")])
            # SECOND DIRECTION on the same branch, and the only thing that can
            # reach the `finally`: an append and a merge take ONE lock per file,
            # so a write that raised while holding it would refuse every writer
            # after it for the lock's whole stale window - a journal that has
            # gone read-only with nothing saying so.
            os.rmdir(_dest)
            _after = _harness.attempt(M.write_merged, _dest, "{}")
            # `isfile` as well as the outcome, because proving the mv cases red
            # means mutating `write_merged` into one that RETURNS without
            # writing - and an unguarded `open` here would then raise, take
            # every case after it out of the run and name none of them.
            # The assertion below still fails when nothing was written.
            _wrote = None
            if _after[0] is True and os.path.isfile(_dest):
                with open(_dest, "r", encoding="utf-8") as fh:
                    _wrote = fh.read()
            check("mu16c ...and the lock it took is RELEASED even though the "
                  "write raised, so the next writer of that file is not turned "
                  "away by a lock nobody holds: %r" % (_after,),
                  _after[0] is True and _wrote == "{}")

            # --- mv: the grade and the replace are ONE lock hold ---------------
            # The command used to read the target, grade the result against it
            # and only then call this - so the read happened before any lock
            # existed and a row appended in between was graded by nobody and
            # deleted by `os.replace`, at exit 0, with `verify` calling the
            # survivors clean. The repair is that `write_merged` reads, grades
            # and replaces inside one `_acquire`, and the grader is what the
            # caller hands in.
            #
            # ASSERTED FROM INSIDE THE GRADER, which is the only place the
            # question can be asked without a race: while it runs, does the
            # lock file exist? Moving the grade call back outside the
            # `_acquire`/`_release` pair turns mv1 red with nothing else
            # touched. The neighbour case next door drives a REAL concurrent
            # append through two processes; this one is the deterministic pin
            # under it.
            def _val(obj, key):
                """`obj[key]`, or None when `obj` cannot be asked.

                A CASE THAT RAISES TAKES EVERY CASE AFTER IT OUT OF THE RUN AND
                NAMES NONE, and proving the mv cases red means changing
                what `write_merged` RETURNS - the bare path it used to, or a
                dict missing the key - so an unguarded index is precisely the
                shape that would go down instead of going red."""
                try:
                    return obj[key]
                except Exception:
                    return None

            _lockstate = {"held": None, "saw": None, "unreadable": "unset"}
            _mvdir = os.path.join(mtmp, "onehold")
            os.makedirs(_mvdir)
            _mvfile = os.path.join(_mvdir, "held.jsonl")
            with open(_mvfile, "w", encoding="utf-8") as fh:
                fh.write("first\n")

            def _watching_grade(text, unreadable):
                _lockstate["held"] = os.path.exists(_mvfile + ".lock")
                _lockstate["saw"] = text
                _lockstate["unreadable"] = unreadable
                return []

            _mv = M.write_merged(_mvfile, "second\n", _watching_grade)
            with open(_mvfile, "r", encoding="utf-8") as fh:
                _mvafter = fh.read()
            check("mv1 the grader runs with the lock ALREADY HELD, so no append "
                  "can land between the bytes it graded and the bytes "
                  "`os.replace` overwrites -- which is the whole point of "
                  "holding the lock across both, and the lock file's existence "
                  "is the only evidence of it that cannot itself race: %r"
                  % (_lockstate["held"],),
                  _lockstate["held"] is True)
            check("mv2 ...and it is handed what the file held AT THAT MOMENT, "
                  "read inside the same hold rather than by the caller before "
                  "it: %r" % (_lockstate["saw"],),
                  _lockstate["saw"] == "first\n"
                  and _lockstate["unreadable"] is None)
            check("mv3 ...and with nothing refused the write went through and "
                  "the lock was released, so the next writer is not turned "
                  "away by a lock nobody holds",
                  _val(_mv, "written") is True and _val(_mv, "refusals") == []
                  and _mvafter == "second\n"
                  and not os.path.exists(_mvfile + ".lock"))
            # SECOND DIRECTION, and the mutation this repair could have made
            # instead: a grader whose answer is ignored. A refusal is not an
            # exception - nothing was attempted - so it comes back as data, and
            # the bytes on disk are what says it was honoured.
            _refuse = M.write_merged(_mvfile, "third\n",
                                     lambda text, unreadable: ["no"])
            with open(_mvfile, "r", encoding="utf-8") as fh:
                _mvrefused = fh.read()
            check("mv4 a grader that refuses stops the write and says so as "
                  "DATA rather than by raising - nothing was attempted, so "
                  "there is no failure to report - and the file is byte for "
                  "byte the one it was handed: %r" % (_refuse,),
                  _val(_refuse, "written") is False
                  and _val(_refuse, "refusals") == ["no"]
                  and _mvrefused == "second\n"
                  and not os.path.exists(_mvfile + ".merged"))
            _dry = {"held": None}

            def _dry_grade(text, unreadable):
                _dry["held"] = os.path.exists(_mvfile + ".lock")
                return []

            _mvdry = M.write_merged(_mvfile, "fourth\n", _dry_grade,
                                    dry_run=True)
            with open(_mvfile, "r", encoding="utf-8") as fh:
                _mvstill = fh.read()
            check("mv5 `dry_run` grades under the same hold and writes nothing, "
                  "so a preview is graded against a file nothing was appending "
                  "to either -- the flag that withholds the write must not also "
                  "withhold the question",
                  _dry["held"] is True and _val(_mvdry, "written") is False
                  and _val(_mvdry, "refusals") == []
                  and _mvstill == "second\n")
            # An UNREADABLE target reaches the grader as one, rather than as an
            # empty read that would clear a merge of everything nobody could
            # see. A directory is how "there and unreadable" is spelled
            # portably: `open` raises on it everywhere, while a mode of 000 is
            # no obstacle to root, which is who CI containers usually are.
            _mvdirtarget = os.path.join(_mvdir, "adir.jsonl")
            os.makedirs(_mvdirtarget)
            _seen = {}

            def _dir_grade(text, unreadable):
                _seen["text"], _seen["why"] = text, unreadable
                return ["unreadable"] if unreadable is not None else []

            _mvbad = M.write_merged(_mvdirtarget, "x\n", _dir_grade)
            check("mv6 a target that is THERE and cannot be read reaches the "
                  "grader as unreadable and not as an empty file, so the "
                  "refusal is the grader's to make rather than a reassuring "
                  "blank the guard clears: %r" % (_seen.get("why"),),
                  _seen.get("text") == "" and _seen.get("why")
                  and _val(_mvbad, "written") is False
                  and _val(_mvbad, "refusals") == ["unreadable"]
                  and os.path.isdir(_mvdirtarget))

            # --- mw: a link and its target never share a temporary -----------
            # The lock is taken on the NAME a caller hands in, so a write through
            # a link and one through its target hold two different locks and run
            # at once. Whatever temporary each writes must therefore be its own:
            # a name derived from the destination alone is the one both open.
            #
            # DRIVEN DETERMINISTICALLY: the write through the target is run from
            # inside the link writer's own `os.replace`, i.e. after its
            # temporary is on disk and before it is moved into place - the
            # exact window two unserialised writers overlap in.
            _mwdir = os.path.join(mtmp, "linked")
            os.makedirs(_mwdir)
            _mwtarget = os.path.join(_mwdir, "real.jsonl")
            _mwlink = os.path.join(_mwdir, "alias.jsonl")
            with open(_mwtarget, "w", encoding="utf-8") as fh:
                fh.write("base\n")
            _mwstranger = os.path.realpath(_mwtarget) + ".merged"
            with open(_mwstranger, "w", encoding="utf-8") as fh:
                fh.write("not the merge's\n")
            try:
                os.symlink(_mwtarget, _mwlink)
                _mwlinked = None
            except (OSError, NotImplementedError, AttributeError) as exc:
                _mwlinked = "%s: %s" % (type(exc).__name__, exc)
            if _mwlinked is not None:
                _harness.skip(check, "mw1", "os.symlink is refused here (%s)"
                              % (_mwlinked,), True)
            else:
                _mwreal_replace = os.replace
                _mwseen = {"temps": [], "inner": None, "between": None}

                def _mw_replace(src, dst):
                    _mwseen["temps"].append(os.path.basename(src))
                    if _mwseen["inner"] is None:
                        _mwseen["inner"] = _harness.attempt(
                            M.write_merged, _mwtarget, "base\ntarget-row\n")
                        with open(_mwtarget, "r", encoding="utf-8") as tfh:
                            _mwseen["between"] = tfh.read()
                    return _mwreal_replace(src, dst)

                os.replace = _mw_replace
                try:
                    _mwouter = _harness.attempt(M.write_merged, _mwlink,
                                                "base\ntarget-row\nlink-row\n")
                finally:
                    os.replace = _mwreal_replace
                with open(_mwtarget, "r", encoding="utf-8") as fh:
                    _mwfinal = fh.read()
                # Guarded: a temporary named after the destination alone is
                # moved away by the write that shares it, and an unguarded read
                # here would take every later case out of the run.
                _mwstranger_text = None
                if os.path.isfile(_mwstranger):
                    with open(_mwstranger, "r", encoding="utf-8") as fh:
                        _mwstranger_text = fh.read()
                _mwtemps = _mwseen["temps"]
                check("mw1 a write_merged through a link and one through its "
                      "target, overlapping, never share a temporary: each "
                      "moved a file of its own into place, and a file already "
                      "at the destination's name plus `.merged` is not one "
                      "either of them touched: %r" % (_mwtemps,),
                      len(_mwtemps) == 2 and len(set(_mwtemps)) == 2
                      and _mwstranger_text == "not the merge's\n")
                check("mw2 ...and the journal holds both writes: the inner one "
                      "landed whole while the outer one was in flight, and the "
                      "outer one then landed whole over it rather than raising "
                      "on a temporary the inner one had already moved away: "
                      "outer %r inner %r between %r final %r"
                      % (_mwouter, _mwseen["inner"], _mwseen["between"],
                         _mwfinal),
                      _mwouter[0] is True and _val(_mwouter[1], "written") is True
                      and _mwseen["inner"] is not None
                      and _mwseen["inner"][0] is True
                      and _val(_mwseen["inner"][1], "written") is True
                      and _mwseen["between"] == "base\ntarget-row\n"
                      and _mwfinal == "base\ntarget-row\nlink-row\n"
                      and os.path.islink(_mwlink))
                check("mw3 ...and neither leaves a temporary behind in the "
                      "trail's directory, where it would sit in `git status`: "
                      "%r" % (sorted(os.listdir(_mwdir)),),
                      sorted(n for n in os.listdir(_mwdir)
                             if not n.endswith(".lock"))
                      == sorted(["alias.jsonl", "real.jsonl",
                                 os.path.basename(_mwstranger)]))

            # --- av: what the git anchor asks now ----------------------------
            _committed = M.merge_text(ours[:3])
            _appended = M.merge_text(ours)
            _av1 = M.anchor_verdict(_committed, _appended)
            check("av1 an APPEND leaves every committed row where it was, so "
                  "the verdict holds and says how many rows arrived alongside",
                  _av1["held"] and _av1["extra"] == 1
                  and _av1["committedRows"] == 3, repr(_av1))
            _edited = [dict(r) for r in ours]
            _edited[0] = dict(_edited[0])
            _edited[0]["summary"] = "nothing happened"
            _rechained, _ = M._rechain(_edited, name)
            _av2 = M.anchor_verdict(_committed, M.merge_text(_rechained))
            check("av2 a committed row whose CONTENT was edited fails the "
                  "verdict and is named by row and action, even though the "
                  "whole file was re-chained and every hash is correct - which "
                  "is the forgery the byte prefix caught and this must keep "
                  "catching",
                  not _av2["held"] and _av2["row"] == 1
                  and _av2["action"] == "manifest.edit", repr(_av2))
            _av3 = M.anchor_verdict(_committed, M.merge_text(ours[:2]))
            check("av3 a committed row REMOVED fails the verdict too - the "
                  "cheapest forgery that leaves the remaining chain intact",
                  not _av3["held"] and _av3["row"] == 3, repr(_av3))
            # HEAD is OURS' WHOLE FILE here, which is what a branch commits, and
            # the reason this is the case the byte prefix could not survive:
            # `ours-2` keeps its content and gets a new `prev`, so the committed
            # bytes stop being a prefix of a resolution that dropped nothing.
            _committed4 = M.merge_text(ours)
            _merged4 = M.merge_text(res["rows"])
            _av4 = M.anchor_verdict(_committed4, _merged4)
            check("av4 THE CASE THE OLD PROXY COULD NOT SURVIVE: after a merge "
                  "the other side's row sits BETWEEN two committed ones, so "
                  "HEAD's bytes are no longer a prefix (%r) - and every "
                  "committed row is still present, in order, with its content "
                  "unchanged, which is the property that replaced it"
                  % (_merged4.startswith(_committed4),),
                  _av4["held"] and _av4["divergesAt"] == 4
                  and _av4["committedRows"] == 4
                  and not _merged4.startswith(_committed4), repr(_av4))
            _av5 = M.anchor_verdict(_committed,
                                    M.merge_text([ours[1], ours[0], ours[2]]))
            check("av5 committed rows REORDERED fail the verdict - the property "
                  "is presence AND order, and a check that only asked whether "
                  "each row was somewhere in the file would pass this",
                  not _av5["held"], repr(_av5))
            _av6 = M.anchor_verdict("", _appended)
            check("av6 nothing committed yet holds trivially and says so with a "
                  "zero rather than an empty-set silence",
                  _av6["held"] and _av6["committedRows"] == 0, repr(_av6))
            # THE CASE THE DOCSTRING ANTICIPATES AND NOTHING PINNED: a committed
            # copy re-spelled by something that does not write canonical JSON.
            # The bytes differ, so the fast prefix path in `_git_anchor_finding`
            # fails and this runs - and then nothing diverged at all, which is
            # the ONE way `divergesAt` comes back None while `held` is true. The
            # key is asserted absent rather than defaulted, because the reader
            # of that key is prose that says which row the two copies part at,
            # and there is no such row here. `_git_anchor_finding` currently
            # substitutes the first row for the missing one and tells the reader
            # the file parted from its committed copy at the beginning; that is
            # a defect in the WARNING, not in this verdict, and it is reachable
            # only from a real repository, which `check-git-pipeline.py` owns.
            _respelt = "".join(
                json.dumps(r, sort_keys=False, indent=None,
                           separators=(", ", ": ")) + "\n" for r in ours[:3])
            _av7 = M.anchor_verdict(_respelt, _committed)
            check("av7 a committed copy re-spelled non-canonically holds: every "
                  "row's content is the same content, so nothing diverged and "
                  "`divergesAt` is ABSENT rather than a row number no reader "
                  "could act on - and nothing arrived alongside",
                  _av7["held"] and _av7["divergesAt"] is None
                  and _av7["extra"] == 0
                  and _av7["committedRows"] == _av7["workingRows"]
                  and _respelt != _committed, repr(_av7))

            # --- ru: presence WITHOUT order, for the conflicted-file path -----
            # `rows_unaccounted` is the from_index half of the same repair that
            # added `anchor_verdict`. Its whole reason to exist apart from
            # `anchor_verdict` is that it must NOT
            # ask about order: the text it grades is a conflicted working copy,
            # two index stages with markers between them, an order no chain
            # ever had. So the pair below is the specification - reordering is
            # fine, absence is not - and ru3 is the one that separates this
            # from the rule one function up.
            _ru_rows = M.rows_from_text(_committed)[0]
            _ru_shuffled = M.merge_text(list(reversed(_ru_rows)))
            _ru1 = M.rows_unaccounted(_committed, _ru_shuffled)
            check("ru1 every row present but REORDERED is accounted for - the "
                  "property `anchor_verdict` deliberately refuses and this one "
                  "must allow, or a genuine conflict resolution is refused for "
                  "the order git left in the file",
                  _ru1["missing"] == 0 and _ru1["row"] is None
                  and _ru1["haveRows"] == len(_ru_rows), repr(_ru1))
            _ru2 = M.rows_unaccounted(_committed,
                                      M.merge_text(_ru_rows[:1]))
            check("ru2 ...and a row the result does not carry AT ALL is the "
                  "finding, named by position and action so the sentence reads "
                  "like the other refusal's",
                  _ru2["missing"] == len(_ru_rows) - 1 and _ru2["row"] == 2
                  and _ru2["action"], repr(_ru2))
            # A conflicted file legitimately holds the same row TWICE - both
            # sides appended identical content to their own tails - while the
            # union holds it once. A COUNTING test calls that a loss.
            _ru_dup = _committed + M.merge_text(_ru_rows[-1:])
            _ru3 = M.rows_unaccounted(_ru_dup, _committed)
            check("ru3 a row the file carries TWICE and the result once is NOT "
                  "a loss - this is a set question, and the opposite of the "
                  "count-do-not-find rule that applies to `mu3`, because here "
                  "the duplication is what resolving a conflict produces",
                  _ru3["missing"] == 0, repr(_ru3))
            # ALL OF THEM, NOT THE FIRST OF THEM. `row`/`action` name
            # whichever unaccounted row sits earliest in the file, and the
            # caller has to tell a row somebody TYPED while resolving from a
            # `journal.merge` row a previous run of the verb left - two
            # findings with two repairs. Which one `row` happened to name
            # depended on the wall-clock second the two runs landed in, because
            # the marker's timestamp moves; the whole list is what lets the
            # caller sort them by what they ARE.
            _ru4 = M.rows_unaccounted(_committed, M.merge_text(_ru_rows[1:2]))
            # `.get` with a list default, for the same reason every read in the
            # mu group is guarded: proving this red means DELETING the key, and
            # an unguarded index would take every case after it down while
            # naming none of them.
            _ru4gone = _ru4.get("unaccounted")
            _ru4gone = _ru4gone if isinstance(_ru4gone, list) else []
            check("ru4 every unaccounted row comes back, in file order, with "
                  "the position and the action of each - and `missing` is the "
                  "length of that list rather than a second opinion about it: "
                  "%r" % (_ru4.get("unaccounted"),),
                  [pair[0] for pair in _ru4gone] == [1, 3]
                  and _ru4["missing"] == len(_ru4gone)
                  and _ru4["row"] == _ru4gone[0][0]
                  and _ru4["action"] == _ru4gone[0][1]
                  and all(isinstance(pair[1], str) for pair in _ru4gone),
                  repr(_ru4))
            # SECOND DIRECTION, and the one that reads as vacuous and is not:
            # an empty list is what a caller partitions to nothing, and a key
            # that came back None or absent instead would make every caller's
            # filter raise or silently skip. ru1 already asserts `missing` is
            # zero here; this asserts the SHAPE the callers iterate.
            check("ru5 ...and a result that accounts for everything hands back "
                  "an empty list rather than None, so a caller that partitions "
                  "it finds nothing instead of failing to look",
                  _ru1.get("unaccounted", "absent") == []
                  and _ru3.get("unaccounted", "absent") == [])

            # --- aw: the prose the anchor's WARNING actually says -------------
            # THE HIGHEST-STAKES TEXT IN THE MODULE AND NOTHING COULD REACH IT.
            # It was built at `_git_anchor_finding`'s return, which needs a real
            # repository, and the one gate that has one asserts the FINDING's
            # words. Both defects below sat in it green: a pointer at a merge
            # commit that exists under only one of the two readings this check
            # cannot distinguish, and a substituted row number for the reading
            # where no row diverged at all (av7's input).
            with open(M.__file__, "r", encoding="utf-8") as fh:
                _jio_tree = ast.parse(fh.read(), filename=M.__file__)
            _, _jio_funcs = _module_consts_and_funcs(_jio_tree)
            _anchor_reads = set(
                n.id for n in ast.walk(_jio_funcs["_git_anchor_finding"])
                if isinstance(n, ast.Name))
            check("aw0 the text the cases below judge is the text the ANCHOR "
                  "emits: `_git_anchor_finding` names `_anchor_warning` rather "
                  "than formatting its own, so re-inlining the string would "
                  "fail here instead of leaving these cases grading a helper "
                  "nothing calls: %r"
                  % (sorted(n for n in _anchor_reads
                            if n.startswith("_anchor")),),
                  "_anchor_warning" in _anchor_reads)
            # `.find` and never `.index` for the ORDER conjunct below: a missing
            # substring has to be this case going red, not a ValueError taking
            # every case after it down with it and naming none of them.
            #
            # AND THE VERDICTS ARE THE REAL ONES, not two dicts written here to
            # the shape this text expects: `_av4` is the post-merge file av4
            # already graded and `_av7` the re-spelling, so the row numbers in
            # the sentence below are numbers a real divergence produced.
            _indistinct = "NOTHING IN THIS CHECK CAN TELL THOSE APART"
            _aw_div = M._anchor_warning(name, _av4, name)
            check("aw1 the divergent reading names the row the copies part at "
                  "and the rows that arrived, and says outright that NOTHING "
                  "HERE separates a resolution from a row spliced between "
                  "committed ones - the evidence that would is named instead "
                  "of assumed: %r" % (_aw_div,),
                  "from row 4 on" in _aw_div and _indistinct in _aw_div
                  and M.MERGE_ACTION in _aw_div and name in _aw_div)
            # The sentence used to end "the merge commit is where you check
            # which side the extra rows came from", which is a place that exists
            # under the merge reading and under no other. A merge commit may
            # still be NAMED - it is where the answer is when there was one -
            # but never as the place to look without the disclaimer beside it,
            # which is what this counts rather than merely finds.
            check("aw2 ...and it does not send the reader to a merge commit as "
                  "if one must exist: the words are there only in the sentence "
                  "that also says the two readings are indistinguishable, and "
                  "the old unconditional pointer is gone",
                  "where you check which side" not in _aw_div
                  and _aw_div.count("merge commit") == 1
                  and _aw_div.find("merge commit")
                  > _aw_div.find(_indistinct) > -1)
            _aw_same = M._anchor_warning(name, _av7, name)
            # Every number is stripped by removing the FILE NAME, which is the
            # only thing in this sentence entitled to carry digits: what the old
            # text put here was a row number, and asserting the absence of one
            # literal spelling of it would pass the next substitution just as
            # quietly.
            _aw_same_nums = [c for c in _aw_same.replace(name, "")
                             if c.isdigit()]
            check("aw3 SECOND DIRECTION, on av7's input: where NO row diverged "
                  "the reading gets its own sentence, and it carries NO NUMBER "
                  "AT ALL beyond the file's own name and no pointer at a merge "
                  "- there was no merge and no row to name. This said `from row "
                  "1 on` about a divergence that did not happen: %r"
                  % (_aw_same,),
                  "no row diverged" in _aw_same
                  and "from row" not in _aw_same
                  and "merge commit" not in _aw_same
                  and _aw_same_nums == [] and name in _aw_same)

            # --- an: the answer for a question that could not be put ---------
            # THE ANCHOR USED TO ANSWER `None` TWICE OVER: once for a file whose
            # committed past it had read and found intact, and once for every
            # inability to read one at all - no git, an untracked file, itself
            # raising. So the state this check exists for was reported with the
            # same byte as the state where it never looked, and a reader could
            # not tell a clean tree from a broken anchor. These grade the third
            # answer: `status` says whether the question was PUT, `why` says
            # which inability stopped it, and neither is ever a finding.
            _an_reads = set(
                n.id for n in ast.walk(_jio_funcs["_git_anchor_finding"])
                if isinstance(n, ast.Name))
            check("an0 the third answer and the pointer are both BUILT rather "
                  "than spelled at each return: `_git_anchor_finding` names "
                  "`_anchor_unasked` and `_anchor_pointer`, so a return that "
                  "went back to a bare None - or an invocation re-inlined at "
                  "one branch and not the other - fails here rather than "
                  "leaving the cases below grading helpers nothing calls: %r"
                  % (sorted(n for n in _an_reads if n.startswith("_anchor")),),
                  "_anchor_unasked" in _an_reads
                  and "_anchor_pointer" in _an_reads
                  and "_anchor_asked" in _an_reads)
            check("an1 the pointer names the OBJECT the anchor landed on, "
                  "directory and all: git resolves a bare `HEAD:<name>` from "
                  "the repository ROOT while the anchor reads it beside the "
                  "file, and under the archive seam the committed copy is one "
                  "level up - so a reader handed the bare name chases a path "
                  "git holds nothing at: %r"
                  % ((M._anchor_pointer("/j", "m.jsonl"),
                      M._anchor_pointer("/j/archive", "m.jsonl", up=True)),),
                  M._anchor_pointer("/j", "m.jsonl")
                  == "git -C /j show HEAD:./m.jsonl"
                  and M._anchor_pointer("/j/archive", "m.jsonl", up=True)
                  == "git -C /j/archive show HEAD:../m.jsonl")
            check("an2 ...and both messages carry that invocation verbatim, "
                  "which is the half a reader acts on - the warning for a file "
                  "whose links moved and the one for a file whose bytes were "
                  "rewritten with no row diverging",
                  M._anchor_pointer("/j", name)
                  in M._anchor_warning(name, _av4, M._anchor_pointer("/j", name))
                  and M._anchor_pointer("/j", name)
                  in M._anchor_warning(name, _av7,
                                       M._anchor_pointer("/j", name)))
            _an_dir = tempfile.mkdtemp(prefix="journal-anchor-")
            try:
                _an_file = os.path.join(_an_dir, "m.jsonl")
                with open(_an_file, "w", encoding="utf-8") as _fh:
                    _fh.write("{}\n")
                _an_none = M._git_anchor_finding(_an_file)
                check("an3 a file no committed copy can be read for answers "
                      "`could-not-ask` WITH THE REASON, and carries neither a "
                      "finding nor a warning - the answer a clean file used to "
                      "be indistinguishable from: %r" % (_an_none,),
                      _an_none["status"] == M.ANCHOR_CANNOT
                      and isinstance(_an_none["why"], str)
                      and _an_none["why"] != ""
                      and _an_none["finding"] is None
                      and _an_none["warning"] is None)
            finally:
                _harness.remove_tree(_an_dir)

            # --- sa: the session a writer id cannot name ---------------------
            _sa_actor = {"sessionId": "payload-id-aaaa", "via": "hook"}
            _sa1 = with_env("env-id-bbbb", lambda: M._normalise(
                {"action": "manifest.edit", "target": "",
                 "actor": dict(_sa_actor)}))
            check("sa1 a row records the OTHER id its session answers to, which "
                  "is what makes a file named for the payload id resolvable: "
                  "%r" % (sorted(_sa1["actor"]),),
                  _sa1["actor"].get("envSessionId") == "env-id-bbbb"
                  and _sa1["actor"].get("sessionId") == "payload-id-aaaa")
            check("sa2 SECOND DIRECTION for r10: with the environment naming a "
                  "session the actor gains `role` and `envSessionId` beside the "
                  "keys every row carries, and no other, so a field that started "
                  "carrying anything else fails here rather than being noticed "
                  "by a reader",
                  set(_sa1["actor"]) == set(["author", "sessionId", "via",
                                             "kind", "role", "envSessionId"]),
                  repr(sorted(_sa1["actor"])))
            _sa3 = with_env("payload-id-aaaa", lambda: M._normalise(
                {"action": "manifest.edit", "target": "",
                 "actor": dict(_sa_actor)}))
            check("sa3 ...and it is recorded ONLY when it differs: an "
                  "environment naming the same session adds nothing, because a "
                  "field repeating the one beside it is noise rather than a "
                  "mapping",
                  "envSessionId" not in _sa3["actor"],
                  repr(sorted(_sa3["actor"])))
            check("sa4 junk in the environment is sanitised and bounded rather "
                  "than written into a committed row as it arrived - no path "
                  "separator and no traversal survives - and an empty one is "
                  "None rather than an empty string: %r"
                  % (with_env("../../etc/passwd", M.env_session_id),),
                  with_env("../../etc/passwd", M.env_session_id)
                  == "etc-passwd"
                  and with_env("x" * 200, lambda: len(M.env_session_id()))
                  == M.MAX_SESSION_ID_CHARS
                  and with_env("   ", M.env_session_id) is None
                  and with_env(None, M.env_session_id) is None)
            _sa_root = os.path.join(mtmp, "mapped")
            os.makedirs(_sa_root)
            with_env("env-id-bbbb", lambda: M.append(
                _sa_root, {"action": "manifest.edit", "target": "",
                           "summary": "mapped", "ts": "2026-05-07T00:00:00Z",
                           "actor": dict(_sa_actor)}, config=mcfg))
            _idx = with_env("env-id-bbbb",
                            lambda: M.session_index(_sa_root, mcfg))
            _ent = (_idx["files"] or [{}])[0]
            check("sa5 `session_index` reads the file's opaque name back to "
                  "both ids and marks it as this session's - which no reader "
                  "could do from the name alone: %r" % (_ent.get("file"),),
                  _ent.get("writer") == "payload-id-aaaa"
                  and _ent.get("sessionIds") == [("payload-id-aaaa", 1)]
                  and _ent.get("envSessionIds") == [("env-id-bbbb", 1)]
                  and _ent.get("mine") and _idx["mine"] == [_ent.get("file")]
                  and not _idx["unmapped"], repr(_ent))
            _idx2 = with_env("someone-else-entirely",
                             lambda: M.session_index(_sa_root, mcfg))
            check("sa6 SECOND DIRECTION: an environment naming a session that "
                  "wrote nothing here matches NO file, and the empty match is "
                  "reported as empty rather than as agreement",
                  not _idx2["mine"] and _idx2["env"] == "someone-else-entirely"
                  and (_idx2["files"] or [{}])[0].get("mine") is False,
                  repr(_idx2["mine"]))
            _idx3 = with_env(None, lambda: M.session_index(base, mcfg))
            check("sa7 a file whose rows carry no alias is listed under "
                  "`unmapped`, because absence means EITHER the ids agreed OR "
                  "the rows predate the field and nothing here can tell those "
                  "apart",
                  _idx3["unmapped"] == [os.path.basename(only(base))]
                  and _idx3["env"] is None, repr(_idx3["unmapped"]))
            check("sa8 the writer id comes off the NAME by partitioning once "
                  "from the left, so a session id carrying dots is not cut at "
                  "the first of them",
                  M.writer_of("2026-05.a.b.c.jsonl") == "a.b.c"
                  and M.writer_of("nonsense") == "",
                  repr(M.writer_of("2026-05.a.b.c.jsonl")))
        finally:
            _harness.remove_tree(mtmp)

    with_env(None, lambda: _merge_cases(check))
    _gone_cases(check)
    _tie_order_cases(check)
    _anchor_tie_cases(check)


# --- at: which anchor row a same-second tie leaves, in any read order ------------
def _anchor_project(tmp, name):
    root = os.path.join(tmp, name)
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({}, fh)
    return root


def _anchor(root, target, action, session, stamp):
    """A row naming `target`, its `stateHash` the file's bytes now, filed in
    the journal file named for `session` - which is how a case picks the
    order two files are read in."""
    return M.append(root, {"action": action, "target": target, "ts": stamp,
                           "summary": "%s by %s" % (action, session),
                           "actor": {"sessionId": session, "via": "fixture"}})


def _put(root, target, text):
    path = os.path.join(root, *target.split("/"))
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _drift(root, target):
    return [w for w in M.verify(root)["warnings"]
            if target in w and "changed since" in w]


def _both_orders(root, target):
    """`_drift` with the journal directory listed in its own order and then
    REVERSED - the two read orders two machines can list one directory in."""
    held = M.journal_files
    try:
        forward = _drift(root, target)
        M.journal_files = lambda directory: list(reversed(held(directory)))
        backward = _drift(root, target)
    finally:
        M.journal_files = held
    return forward, backward


# The action's spelling, read off the module when it has one: a build that
# predates it still runs every case below to its assertion instead of raising.
_MERGED = getattr(M, "EVIDENCE_MERGE_ACTION", "evidence.merge")


def _anchor_tie_cases(check):
    tmp = _harness.fixture_root("journal-anchor-tie-")
    target = "docs/audit/evidence/2026-06.s.jsonl"
    stamp = "2026-06-02T10:00:00Z"
    record = "test.evidence.recorded"
    try:
        # A RECORD, THEN THE MERGE THAT RE-CHAINED THE FILE, in one second and
        # in two journal files.
        root = _anchor_project(tmp, "merge-and-record")
        _put(root, target, "one side's bytes\n")
        _anchor(root, target, record, "s-record", stamp)
        _put(root, target, "the merged bytes\n")
        _anchor(root, target, _MERGED, "s-merge", stamp)
        seen = _both_orders(root, target)
        check("at1 a merge row and a record row for one file in ONE second give "
              "no drift in EITHER read order - the merge's `stateHash` covers "
              "bytes that already include that run, so it is the anchor, "
              "whichever journal file is read last: %r" % (seen,),
              seen == ([], []))

        # TWO UNRELATED ANCHORS in one second, one matching the file, one not.
        root = _anchor_project(tmp, "two-records")
        _put(root, target, "older bytes\n")
        _anchor(root, target, record, "s-one", stamp)
        _put(root, target, "newer bytes\n")
        _anchor(root, target, record, "s-two", stamp)
        forward, backward = _both_orders(root, target)
        check("at2 two unrelated same-second anchors give ONE verdict in both "
              "read orders - the tie is settled by what the rows say, never by "
              "which file was listed last: %r" % ((forward, backward),),
              forward == backward)

        # THE OVER-FIRE DIRECTION: a merge row wins the tie, and is still graded.
        root = _anchor_project(tmp, "stale-merge")
        _put(root, target, "one side's bytes\n")
        _anchor(root, target, record, "s-record", stamp)
        _put(root, target, "the merged bytes\n")
        _anchor(root, target, _MERGED, "s-merge", stamp)
        _put(root, target, "edited after the merge\n")
        forward, backward = _both_orders(root, target)
        check("at3 ...and a merge row whose `stateHash` does NOT match the file "
              "is drift in both read orders - winning the tie makes it the "
              "anchor, not an exemption: %r" % ((forward, backward),),
              len(forward) == 1 and len(backward) == 1
              and _MERGED == M.EVIDENCE_MERGE_ACTION)

        # TWO ROWS FOR ONE FILE IN ONE JOURNAL FILE, one second: the chain
        # records which came later. A row in another journal file, naming
        # something else, is what makes the two read orders differ.
        root = _anchor_project(tmp, "one-file-twice")
        _put(root, target, "older bytes\n")
        _anchor(root, target, record, "s-same", stamp)
        _put(root, target, "newer bytes\n")
        _anchor(root, target, record, "s-same", stamp)
        _anchor(root, "docs/audit/other.json", record, "s-other", stamp)
        rows = [r for r in M.read_all(root) if r.get("target") == target]
        forward, backward = _both_orders(root, target)
        check("at4 two rows for one file in ONE journal file at one second: the "
              "LATER row wins in both read orders, so a file matching the later "
              "row reports no drift - chain order is a recorded order: %r / %r"
              % ((forward, backward), [r.get("_file") for r in rows]),
              len(rows) == 2 and rows[0].get("_file") == rows[1].get("_file")
              and rows[0].get("stateHash") != rows[1].get("stateHash")
              and forward == [] and backward == [])
        _put(root, target, "older bytes\n")
        forward, backward = _both_orders(root, target)
        check("at5 ...and the reverse: with the file back at the EARLIER row's "
              "bytes it is drift in both read orders - the earlier row of the "
              "tie is not the anchor: %r" % ((forward, backward),),
              len(forward) == 1 and len(backward) == 1)
    finally:
        _harness.remove_tree(tmp)


# --- mt: a same-second tie over disjoint targets is ordered, not refused ---------
def _chained(name, rows):
    """`rows` as one chained file named `name` - both sides of a divergence are
    whole files, so each is chained from the genesis on its own."""
    return M._rechain([dict(r) for r in rows], name)[0]


def _row(ts, action, target, summary):
    return {"v": 1, "ts": ts, "action": action, "target": target,
            "summary": summary, "actor": {"via": "hook"}, "stateHash": None}


def _tie_order_cases(check):
    name = "2026-05.s-tie.jsonl"
    base = [_row("2026-05-01T00:00:00Z", "manifest.edit", "docs/a.json", "b1")]
    stamp = "2026-05-02T00:00:00Z"
    ours = _chained(name, base + [_row(stamp, "manifest.edit", "docs/a.json",
                                       "ours at the second")])
    theirs = _chained(name, base + [_row(stamp, "config.edit", "docs/c.json",
                                         "theirs at the second")])
    res = M.merge_rows(ours, theirs, name)
    swapped = M.merge_rows(theirs, ours, name)
    order = [r.get("summary") for r in res["rows"][:-1]]
    check("mt1 a same-second tie whose rows touch DISJOINT targets is ordered "
          "rather than refused, and every row EXCEPT THE MARKER comes out in the "
          "same order whichever side is called ours - the marker itself differs "
          "between the two resolutions (its time, its actor, which input it "
          "calls which), so the claim is the order of rows and not the bytes: "
          "%r / %r" % (order, res["refusals"]),
          res["ok"] and swapped["ok"] and len(order) == 3
          and order == [r.get("summary") for r in swapped["rows"][:-1]])
    marker = (res["rows"] or [{}])[-1]
    check("mt2 ...and the order it chose is WRITTEN in the marker row, naming "
          "the timestamp and which rows went first: %r"
          % (marker.get("summary"),),
          marker.get("action") == M.MERGE_ACTION
          and stamp in (marker.get("summary") or "")
          and "1 same-second tie(s)" in (marker.get("summary") or "")
          and res["ordered"] and res["ordered"][0]["ts"] == stamp)

    same = _chained(name, base + [_row(stamp, "task.cancel", "docs/a.json",
                                       "theirs on the same target")])
    refused = M.merge_rows(ours, same, name)
    check("mt3 the ALLOW direction is narrow: a tie on ONE target is still "
          "refused, because there the order is what the file says happened: "
          "%r" % (refused["refusals"],),
          not refused["ok"] and not refused["rows"]
          and len(refused["refusals"]) == 1
          and stamp in refused["refusals"][0])

    x = _row(stamp, "task.note", "docs/x.json", "x")
    y = _row(stamp, "task.note", "docs/y.json", "y")
    one = _chained(name, base + [x, y])
    two = _chained(name, base + [y, x])
    both = M.merge_rows(one, two, name)
    back = M.merge_rows(two, one, name)
    check("mt5 an IDENTICAL tie whose rows each side holds in a different chain "
          "order is ordered by content too, so every row but the marker lands "
          "in one order whichever side is ours: %r"
          % ([r.get("summary") for r in both["rows"][:-1]],),
          both["ok"] and back["ok"]
          and [M.row_content(r) for r in both["rows"][:-1]]
          == [M.row_content(r) for r in back["rows"][:-1]])

    blank = _chained(name, base + [_row(stamp, "config.edit", "",
                                        "theirs names no target")])
    unknown = M.merge_rows(ours, blank, name)
    check("mt4 ...and so is a tie where either row names NO target: an "
          "unknown target is never proven disjoint: %r" % (unknown["refusals"],),
          not unknown["ok"] and len(unknown["refusals"]) == 1)


def _gone_cases(check):
    """A file git TRACKS that the working tree does not have.

    THE CLASSIFICATION IS GRADED HERE AND THE REPOSITORY IS DRIVEN NEXT DOOR.
    `deleted_from_worktree` takes the NUL-split porcelain listing and a predicate
    saying what is on disk, so every status shape below - including the two that
    need a `git rm --cached` and a staged `git mv` to produce - is a fixture here
    rather than a repository nobody builds. `tools/check-git-pipeline.py` owns the
    end-to-end drive (g22), where a real commit is really deleted; what these
    cases hold is the grading it would take a dozen fixtures to reach, and the
    fail-open direction, which is the one that decides whether a machine with no
    git accuses its owner.

    Every listing is spelled the way `status --porcelain -z` hands one over: the
    entries are NUL-TERMINATED, not NUL-separated, so a real split leaves a
    trailing empty string. Building them any other way would test a parser the
    module never runs."""
    JD = "docs/audit/journal/"

    def listing(*entries):
        return list(entries) + [""]

    def disk(*present):
        held = set(present)
        return lambda p: p in held

    _gw1 = M.deleted_from_worktree(listing(" D " + JD + "2026-01.a.jsonl"),
                                   disk())
    check("gw1 a tracked file deleted from the working tree is named - the "
          "whole finding, and the thing the chain could not see because every "
          "pass walks the files that ARE on disk: %r" % (_gw1,),
          _gw1 == [JD + "2026-01.a.jsonl"])

    # MEASURED, NOT ASSUMED: `git rm --cached <f>` prints BOTH of these lines for
    # one file that is sitting right there. A check reading the `D` alone reports
    # a file its reader can open as gone, which is the accusation that gets a
    # guard switched off - so this is the allow case the deny side must not eat.
    _gw2 = M.deleted_from_worktree(
        listing("D  " + JD + "b.jsonl", "?? " + JD + "b.jsonl"),
        disk(JD + "b.jsonl"))
    check("gw2 ALLOW: a staged deletion of a file that is STILL ON DISK "
          "(`git rm --cached`, which porcelain prints as `D ` and `??` "
          "together) is not named - git tracking it and the worktree lacking it "
          "are two conditions and only the pair is the question: %r" % (_gw2,),
          _gw2 == [])

    _gw3 = M.deleted_from_worktree(
        listing("R  " + JD + "archive/c.jsonl", JD + "c.jsonl",
                " D " + JD + "d.jsonl"),
        disk(JD + "archive/c.jsonl"))
    check("gw3 ALLOW: a staged `git mv` into archive/ - what the `archive` "
          "subcommand does - leaves its ORIGIN absent from disk for a reason "
          "git itself supplies, so the origin is not named while a real "
          "deletion beside it still is: %r" % (_gw3,),
          _gw3 == [JD + "d.jsonl"])

    # What CONSUMING the origin token buys, made observable: a tracked path may
    # itself look like a status line, and a parser that read the origin as an
    # entry would grade it as one. The name is legal in a journal directory.
    _gw4 = M.deleted_from_worktree(
        listing("R  " + JD + "archive/e.jsonl", "xD gone.jsonl"),
        disk(JD + "archive/e.jsonl"))
    check("gw4 ...and the origin token is CONSUMED rather than skipped by luck: "
          "an origin path that would itself parse as a status line is not read "
          "as one: %r" % (_gw4,), _gw4 == [])

    _gw5 = M.deleted_from_worktree(
        listing("RD " + JD + "archive/f.jsonl", JD + "f.jsonl"), disk())
    check("gw5 ...while a rename whose DESTINATION was then deleted is named at "
          "its destination - the origin is still git's business and the file is "
          "still gone: %r" % (_gw5,), _gw5 == [JD + "archive/f.jsonl"])

    _gw6a = M.deleted_from_worktree(
        listing(" M " + JD + "g.jsonl", "?? " + JD + "h.jsonl",
                "UU " + JD + "i.jsonl"),
        disk(JD + "g.jsonl", JD + "h.jsonl", JD + "i.jsonl"))
    check("gw6 ALLOW: modified, untracked and conflicted files that are all on "
          "disk name nothing - only a status carrying a `D` is git saying the "
          "worktree lost the file: %r" % (_gw6a,), _gw6a == [])

    # THE SAME THREE, ABSENT, and this is the case that makes the status test
    # load-bearing rather than decoration. It is a RACE and not a hypothesis:
    # git scanned the directory, this stats it a moment later, and anything can
    # have happened in between - so an UNTRACKED file that vanished in that
    # window would be reported as a deleted trail by a rule that read the disk
    # alone, which is precisely the never-tracked-and-absent case that must stay
    # silent. The verdict is git's, taken at the moment git took it; a later stat
    # is not evidence to overrule it with, and the next `verify` sees the real
    # ` D` if there is one.
    _gw6b = M.deleted_from_worktree(
        listing(" M " + JD + "g.jsonl", "?? " + JD + "h.jsonl",
                "UU " + JD + "i.jsonl"), disk())
    check("gw6b ALLOW, AND THE HALF THE DISK CHECK CANNOT DO: the same three "
          "statuses with none of the files on disk STILL name nothing - a "
          "modified, untracked or conflicted path that disappeared between "
          "git's scan and this stat is not git saying it was deleted, and an "
          "untracked file is not tracked however absent it is: %r" % (_gw6b,),
          _gw6b == [])

    check("gw7 ALLOW: a directory with nothing to report is the empty list, "
          "which is what a fresh project and a fully committed one both look "
          "like",
          M.deleted_from_worktree(listing(), disk()) == []
          and M.deleted_from_worktree([""], disk()) == [])

    _gw8 = M.deleted_from_worktree(
        listing(" D " + JD + "archive/2025-12.a.jsonl",
                " D " + JD + "2026-01.a.jsonl"), disk())
    check("gw8 a journal directory removed WHOLE is the same deletion with more "
          "files in it, and every one is named, sorted so two runs report the "
          "same order: %r" % (_gw8,),
          _gw8 == [JD + "2026-01.a.jsonl", JD + "archive/2025-12.a.jsonl"])

    # `git -C <a path that is not there>` cannot be asked WHEREVER this suite
    # runs, which is what makes the sentinel deterministic - a directory that
    # merely has no `.git` of its own may still sit inside somebody's checkout.
    _tmp = tempfile.mkdtemp(prefix="journal-gone-")
    try:
        _nowhere = os.path.join(_tmp, "not-a-repository-at-all")
        _gw9 = M.tracked_but_gone(_nowhere, os.path.join(_nowhere, "journal"))
        check("gw9 ALLOW: git that cannot be asked answers None, the word this "
              "module already uses for an unasked question - NOT the empty list, "
              "because 'no git here' and 'nothing is missing' are two states and "
              "only one of them is reassuring: %r" % (_gw9,), _gw9 is None)
        check("gw10 ...and the finding builder turns that into no findings at "
              "all rather than raising or inventing one, which is what a "
              "project that has never been a git repository must see",
              M.gone_findings(_nowhere, os.path.join(_nowhere, "journal")) == [])
        _fresh = os.path.join(_tmp, "fresh-project")
        os.makedirs(os.path.join(_fresh, "docs", "audit", "journal"))
        _gw11 = M.verify(_fresh)
        check("gw11 ALLOW, AND THE ONE EVERY SURFACE PAYS: a project whose "
              "journal directory holds nothing git ever tracked verifies clean "
              "and silent - a never-tracked file that is absent is absence, not "
              "evidence: %r" % (_gw11["findings"],),
              _gw11["ok"] is True and _gw11["findings"] == [])
    finally:
        _harness.remove_tree(_tmp)

    _gw12 = M.gone_finding("docs/audit/journal/2026-01.a.jsonl")
    check("gw12 the finding NAMES the file and carries both commands that "
          "answer for it - the content git still holds, and the commit that "
          "removed it. A deletion says nothing about intent, so a sentence that "
          "only accused would leave its reader nowhere to go: %r" % (_gw12,),
          _gw12.count("docs/audit/journal/2026-01.a.jsonl") == 3
          and "git checkout -- docs/audit/journal/2026-01.a.jsonl" in _gw12
          and "git log --diff-filter=D -- docs/audit/journal/2026-01.a.jsonl"
          in _gw12)

    _worktree_writer_cases(check)
    _details_key_cases(check)
    _event_cases(check)
    _free_text_cases(check)
    _stale_lock_cases(check)
    _harness.stage(check, "nl-block", _line_ending_cases)


# --- nl: every trail and ledger writer writes LF, whatever the platform ---------
# The trail is committed and hash-chained, so its bytes must be the same on every
# machine that appends to it. A text-mode handle opened without `newline` writes
# the platform's line separator, which on Windows is CRLF; the cases below put
# that default in place on any platform and read back the bytes each writer
# left. The cases cover the journal, the evidence ledger, the usage ledger and
# the gate-events feed together because the property is one rule over all of
# their writers, not one per module.
def _under_crlf_default(fn):
    """`fn()` with every text-mode open that names no `newline` writing CRLF for
    LF - Windows' default - on this platform too; both spellings of `open` are
    put back afterwards, raise or not."""
    import builtins
    import io
    real = io.open

    def crlf_open(file, mode="r", buffering=-1, encoding=None, errors=None,
                  newline=None, closefd=True, opener=None):
        if "b" not in mode and newline is None and any(c in mode for c in "wax+"):
            newline = "\r\n"
        return real(file, mode, buffering, encoding, errors, newline, closefd,
                    opener)
    builtins.open, io.open = crlf_open, crlf_open
    try:
        return fn()
    finally:
        builtins.open, io.open = real, real


def _bytes_of(path):
    with open(str(path), "rb") as fh:
        return fh.read()


def _line_ending_cases(check):
    import _config
    import _evidence_io
    import usage_ledger
    tmp = tempfile.mkdtemp(prefix="jio-nl-")
    try:
        probe = os.path.join(tmp, "probe.txt")

        def plain_write():
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("a\nb\n")
        _under_crlf_default(plain_write)
        check("nl0 THE SIMULATION BITES: under it, a text-mode write naming no "
              "newline writes CRLF - without this every case below could pass "
              "over a patch that changed nothing: %r" % (_bytes_of(probe),),
              _bytes_of(probe) == b"a\r\nb\r\n")

        proj = _anchor_project(tmp, "journal")
        path = _under_crlf_default(lambda: M.append(
            proj, {"action": "task.start", "target": "P1.1",
                   "actor": {"sessionId": "s1"}}))
        raw = _bytes_of(path) if path else b""
        check("nl1 the journal's appender writes LF under a CRLF default: %r"
              % (raw[-40:],),
              raw.endswith(b"\n") and b"\r" not in raw and raw.count(b"\n") == 1)

        merged = os.path.join(tmp, "merged.jsonl")
        _under_crlf_default(lambda: M.write_merged(merged, '{"a":1}\n{"b":2}\n'))
        check("nl2 ...and so does the merge's rewrite of a journal file: %r"
              % (_bytes_of(merged),),
              _bytes_of(merged) == b'{"a":1}\n{"b":2}\n')

        eproj = _anchor_project(tmp, "evidence")
        epath = _under_crlf_default(lambda: _evidence_io.append_row(
            eproj, {"ts": "2026-09-01T00:00:00Z", "taskId": "P1.1"},
            writer="ci-1"))
        eraw = _bytes_of(epath)
        check("nl3 the evidence ledger's appender writes LF under a CRLF "
              "default: %r" % (eraw[-40:],),
              eraw.endswith(b"\n") and b"\r" not in eraw
              and eraw.count(b"\n") == 1)

        udir = os.path.join(tmp, "usage")
        n = _under_crlf_default(lambda: usage_ledger.append_rows(
            udir, [{"ts": "2026-09-01T09", "out": 5},
                   {"ts": "2026-09-01T10", "out": 6}]))
        uraw = _bytes_of(os.path.join(udir, "2026-09.jsonl"))
        check("nl4 the usage ledger's appender writes LF under a CRLF default: "
              "%r rows, %r" % (n, uraw[-40:]),
              n == 2 and b"\r" not in uraw and uraw.count(b"\n") == 2)

        gdir = os.path.join(tmp, "logs")
        _under_crlf_default(lambda: _config.append_gate_event(
            gdir, {"event": "deny", "file": "src/a.ts"}))
        graw = _bytes_of(os.path.join(gdir, _config.GATE_EVENTS_FILE))
        rewritten = os.path.join(tmp, "rewritten.jsonl")
        _under_crlf_default(lambda: _config.atomic_write_text(
            rewritten, '{"a":1}\n{"b":2}\n'))
        check("nl5 the gate-events feed's appender, and the rewrite that trims "
              "it, write LF under a CRLF default: %r / %r"
              % (graw[-30:], _bytes_of(rewritten)),
              graw.endswith(b"\n") and b"\r" not in graw
              and _bytes_of(rewritten) == b'{"a":1}\n{"b":2}\n')

        # A trail a plugin wrote through a text-mode handle on Windows: its rows
        # are committed ending in CRLF. A row appended since ends in LF, and the
        # chain must still verify - `row_hash` hashes each row's canonical JSON,
        # never the line it was read from, and the git anchor's committed prefix
        # is still a byte prefix of the working copy.
        old = _anchor_project(tmp, "old-windows")
        git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
               "-c", "commit.gpgsign=false", "-C", old]
        _harness.git(None, "init", "-q", prefix=git)
        first = M.append(old, {"action": "task.start", "target": "P1.1",
                               "actor": {"sessionId": "s1"}})
        M.append(old, {"action": "task.done", "target": "P1.1",
                       "actor": {"sessionId": "s1"}})
        lf = _bytes_of(first)
        with open(first, "wb") as fh:
            fh.write(lf.replace(b"\n", b"\r\n"))
        _harness.git(None, "add", "-A", prefix=git)
        _harness.git(None, "commit", "-qm", "crlf trail", prefix=git)
        M.append(old, {"action": "task.start", "target": "P1.2",
                       "actor": {"sessionId": "s1"}})
        mixed = _bytes_of(first)
        res = M.verify(old)
        check("nl6 a trail committed with CRLF rows by an older plugin on "
              "Windows still verifies after an LF row is appended to it - two "
              "CRLF rows then one LF row, chained and anchored: %r rows, %r, "
              "unanchored %r" % (res.get("rows"), res.get("findings"),
                                 res.get("unanchored")),
              mixed.count(b"\r\n") == 2 and mixed.count(b"\n") == 3
              and res["ok"] and res["rows"] == 3 and not res["findings"]
              and not res.get("unanchored"))

        # The simulation has to bite before nl8 can mean anything: a plain
        # rmtree under it leaves a read-only file behind and says nothing.
        bite = os.path.join(tmp, "bite")
        os.makedirs(os.path.join(bite, "objects"))
        loose = os.path.join(bite, "objects", "loose")
        with open(loose, "w") as fh:
            fh.write("x")
        os.chmod(loose, 0o444)
        _under_windows_unlink(lambda: shutil.rmtree(bite, ignore_errors=True))
        check("nl7 THE SIMULATION BITES: under it, a plain rmtree with "
              "ignore_errors leaves a read-only file behind and raises nothing "
              "- the shape git's loose objects have, and what leaked this "
              "block's directory into the working directory on Windows: %r"
              % (os.path.exists(loose),),
              os.path.exists(loose))
    finally:
        # The fixture holds a git repository (nl6), whose loose objects git
        # writes read-only; Windows refuses to unlink those, so the removal is
        # made under that rule here on every platform. A removal that fails
        # under it is retried without it, so a red nl8 never also leaks.
        gone = _under_windows_unlink(lambda: _harness.remove_tree(tmp))
        if not gone:
            _harness.remove_tree(tmp)
    check("nl8 the block's fixture, a git repository inside it, is removed "
          "under Windows' read-only unlink rule - nothing is left in the "
          "directory TMPDIR names: %r" % (gone,),
          gone is True and not os.path.lexists(tmp))
    rmtree_calls = _cleanup_calls(__file__, "shutil", "rmtree")
    removals = _cleanup_calls(__file__, "_harness", "remove_tree")
    check("nl9 ...and no `finally` in this file removes a fixture by a bare "
          "rmtree: every cleanup goes through the house remove_tree, which "
          "takes a read-only tree too - bare at lines %r, house at %r"
          % (rmtree_calls, removals),
          rmtree_calls == [] and len(removals) > 1)


def _under_windows_unlink(fn):
    """`fn()` with `os.unlink`/`os.remove` refusing a file whose owner-write bit
    is clear, as Windows does for its read-only attribute - POSIX unlinks
    through the directory's write bit instead, which is why a leak of a git
    fixture is invisible off Windows. Both are put back afterwards, raise or
    not."""
    import stat
    real_unlink, real_remove = os.unlink, os.remove

    def refusing(path, *args, **kwargs):
        dir_fd = kwargs.get("dir_fd")
        st = (os.lstat(path, dir_fd=dir_fd) if dir_fd is not None
              else os.lstat(path))
        if not stat.S_ISLNK(st.st_mode) and not st.st_mode & stat.S_IWUSR:
            raise PermissionError(errno.EACCES, "read-only (emulated)", path)
        return real_unlink(path, *args, **kwargs)
    os.unlink, os.remove = refusing, refusing
    try:
        return fn()
    finally:
        os.unlink, os.remove = real_unlink, real_remove


def _cleanup_calls(path, owner, attr):
    """Line numbers of every `<owner>.<attr>(...)` call inside a `finally` body
    in the source at `path` - the place a fixture is removed, which is narrower
    than every call on purpose: nl7 runs a bare rmtree to show it leaks."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    finals = [stmt for node in ast.walk(tree) if isinstance(node, ast.Try)
              for stmt in node.finalbody]
    return sorted(set(node.lineno for stmt in finals for node in ast.walk(stmt)
                      if isinstance(node, ast.Call)
                      and isinstance(node.func, ast.Attribute)
                      and node.func.attr == attr
                      and isinstance(node.func.value, ast.Name)
                      and node.func.value.id == owner))


# --- sl: a stale lock is broken by exactly one waiter ---------------------------
# Every waiter that finds the lock taken judges it by its age, and the judgement is
# a stat taken BEFORE the removal. A waiter preempted between the two can wake to a
# lock another waiter has already broken and replaced with its own; removing the
# name then removes a live lock, two writers append with one `prev`, and `verify`
# reports a tamper nobody committed. sl1 stages that interleaving exactly: the
# waiter's own stat of the lock is the moment the other waiter acts.
_STALE_AGE = 60     # comfortably past LOCK_STALE_SECONDS, read off the module below


def _plant_lock(lock, age):
    with open(lock, "w"):
        pass
    then = time.time() - age
    os.utime(lock, (then, then))
    return os.stat(lock)


def _identity(st):
    return (st.st_ino, st.st_mtime_ns)


def _acquire_outcome(path):
    """('took', lock) or ('declined', message) - which way one `_acquire` went."""
    try:
        return ("took", M._acquire(path))
    except IOError as exc:
        return ("declined", str(exc))


def _with_wait(seconds, body):
    saved = M.LOCK_WAIT_SECONDS
    M.LOCK_WAIT_SECONDS = seconds
    try:
        return body()
    finally:
        M.LOCK_WAIT_SECONDS = saved


def _overtaken_waiter(tmp):
    """The waiter reads the planted lock as stale; inside that very stat another
    waiter breaks it and takes its own. What the first waiter does next is the
    question. Returns (outcome, fresh identity, identity left at the lock name)."""
    path = os.path.join(tmp, "overtaken.jsonl")
    lock = path + ".lock"
    _plant_lock(lock, _STALE_AGE)
    real_stat = os.stat
    staged = {}

    def stat(target, *args, **kwargs):
        st = real_stat(target, *args, **kwargs)
        if os.fspath(target) == lock and "fresh" not in staged:
            os.unlink(lock)                    # the other waiter breaks it...
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd)                       # ...and takes its own
            staged["fresh"] = _identity(real_stat(lock))
        return st

    os.stat = stat
    try:
        outcome = _with_wait(0.3, lambda: _acquire_outcome(path))
    finally:
        os.stat = real_stat
    left = _identity(os.stat(lock)) if os.path.exists(lock) else None
    return outcome, staged.get("fresh"), left


def _young_lock_waiter(tmp):
    path = os.path.join(tmp, "young.jsonl")
    lock = path + ".lock"
    planted = _identity(_plant_lock(lock, max(1, M.LOCK_STALE_SECONDS // 3)))
    outcome = _with_wait(0.3, lambda: _acquire_outcome(path))
    left = _identity(os.stat(lock)) if os.path.exists(lock) else None
    return outcome, planted, left


def _breakers_left(lock):
    """Every file a break left beside `lock`: the breaker itself and any name a
    waiter renamed one to. Listed, so a case can count them."""
    stem = os.path.basename(lock) + ".break"
    return sorted(n for n in os.listdir(os.path.dirname(lock))
                  if n.startswith(stem))


def _lone_stale_waiter(tmp, stale_breaker=False):
    """A stale lock and no other waiter - with, when asked, a stale breaker beside
    it, which is what a waiter that died or stopped mid-break leaves. Returns
    (outcome, planted identity, identity left at the lock name, breakers left)."""
    name = "lone-breaker" if stale_breaker else "lone"
    path = os.path.join(tmp, name + ".jsonl")
    lock = path + ".lock"
    planted = _identity(_plant_lock(lock, _STALE_AGE))
    if stale_breaker:
        _plant_lock(lock + ".break", _STALE_AGE)
    outcome = _with_wait(0.3, lambda: _acquire_outcome(path))
    left = _identity(os.stat(lock)) if os.path.exists(lock) else None
    breakers = _breakers_left(lock)
    if outcome[0] == "took":
        M._release(outcome[1])
    return outcome, planted, left, breakers


def _overtaken_breaker_clear(tmp, name="breaker", putback_errno=None,
                             interrupt=False):
    """A stale lock, and beside it a stale breaker. The waiter reads the breaker as
    stale; inside that very stat another waiter clears it and takes a fresh
    breaker of its own, and is about to judge the lock under it. Returns
    (outcome, the other waiter's breaker identity, identity left at the breaker
    name, identity left at the lock name, planted lock identity, breakers left).

    `putback_errno` makes the filesystem refuse to create the breaker name while
    it is empty, with that errno - a mount that cannot do what the put-back asks.
    `interrupt` raises KeyboardInterrupt from the waiter's re-judgement of the file
    its rename took, which is the moment a claim is on disk under its own name."""
    path = os.path.join(tmp, name + ".jsonl")
    lock = path + ".lock"
    breaker = lock + ".break"
    planted = _identity(_plant_lock(lock, _STALE_AGE))
    _plant_lock(breaker, _STALE_AGE)
    real_stat = os.stat
    staged = {}

    def stat(target, *args, **kwargs):
        st = real_stat(target, *args, **kwargs)
        if os.fspath(target) == breaker and "fresh" not in staged:
            os.unlink(breaker)                 # the other waiter clears it...
            fd = os.open(breaker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd)                       # ...and takes its own
            staged["fresh"] = _identity(real_stat(breaker))
        return st

    real_open = os.open
    # Read only when asked for, so a module without the helper still runs every
    # case and fails each on its assertion rather than all of them on one lookup.
    real_is_stale = getattr(M, "_is_stale", None)

    def refusing_open(target, flags, *args, **kwargs):
        if (os.fspath(target) == breaker and "fresh" in staged
                and not os.path.exists(breaker)):
            raise OSError(putback_errno, os.strerror(putback_errno), breaker)
        return real_open(target, flags, *args, **kwargs)

    def interrupted_is_stale(target):
        if os.fspath(target).startswith(breaker + "."):
            raise KeyboardInterrupt("staged")
        return real_is_stale(target)

    os.stat = stat
    if putback_errno is not None:
        os.open = refusing_open
    if interrupt:
        M._is_stale = interrupted_is_stale
    try:
        outcome = _with_wait(0.3, lambda: _acquire_outcome(path))
    except KeyboardInterrupt as exc:
        outcome = ("interrupted", str(exc))
    finally:
        os.stat = real_stat
        os.open = real_open
        if interrupt:
            M._is_stale = real_is_stale
    at_breaker = (_identity(os.stat(breaker)) if os.path.exists(breaker)
                  else None)
    at_lock = _identity(os.stat(lock)) if os.path.exists(lock) else None
    return (outcome, staged.get("fresh"), at_breaker, at_lock, planted,
            _breakers_left(lock))


# The stress writer. Two windows are widened with a random sliver of sleep, each
# standing for a scheduler preempting the writer there, so a short run reaches
# what a long one reaches by luck: every stat of a lock sleeps AFTER reading it
# (between judging the lock and acting on the judgement), and the tail read sleeps
# before the row is written (so two writers that both believe they hold the lock
# overlap, rather than happening to take turns). A lock that holds makes both
# sleeps harmless; a lock lost to a second breaker forks the chain.
#
# The writer's wait is raised far past the queue the sleeps build up, so a slow
# machine cannot turn a writer that merely waited too long into a red trial. A
# longer wait never hides a lost lock: a double break still forks the chain, which
# `verify` and the row count both see.
_RACE_WRITER = r"""
import errno, os, random, sys, time
sys.dont_write_bytecode = True
scripts, project, ready, go, out, k = sys.argv[1:7]
deny = sys.argv[7:8] == ["deny"]
sys.path.insert(0, scripts)
import _output
_output.install_path()
import _journal_io as M
M.LOCK_WAIT_SECONDS = 60
real_open = os.open
denied = {}
def exclusive_open(path, flags, *args, **kwargs):
    # The first two exclusive creates of the lock and of its breaker are refused
    # as Windows refuses a name another process still holds open.
    name = os.fspath(path)
    if (deny and flags & os.O_EXCL
            and (name.endswith(".lock") or name.endswith(".lock.break"))):
        denied[name] = denied.get(name, 0) + 1
        if denied[name] <= 2:
            raise PermissionError(errno.EACCES, "Permission denied", name)
    return real_open(path, flags, *args, **kwargs)
os.open = exclusive_open
real_stat = os.stat
def stat(target, *args, **kwargs):
    st = real_stat(target, *args, **kwargs)
    if os.fspath(target).endswith(".lock"):
        time.sleep(random.uniform(0, 0.015))
    return st
os.stat = stat
real_read = M.read_file
def read_file(path):
    got = real_read(path)
    time.sleep(random.uniform(0, 0.01))
    return got
M.read_file = read_file
open(ready, "w").close()
while not os.path.exists(go):
    time.sleep(0.0005)
try:
    M._append(project, {"action": "probe.race", "summary": "writer %s" % k,
                        "actor": {"sessionId": "S-RACE", "via": "fixture"}})
    said = "ok"
except Exception as exc:
    said = "refused: %s" % exc
with open(out, "w") as fh:
    fh.write(said)
"""

_RACE_TRIALS = 4
_RACE_WRITERS = 8


def _race_env():
    return dict((k, v) for k, v in os.environ.items()
                if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")


def _wait_for(paths, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if all(os.path.exists(p) for p in paths):
            return True
        time.sleep(0.005)
    return False


def _race_trial(tmp, n, deny=False):
    """One trial: a seed row, a stale lock planted on its file, then every writer
    released at once. Returns what was observed, never a verdict. `deny` has each
    writer's first creates of the lock and the breaker refused as a sharing
    denial."""
    root = _anchor_project(tmp, "race-%s%d" % ("deny-" if deny else "", n))
    seed_path = M.append(root, {"action": "probe.seed", "summary": "seed",
                                "actor": {"sessionId": "S-RACE", "via": "fixture"}})
    if not seed_path:
        return {"seeded": False}
    _plant_lock(seed_path + ".lock", _STALE_AGE)
    tag = "%s%d" % ("deny-" if deny else "", n)
    gate = os.path.join(tmp, "race-%s-go" % tag)
    ready = [os.path.join(tmp, "race-%s-ready-%d" % (tag, k))
             for k in range(_RACE_WRITERS)]
    outs = [os.path.join(tmp, "race-%s-out-%d" % (tag, k))
            for k in range(_RACE_WRITERS)]
    procs = [subprocess.Popen([sys.executable, "-c", _RACE_WRITER,
                               _output.SCRIPTS_DIR, root, ready[k], gate,
                               outs[k], str(k)] + (["deny"] if deny else []),
                              env=_race_env())
             for k in range(_RACE_WRITERS)]
    all_ready = _wait_for(ready, 60)
    open(gate, "w").close()
    for proc in procs:
        try:
            proc.wait(60)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    said = []
    for out in outs:
        try:
            with open(out, encoding="utf-8") as fh:
                said.append(fh.read())
        except OSError:
            said.append("no answer")
    rows, _torn = M.read_file(seed_path)
    verdict = M.verify(root)
    return {"seeded": True, "allReady": all_ready, "said": said,
            "rows": len([r for r in rows if not r.get("_unparseable")]),
            "verifyOk": bool(verdict.get("ok")),
            "findings": verdict.get("findings"),
            "lockLeft": os.path.exists(seed_path + ".lock"),
            "breakersLeft": _breakers_left(seed_path + ".lock")}


def _race_landed(trial):
    return (trial.get("seeded") and trial.get("allReady")
            and trial.get("said") == ["ok"] * _RACE_WRITERS
            and trial.get("rows") == _RACE_WRITERS + 1
            and trial.get("verifyOk") and not trial.get("lockLeft")
            and trial.get("breakersLeft") == [])


def _stale_lock_cases(check):
    tmp = tempfile.mkdtemp(prefix="journal-stale-lock-")
    try:
        _stale_age_ok = _STALE_AGE > M.LOCK_STALE_SECONDS
        check("sl0 the planted age is past the module's stale bound, so every "
              "stale case below plants what the module calls stale: %r"
              % ((_STALE_AGE, M.LOCK_STALE_SECONDS),), _stale_age_ok)

        _out, _fresh, _left = _overtaken_waiter(tmp)
        check("sl1 a waiter that read the lock as stale after another waiter had "
              "broken it and taken its own leaves that new lock in place and "
              "waits for it: %r" % ((_out, _fresh, _left),),
              _fresh is not None and _left == _fresh and _out[0] == "declined")

        # The allow twin of sl1, for the mutation that stops breaking anything:
        # a lock nobody holds any more is still broken, and the waiter takes it.
        _lone, _planted, _lone_left, _lone_brk = _lone_stale_waiter(tmp)
        check("sl2 ...and a stale lock no other waiter touched is still broken, "
              "the lone waiter taking the lock in its place and leaving no "
              "breaker behind: %r" % ((_lone, _planted, _lone_left, _lone_brk),),
              _lone[0] == "took" and _lone_left is not None
              and _lone_left != _planted and _lone_brk == [])

        _young, _y_planted, _y_left = _young_lock_waiter(tmp)
        check("sl3 a lock younger than LOCK_STALE_SECONDS is waited for and never "
              "broken: the waiter declines and the planted lock is the one left: "
              "%r" % ((_young, _y_planted, _y_left),),
              _young[0] == "declined" and _y_left == _y_planted)

        _trials = [_race_trial(tmp, n) for n in range(_RACE_TRIALS)]
        _bad = [t for t in _trials if not _race_landed(t)]
        check("sl4 with a stale lock planted and every writer released together, "
              "over repeated trials, every write lands and verify finds no chain "
              "break, and no breaker is left; each trial that went wrong, as "
              "(answers, rows, verifyOk, lockLeft, breakersLeft): %r"
              % ([(t.get("said"), t.get("rows"), t.get("verifyOk"),
                   t.get("lockLeft"), t.get("breakersLeft")) for t in _bad],),
              len(_trials) == _RACE_TRIALS and not _bad)

        _b = _overtaken_breaker_clear(tmp)
        _b_out, _b_fresh, _b_at, _b_lock, _b_planted, _b_left = _b
        check("sl5 a waiter that read a breaker as stale after another waiter had "
              "cleared it and taken its own leaves that breaker in place, exactly "
              "one of it, and breaks nothing while it is held: %r" % (_b,),
              _b_fresh is not None and _b_at is not None
              and _b_at[1] >= _b_fresh[1]
              and _b_left == ["breaker.jsonl.lock.break"]
              and _b_out[0] == "declined" and _b_lock == _b_planted)

        # The allow twin of sl5: a stale breaker nobody else touched is cleared,
        # and the stale lock behind it is broken and taken.
        _lb = _lone_stale_waiter(tmp, stale_breaker=True)
        check("sl6 ...and a stale breaker no other waiter touched is cleared, the "
              "stale lock behind it broken and taken, and no breaker left: %r"
              % (_lb,),
              _lb[0][0] == "took" and _lb[2] is not None
              and _lb[2] != _lb[1] and _lb[3] == [])

        # A mount without what the put-back needs: it is refused with an errno
        # other than "the name is taken". The waiter must not go on as if the
        # breaker it took were given back - it declines, says why, and leaves
        # neither its claim nor the planted lock touched.
        _rf = _overtaken_breaker_clear(tmp, name="refused",
                                       putback_errno=errno.EPERM)
        check("sl7 a put-back refused for a reason other than a taken name is "
              "raised, not swallowed: the append declines naming the breaker it "
              "could not give back, no claim is left, and the lock is untouched: "
              "%r" % (_rf,),
              _rf[0][0] == "declined" and "could not be put back" in _rf[0][1]
              and _rf[5] == [] and _rf[3] == _rf[4])

        _ki = _overtaken_breaker_clear(tmp, name="interrupted", interrupt=True)
        check("sl8 an interrupt landing while a claim is on disk under the "
              "waiter's own name still releases the claim: the interrupt "
              "propagates and no claim file is left beside the lock: %r" % (_ki,),
              _ki[0][0] == "interrupted"
              and not [n for n in _ki[5] if n != "interrupted.jsonl.lock.break"])

        # Windows answers a breaker create that races the previous breaker's
        # unlink with a permission error, not "exists". The denial is simulated
        # on any platform by an os.open that refuses the breaker name.
        _lock = os.path.join(tmp, "denied.jsonl.lock")
        with open(_lock, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("{}")
        _real_open = os.open

        def _denying(refusal):
            def _open(path, flags, *args, **kwargs):
                if str(path).endswith(".break"):
                    raise refusal
                return _real_open(path, flags, *args, **kwargs)
            return _open
        _outcomes = []
        for _refusal in (PermissionError(errno.EACCES, "Permission denied"),
                         OSError(errno.EACCES, "Permission denied")):
            os.open = _denying(_refusal)
            try:
                _outcomes.append(M._break_stale(_lock))
            except OSError as exc:
                _outcomes.append("raised %s" % (exc,))
            finally:
                os.open = _real_open
        check("sl9 a breaker create refused with a permission error - the "
              "Windows spelling of losing the .lock.break race - is a lost race: "
              "the waiter answers False so its acquire retries inside the "
              "deadline, breaks nothing, and the lock is untouched: %r"
              % (_outcomes,),
              _outcomes == [False, False] and os.path.exists(_lock))
        os.open = _denying(OSError(errno.ENOSPC, "No space left on device"))
        try:
            M._break_stale(_lock)
            _other = "returned"
        except OSError as exc:
            _other = exc.errno
        finally:
            os.open = _real_open
        # The second direction: a refusal that is NOT a lost race still raises,
        # so catching permission errors did not turn into catching everything.
        check("sl10 ...and a breaker create refused for any other reason is "
              "still raised, not swallowed as a lost race: %r" % (_other,),
              _other == errno.ENOSPC)

        # A create or an unlink of the lock itself refused as Windows refuses a
        # name another process still holds open, twice and then let through.
        def _refused_twice(real, suffix):
            calls = {"n": 0}

            def seam(path, *args, **kwargs):
                if os.fspath(path).endswith(suffix):
                    calls["n"] += 1
                    if calls["n"] <= 2:
                        raise PermissionError(errno.EACCES, "Permission denied")
                return real(path, *args, **kwargs)
            return seam, calls
        _held = os.path.join(tmp, "held.jsonl")
        os.open, _calls = _refused_twice(_real_open, "held.jsonl.lock")
        try:
            _took = M._acquire(_held)
        except OSError as exc:
            _took = "raised %s" % (exc,)
        finally:
            os.open = _real_open
        check("sl11 a lock create refused as a sharing denial is contention, "
              "retried inside the deadline until the holder lets go, and the "
              "append takes the lock: %r" % ((_took, _calls["n"]),),
              _took == _held + ".lock" and _calls["n"] == 3
              and os.path.exists(_held + ".lock"))
        if not os.path.exists(_held + ".lock"):
            open(_held + ".lock", "w").close()      # sl12 stands on its own
        _real_unlink = os.unlink
        os.unlink, _calls = _refused_twice(_real_unlink, "held.jsonl.lock")
        try:
            M._release(_held + ".lock")
        finally:
            os.unlink = _real_unlink
        check("sl12 ...and a release whose unlink meets the same denial gives the "
              "lock back once the reader closes it, rather than leaving a lock "
              "nobody holds for every later writer to wait out: %r"
              % ((_calls["n"], os.path.exists(_held + ".lock")),),
              _calls["n"] == 3 and not os.path.exists(_held + ".lock"))

        _denied_trial = _race_trial(tmp, 0, deny=True)
        check("sl13 sl4's race with every writer's first creates of the lock AND "
              "of its breaker refused as a sharing denial still writes every row, "
              "with no refused append, no chain break and no breaker left: %r"
              % ((_denied_trial.get("said"), _denied_trial.get("rows"),
                  _denied_trial.get("verifyOk"), _denied_trial.get("lockLeft"),
                  _denied_trial.get("breakersLeft")),),
              _race_landed(_denied_trial))
    finally:
        _harness.remove_tree(tmp)


def _worktree_writer_cases(check):
    """(wk) ONE WRITER PER FILE, AND A SESSION DRIVING TWO WORKTREES IS TWO.

    The per-writer layout keeps journal merges conflict-free only while each file
    has one writer, and the writer id was the session alone: every worktree a
    session drove appended the same basename, and merging two of those branches
    refused a file whose same-second rows said different things. Measured merging
    main into a phase branch, resolved by hand."""
    import subprocess
    ok, pair = _harness.attempt(_harness.worktree_pair, "journal-io-wt-")
    if not ok:
        check("wk0 the worktree fixture builds (%s)" % (pair,), False)
        return
    main, wt_a = pair["main"], pair["wt"]
    wt_b = os.path.join(pair["root"], "main-B")
    git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
           "-c", "commit.gpgsign=false"]
    _harness.git(main, "worktree", "add", "-q", wt_b, "-b", "chore/b",
                 prefix=git, timeout=30)
    sid = "cccccccc-0000-4000-8000-00000000000c"

    def row(project, what):
        return M.append(project, {"action": "task.start", "target": "",
                                  "summary": what,
                                  "actor": {"sessionId": sid, "via": "cli"}})
    in_a, in_b, in_main = row(wt_a, "a"), row(wt_b, "b"), row(main, "m")
    check("wk1 two linked worktrees driven by ONE session append to two "
          "different files - the writer is the session AND the worktree",
          bool(in_a) and bool(in_b)
          and os.path.basename(in_a) != os.path.basename(in_b),
          repr((in_a, in_b)))
    check("wk2 ...while the main checkout keeps the session-keyed name every "
          "earlier release wrote, so an existing file goes on growing",
          bool(in_main) and os.path.basename(in_main)
          == "%s.%s.jsonl" % (time.strftime("%Y-%m", time.gmtime()),
                              M.writer_id({"sessionId": sid})),
          repr(in_main))
    check("wk3 the worktree files still name the session they belong to - "
          "the session's writer id is the file's writer's first part",
          bool(in_a) and M.writer_of(os.path.basename(in_a)).startswith(
              M.writer_id({"sessionId": sid}) + "."),
          repr(in_a))
    check("wk4 a second row from the same worktree lands in the SAME file - "
          "the key is stable, not per append",
          row(wt_a, "a2") == in_a)
    old_env = os.environ.get(M.ENV_SESSION_VAR)
    os.environ[M.ENV_SESSION_VAR] = sid
    try:
        idx = M.session_index(wt_a)
    finally:
        if old_env is None:
            os.environ.pop(M.ENV_SESSION_VAR, None)
        else:
            os.environ[M.ENV_SESSION_VAR] = old_env
    check("wk5 the session index calls a worktree-keyed file the session's own",
          any(os.path.basename(in_a) == os.path.basename(f) for f in idx["mine"]),
          repr(idx["mine"]))
    # Both branches commit their journal and merge into main: no conflict.
    for tree, msg in ((wt_a, "a"), (wt_b, "b")):
        _harness.git(tree, "add", "-A", "docs/audit/journal", prefix=git,
                     timeout=30)
        _harness.git(tree, "commit", "-qm", msg, prefix=git, timeout=30)
    _harness.git(main, "add", "-A", "docs/audit/journal", prefix=git,
                 timeout=30)
    _harness.git(main, "commit", "-qm", "m", prefix=git, timeout=30)
    merges = [subprocess.run(git + ["merge", "--no-edit", "-q", br], cwd=main,
                             capture_output=True, text=True, timeout=30)
              for br in ("chore/p48", "chore/b")]
    check("wk6 merging both worktree branches into main raises no journal "
          "conflict", all(m.returncode == 0 for m in merges),
          repr([(m.returncode, m.stdout[-200:]) for m in merges]))
    _files = sorted(set(r.get("_file") for r in M.read_all(main)))
    check("wk8 every reader that walks the trail - read_all, and through it the "
          "record-key dedup and the session index - reads the worktree-keyed "
          "names beside the old one",
          len(_files) == 3
          and sum(1 for f in _files if "." + M.WORKTREE_MARK in f) == 2,
          repr(_files))
    # wk9-wk11: WHICH checkout is a linked worktree is git's answer, and the key
    # lives in that worktree's own git dir - so neither the config's gitRoot nor
    # a shared stateDir can make two worktrees one writer.
    nested = os.path.join(pair["root"], "nested")
    os.makedirs(os.path.join(nested, ".claude"))
    with open(os.path.join(nested, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"gitRoot": "repo"}, fh)
    _harness.git(main, "worktree", "add", "-q", os.path.join(nested, "repo"),
                 "-b", "chore/nested", prefix=git, timeout=30)
    ncfg = M.load_config(nested)
    check("wk9 a project whose gitRoot is a linked worktree gets a worktree key "
          "- git is asked where the gitRoot says the repository is",
          bool(M.worktree_key(nested, ncfg)), repr(M.worktree_key(nested, ncfg)))
    shared = {"stateDir": os.path.join(pair["root"], "one-shared-state")}
    ka, kb = M.worktree_key(wt_a, shared), M.worktree_key(wt_b, shared)
    check("wk10 two worktrees configured with ONE absolute stateDir still get "
          "two keys - the key is kept in each worktree's own git dir",
          bool(ka) and bool(kb) and ka != kb, repr((ka, kb)))
    check("wk11 SECOND DIRECTION: the main checkout gets no key, whatever the "
          "config says", M.worktree_key(main, shared) is None)
    # wk12/wk13: the key is asked of git once per git root in a process, and
    # a caller that hands no config still gets the project's gitRoot honoured.
    import subprocess as _sp
    _real_run = _sp.run
    _git_calls = []

    def _counting_run(argv, *a, **k):
        if list(argv[:1]) == ["git"] and "rev-parse" in argv:
            _git_calls.append(tuple(argv))
        return _real_run(argv, *a, **k)
    _sp.run = _counting_run
    try:
        _keys = [M.worktree_key(wt_b) for _i in range(5)]
    finally:
        _sp.run = _real_run
    check("wk12 five appends' keys for one worktree ask git ONCE - the answer "
          "is kept per git root for the process",
          len(set(_keys)) == 1 and _keys[0] and len(_git_calls) <= 1,
          repr((_keys, len(_git_calls))))
    check("wk13 a caller that hands NO config gets the project's own - its "
          "gitRoot subdirectory is honoured", bool(M.worktree_key(nested)),
          repr(M.worktree_key(nested)))
    # wk14/wk15: only a positive answer is kept, and it is revalidated against
    # the worktree's `.git` file, so a worktree removed and added back at the
    # same path - a fresh git dir with no token - gets a fresh key.
    _before = M.worktree_key(wt_b)
    _harness.git(main, "worktree", "remove", "--force", wt_b, prefix=git,
                 timeout=30)
    _harness.git(main, "worktree", "add", "-q", wt_b, "-b", "chore/b-again",
                 prefix=git, timeout=30)
    _after = M.worktree_key(wt_b)
    check("wk14 a worktree removed and added back at the same path gets a NEW "
          "key - the kept answer is checked against its `.git` file",
          bool(_before) and bool(_after) and _before != _after,
          repr((_before, _after)))
    _real_run2 = _sp.run
    _calls2 = []

    def _count2(argv, *a, **k):
        if list(argv[:1]) == ["git"]:
            _calls2.append(tuple(argv))
        return _real_run2(argv, *a, **k)
    _sp.run = _count2
    try:
        _main_keys = [M.worktree_key(main) for _i in range(3)]
    finally:
        _sp.run = _real_run2
    check("wk15 a main checkout - a `.git` DIRECTORY - is answered None with no "
          "git process at all", _main_keys == [None] * 3
          and _calls2 == [], repr((_main_keys, _calls2)))
    _later = os.path.join(pair["root"], "later-wt")
    os.makedirs(_later)
    _none_first = M.worktree_key(_later)
    os.rmdir(_later)
    _harness.git(main, "worktree", "add", "-q", _later, "-b", "chore/later",
                 prefix=git, timeout=30)
    _then = M.worktree_key(_later)
    _real_uncached = M._worktree_key_uncached
    M._WORKTREE_KEYS.clear()
    M._worktree_key_uncached = lambda where: None       # git failed, once
    try:
        _failed = M.worktree_key(wt_a)
    finally:
        M._worktree_key_uncached = _real_uncached
    _recovered = M.worktree_key(wt_a)
    check("wk17 a failed answer for a real worktree is not kept either: the "
          "next call asks again and gets the key",
          _failed is None and bool(_recovered), repr((_failed, _recovered)))
    check("wk16 a None is never kept: a path that was not a worktree when first "
          "asked, and is one now, gets its key",
          _none_first is None and bool(_then), repr((_none_first, _then)))
    # wk18/wk19: a project that is a SUBDIRECTORY of a linked worktree has no
    # `.git` of its own, so the per-root key above keeps nothing for it; the
    # git dirs are asked through the process's place memo instead, which keeps
    # them while the worktree's `.git` entry is the same entry.
    _sw = os.path.join(pair["root"], "sub-wt")
    _harness.git(main, "worktree", "add", "-q", _sw, "-b", "chore/sub-wt",
                 prefix=git, timeout=30)
    _deep = os.path.join(_sw, "deep", "er")
    os.makedirs(_deep)
    _sw_first = M.worktree_key(_deep)
    _real_run3 = _sp.run
    _calls3 = []

    def _count3(argv, *a, **k):
        if list(argv[:1]) == ["git"]:
            _calls3.append(tuple(argv))
        return _real_run3(argv, *a, **k)
    _sp.run = _count3
    try:
        _sw_keys = [M.worktree_key(_deep) for _i in range(3)]
    finally:
        _sp.run = _real_run3
    check("wk18 a subdirectory of a linked worktree asked again starts no git "
          "process - the git dirs are kept beside the worktree's `.git` entry: %r"
          % (_calls3,), bool(_sw_first) and _sw_keys == [_sw_first] * 3
          and _sw_first == M.worktree_key(_sw) and _calls3 == [],
          repr((_sw_first, _sw_keys, _calls3)))
    _harness.git(main, "worktree", "remove", "--force", _sw, prefix=git,
                 timeout=30)
    _harness.git(main, "worktree", "add", "-q", _sw, "-b", "chore/sub-wt-2",
                 prefix=git, timeout=30)
    os.makedirs(_deep)
    _sw_again = M.worktree_key(_deep)
    check("wk19 SECOND DIRECTION: the worktree removed and added back at the same "
          "path - a new `.git` entry, a fresh git dir with no token - gives the "
          "subdirectory a NEW key, not the kept one",
          bool(_sw_again) and _sw_again != _sw_first, repr((_sw_first, _sw_again)))
    _swap = os.path.join(pair["root"], "swap")
    _harness.git(None, "init", "-q", _swap, prefix=git, timeout=30)
    _swap_deep = os.path.join(_swap, "deep")
    os.makedirs(_swap_deep)
    _as_main = M.worktree_key(_swap_deep)
    _harness.remove_tree(_swap)
    _harness.git(main, "worktree", "add", "-q", _swap, "-b", "chore/swap",
                 prefix=git, timeout=30)
    os.makedirs(_swap_deep)
    _as_linked = M.worktree_key(_swap_deep)
    check("wk20 SECOND DIRECTION: a main checkout replaced at the same path by a "
          "linked worktree - its `.git` directory now a `gitdir:` file - gives the "
          "subdirectory a key; the git dirs kept for the old `.git` are not reused",
          _as_main is None and bool(_as_linked), repr((_as_main, _as_linked)))
    check("wk7 ...and the merged trail verifies",
          M.verify(main)["ok"], repr(M.verify(main).get("findings")))


# --- the details keys a writer hands over, read by AST ------------------------
# WHY THIS IS A CASE AND NOT A RULE ABOUT ONE WRITER. `normalise_details` keeps only
# the keys `DETAILS_KEYS` holds and drops the rest WITHOUT A WORD - on purpose, so an
# inventive writer cannot decide the row format for every reader after it. The cost
# of that silence is that a writer can believe it recorded a field the trail never
# holds: `phase.merged` handed over its `parent`, the reference said so, and the row
# read back as `{phaseId, branch}`. Nothing at the write site can see that. So this
# reads every writer's HANDOVER and compares its literal keys with the allow-list.
#
# THE SHAPES IT READS, each a literal key written at the site:
#   1. a dict literal carrying both an `"action"` key and a `"details"` key whose
#      value is a dict literal - the entry every append site builds inline;
#   2. `x["details"] = {...}` and `x["details"]["key"] = ...`;
#   3. a same-module WRAPPER: a function with a parameter that its body passes as
#      the value of an entry's `"details"`, called with a dict literal there;
#   4. in a module that holds any of the above, a local named `details` assigned a
#      dict literal, or stored into as `details["key"] = ...`;
#   5. a call of `append_event`, whose third and fourth arguments are both
#      details, given as dict literals.
# WHAT IT CANNOT SEE, so a clean run is about those shapes and nothing wider: a key
# computed at run time (`details[field] = ...`), a block built under another name or
# by `dict(...)` or `**` spread, a wrapper called from another module, and a block
# that arrives as data (`audit-journal.py --details` parses JSON). Those are the
# quiet direction; widening to them would need a data-flow reader.
def _str_const(node):
    """The value of a string literal node, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _subscript_key(node):
    """The literal key of `x["key"]`, on every supported interpreter, or None.

    Python 3.8 wraps a subscript's key in `ast.Index`; 3.9 and later do not.
    """
    key = node.slice
    if hasattr(ast, "Index") and isinstance(key, ast.Index):
        key = key.value
    return _str_const(key)


def _dict_keys(node):
    """[(lineno, key)] for every literal string key of a dict literal."""
    return [(k.lineno, _str_const(k)) for k in node.keys
            if k is not None and _str_const(k) is not None]


def _entry_details(node):
    """The value node of a row entry's `"details"`, or None.

    An ENTRY is a dict literal that carries an `"action"` key too. The pairing is
    what separates a trail row from every other dict here with a `details` field -
    a validator finding, a vocabulary table - whose keys are not the trail's.
    """
    if not isinstance(node, ast.Dict):
        return None
    keys = [_str_const(k) if k is not None else None for k in node.keys]
    if "action" not in keys or "details" not in keys:
        return None
    return node.values[keys.index("details")]


def _wrapper_params(tree):
    """{function name: (position, parameter name)} for shape 3's wrappers."""
    out = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        params = [a.arg for a in fn.args.args]
        for node in ast.walk(fn):
            value = _entry_details(node)
            if isinstance(value, ast.Name) and value.id in params:
                out[fn.name] = (params.index(value.id), value.id)
    return out


def details_handovers(tree):
    """[(lineno, key)] for every literal key this module hands to a `details`."""
    found, writes = [], False
    wrappers = _wrapper_params(tree)
    for node in ast.walk(tree):
        value = _entry_details(node)
        if value is not None:
            writes = True
            if isinstance(value, ast.Dict):
                found.extend(_dict_keys(value))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in wrappers:
            writes = True
            pos, name = wrappers[node.func.id]
            given = [kw.value for kw in node.keywords if kw.arg == name]
            if len(node.args) > pos:
                given.append(node.args[pos])
            for arg in given:
                if isinstance(arg, ast.Dict):
                    found.extend(_dict_keys(arg))
        if isinstance(node, ast.Call) and "append_event" in (
                getattr(node.func, "id", None),
                getattr(node.func, "attr", None)):
            writes = True
            given = node.args[2:4] + [kw.value for kw in node.keywords
                                      if kw.arg in ("ids", "details")]
            for arg in given:
                if isinstance(arg, ast.Dict):
                    found.extend(_dict_keys(arg))
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Subscript):
                continue
            if _subscript_key(target) == "details" \
                    and isinstance(node.value, ast.Dict):
                writes = True
                found.extend(_dict_keys(node.value))
            inner = target.value
            if isinstance(inner, ast.Subscript) \
                    and _subscript_key(inner) == "details" \
                    and _subscript_key(target) is not None:
                writes = True
                found.append((target.lineno, _subscript_key(target)))
    if not writes:
        return found
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "details" \
                    and isinstance(node.value, ast.Dict):
                found.extend(_dict_keys(node.value))
            if isinstance(target, ast.Subscript) \
                    and isinstance(target.value, ast.Name) \
                    and target.value.id == "details" \
                    and _subscript_key(target) is not None:
                found.append((target.lineno, _subscript_key(target)))
    return found


def accepted_details_keys():
    """Every key a handover may carry: the allow-list, plus the one key
    `normalise_details` converts rather than keeps."""
    return set(M.DETAILS_KEYS) | {M._COMMAND_DETAILS_KEY}


def live_details_sources():
    """[(label, text)] for every `.py` under hooks/ and scripts/ the walk reads."""
    sources = []
    for base, label in ((_harness.HOOKS_DIR, "hooks"),
                        (_harness.SCRIPTS_DIR, "scripts")):
        for rel, path in _output.lint_py_files(base):
            with open(path, encoding="utf-8") as fh:
                sources.append(("%s/%s" % (label, rel), fh.read()))
    return sources


def unlisted_details_keys(sources=None):
    """["<file>:<line> <key>", ...] - a literal details key the allow-list drops.

    `sources` is `[(label, text)]`; None walks every `.py` under hooks/ and
    scripts/ through the shared walk. A file that does not parse is a finding in
    its own right: a reader that skipped it would clear a writer nobody read.
    """
    if sources is None:
        sources = live_details_sources()
    accepted = accepted_details_keys()
    out = []
    for label, text in sources:
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            out.append("%s:%s does not parse, so its handovers were not read"
                       % (label, exc.lineno))
            continue
        for lineno, key in details_handovers(tree):
            if key not in accepted:
                out.append("%s:%d %s" % (label, lineno, key))
    return sorted(out)


def _pinned_env(values, fn):
    """`fn()` with every variable `actor.kind` reads taken from `values` alone."""
    names = M.ACTOR_ENV_VARS
    held = dict((n, os.environ.get(n)) for n in names)
    try:
        for name in names:
            os.environ.pop(name, None)
        os.environ.update(values)
        return fn()
    finally:
        for name, value in held.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


def _event_cases(check):
    """The event vocabulary, its bounds, the one builder and the agent word."""
    _keys = ("session", "role", "purpose", "model", "effort", "budgetUsd",
             "costUsd", "exitReason", "exit", "durationMs", "numTurns", "record",
             "resumed", "lastMessage", "status", "failed", "failTail",
             "gateDigest", "scope", "head", "conclusion", "decision", "word",
             "subject", "options")
    _given = dict((k, "v-%s" % k) for k in _keys)
    _kept = M.normalise_details(_given) or {}
    check("ev1 every event key survives `normalise_details` with its value - "
          "an unlisted one is dropped without a word: missing %r"
          % (sorted(k for k in _keys if _kept.get(k) != _given[k]),),
          _kept == _given)
    _money = M.normalise_details({"costUsd": 1.25, "budgetUsd": 6}) or {}
    check("ev2 cost and budget stay numbers: %r" % (_money,),
          _money == {"costUsd": 1.25, "budgetUsd": 6})
    _long = ("opening words " + "p" * 900 + "\nFAIL tests/test_store.py\n"
             + "q" * 900 + " closing words")
    for _key in ("lastMessage", "failTail"):
        _cut = (M.normalise_details({_key: _long}) or {}).get(_key) or ""
        check("ev3 an over-long %s becomes an excerpt that keeps its marker, "
              "its two ends and the failure line from the dropped middle, within "
              "`_excerpt.MAX_CHARS`: %d %r" % (_key, len(_cut), _cut),
              _excerpt.is_excerpt(_cut) and _cut.startswith("opening words")
              and _cut.endswith("closing words")
              and "FAIL tests/test_store.py" in _cut
              and len(_cut) <= _excerpt.MAX_CHARS)
        _mid = "m" * (M.MAX_VALUE_CHARS * 2)
        _same = (M.normalise_details({_key: _mid}) or {}).get(_key)
        check("ev4 SECOND DIRECTION: a %s longer than a value's clip and short "
              "enough to need no elision is kept whole: %d"
              % (_key, len(_same or "")), _same == _mid)
        _once = (M.normalise_details({_key: _cut}) or {}).get(_key)
        check("ev5 a %s that is already an excerpt is not cut a second time"
              % (_key,), _once == _cut)
        _wordy = _excerpt.excerpt(_long) + " r" * _excerpt.MAX_CHARS
        _bound = (M.normalise_details({_key: _wordy}) or {}).get(_key) or ""
        check("ev6 a %s carrying a marker and still past the bound is bounded "
              "anyway: %d" % (_key, len(_bound)),
              0 < len(_bound) <= _excerpt.MAX_CHARS)
    _names = ["tests/test_%02d.py" % i for i in range(20)]
    _failed = (M.normalise_details({"failed": _names}) or {}).get("failed") or ""
    check("ev7 `failed` is joined, not spelled as a list, and clipped to a "
          "value's length with the cut named: %r" % (_failed,),
          _failed.startswith("tests/test_00.py, tests/test_01.py")
          and len(_failed) == M.MAX_VALUE_CHARS
          and _failed.endswith(M.VALUE_TRUNCATED))
    # Every non-ASCII character is spelled as a six-byte escape, so two full
    # excerpts of them pass the block's cap by themselves.
    _word = "\u0161" * 500
    _wide = "%s\nerror %s\n%s" % (_word, _word, _word)
    _full = M.normalise_details({"taskId": "P1.1", "costUsd": 0.5,
                                 "conclusion": "failed", "lastMessage": _wide,
                                 "failTail": _wide}) or {}
    check("ev8 when the quoted outputs are what breaks the block's cap, they go "
          "and the facts stay, flagged `truncated` and still under the cap: %r"
          % (sorted(_full),),
          _full == {"taskId": "P1.1", "costUsd": 0.5, "conclusion": "failed",
                    "truncated": True}
          and len(M.canonical(_full)) <= M.MAX_DETAILS_BYTES)
    check("ev9 the event actions, spelled",
          getattr(M, "EVENT_ACTIONS", None) == ("session.ran", "full.run",
                                                "phase.ci", "drive.stop",
                                                "drive.answer", "base.run",
                                                "plan.trailSince"))
    _tmp = tempfile.mkdtemp()
    try:
        _cfg = {"journal": {"dir": "j"}}
        _env = {"CLAUDE_CODE_SESSION_ID": "ev-session"}
        _path, _why = _pinned_env(_env, lambda: M.append_event(
            _tmp, M.SESSION_RAN_ACTION, {"phaseId": "P1", "taskId": "P1.1"},
            {"costUsd": 0.5, "lastMessage": _long, "taskId": "other",
             "neverKept": 1}, config=_cfg))
        _rows = M.read_file(_path)[0] if _path else []
        _row = _rows[-1] if _rows else {}
        _det = _row.get("details") or {}
        check("ev10 `append_event` writes one chained row carrying the ids (which "
              "win over the same key in details), the bounded details and the "
              "writing session: %r %r" % (_why, sorted(_det)),
              _why is None and len(_rows) == 1
              and _row.get("action") == "session.ran"
              and _row.get("target") == "P1.1"
              and _row.get("summary") == "session.ran P1 P1.1"
              and _row["actor"].get("sessionId") == "ev-session"
              and _row["actor"].get("via") == "event"
              and sorted(_det) == ["costUsd", "lastMessage", "phaseId", "taskId"]
              and _det["taskId"] == "P1.1"
              and _excerpt.is_excerpt(_det["lastMessage"])
              and M.verify(_tmp, _cfg)["ok"])
        check("ev10b ...and with no author handed over, `actor.author` is null "
              "rather than a name this module found for itself: %r"
              % (_row.get("actor"),),
              "author" in _row.get("actor", {})
              and _row["actor"]["author"] is None)
        _apath, _awhy = _pinned_env(_env, lambda: M.append_event(
            _tmp, M.SESSION_RAN_ACTION, {"taskId": "P1.2"}, {"costUsd": 0.25},
            config=_cfg, author="ev-author@example.test"))
        _arow = (M.read_file(_apath)[0] or [{}])[-1] if _apath else {}
        check("ev10c the author a caller resolved is the row's `actor.author`: "
              "%r %r" % (_awhy, _arow.get("actor")),
              _awhy is None and (_arow.get("actor") or {}).get("author")
              == "ev-author@example.test")
        _bad = M.append_event(_tmp, "session.run", {}, {}, config=_cfg)
        check("ev11 an action outside the vocabulary is refused with its reason "
              "and writes nothing: %r" % (_bad,),
              _bad[0] is False and "session.run" in str(_bad[1])
              and len(M.read_all(_tmp, _cfg)) == 2)
        _odd = M.append_event(_tmp, M.DRIVE_STOP_ACTION, None, "not a dict",
                              config=_cfg)
        check("ev12 ids or details that are not dicts are refused rather than "
              "raised or written empty: %r" % (_odd,),
              _odd[0] is False and bool(_odd[1]))
    finally:
        _harness.remove_tree(_tmp)

    def _agent(env, agent):
        return _pinned_env(env, lambda: M._normalise(
            {"action": "manifest.edit", "target": "",
             "actor": {"sessionId": "payload", "via": "hook",
                       "agent": agent}}))["actor"]

    for _role in M.WRITER_ROLES:
        _word = "%s-session" % _role
        _a = _agent({M.WRITER_SESSION_ENV: _role,
                     "CLAUDE_CODE_SESSION_ID": "s"}, _word)
        check("ev13 a runner-started %s session's row carries the role-session "
              "word the hook handed over, and the process's role beside it: %r"
              % (_role, _a),
              _a.get("agent") == _word and _a.get("role") == _role)
    _a = _agent({M.WRITER_SESSION_ENV: "writer"}, "main")
    check("ev14 this module no longer rewrites `main` in a writer session - it "
          "keeps what the hook wrote: %r" % (_a,), _a.get("agent") == "main")
    _sub = _agent({M.WRITER_SESSION_ENV: "writer"}, "a6773d750dcfc821b")
    _own = _agent({"CLAUDE_CODE_SESSION_ID": "s"}, "main")
    check("ev15 SECOND DIRECTION: a real agent id inside a writer session is "
          "kept, and the orchestrator's own row still says `main`: %r %r"
          % (_sub.get("agent"), _own.get("agent")),
          _sub.get("agent") == "a6773d750dcfc821b"
          and _own.get("agent") == "main")
    _model_tokens_cases(check)
    _lint = unlisted_details_keys([(
        "fx/event.py",
        "J.append_event(p, 'x.y', {'taskId': 'T', 'neverIds': 1},\n"
        "               {'costUsd': 1, 'neverDetails': 2})\n")])
    check("ev16 the handover lint reads the builder's two dicts too: %r" % (_lint,),
          sorted(line.split()[-1] for line in _lint)
          == ["neverDetails", "neverIds"])
    _summary_cases(check)


def _model_tokens_cases(check):
    """`modelTokens`, the one nested details value: kept under the ledger's own
    token fields, every other nested key dropped, and bounded."""
    _full = {"in": 120, "out": 45, "cacheW5m": 3000, "cacheW1h": 0,
             "cacheR": 98765}
    _given = {"claude-opus-5-5": dict(_full, neverNested=7,
                                      costUSD=1.5),
              "claude-haiku-5-5": {"in": 9, "out": 2, "cacheW5m": 0,
                                   "cacheW1h": 0, "cacheR": 11}}
    _kept = (M.normalise_details({"taskId": "P1.1", "modelTokens": _given})
             or {}).get("modelTokens")
    check("tk1 `modelTokens` survives `normalise_details` with every model's "
          "token counts, and a nested key it does not know is dropped: %r"
          % (_kept,),
          _kept == {"claude-opus-5-5": _full,
                    "claude-haiku-5-5": _given["claude-haiku-5-5"]})
    _odd = (M.normalise_details({"modelTokens": {
        "m-a": {"in": -1, "out": True, "cacheR": "12", "cacheW5m": 4},
        "m-b": "not a block", "m-c": {"neverNested": 3}}}) or {})
    check("tk2 a negative, boolean or text count is no count, and a model left "
          "with none is dropped - one with nothing at all leaves no key: %r"
          % (_odd,), _odd == {"modelTokens": {"m-a": {"cacheW5m": 4}}})
    _many = dict(("m-%03d" % i, {"in": i}) for i in range(M._MAX_TOKEN_MODELS + 5))
    _cut = (M.normalise_details({"modelTokens": _many}) or {}).get(
        "modelTokens") or {}
    check("tk3 the models one row names are bounded, taking them in name order: "
          "%d %r" % (len(_cut), sorted(_cut)[-1:]),
          len(_cut) == M._MAX_TOKEN_MODELS
          and sorted(_cut) == sorted(_many)[:M._MAX_TOKEN_MODELS])


def _summary_cases(check):
    """The summary's words, the longer `basis`, and the redaction ordering."""
    _tmp = tempfile.mkdtemp()
    try:
        _cfg = {"journal": {"dir": "j"}}
        _undoc = "".join(("secret", "Key"))
        _path, _why = _pinned_env({"CLAUDE_CODE_SESSION_ID": "ev-session"},
                                  lambda: M.append_event(
            _tmp, M.SESSION_RAN_ACTION,
            {"runId": "r9", "taskId": "P1.1", _undoc: "zzz"}, {"costUsd": 1},
            config=_cfg))
        _row = (M.read_file(_path)[0] or [{}])[-1] if _path else {}
        check("ev17 an id key `append_event` does not document reaches neither "
              "the summary nor the row, and the documented ones read in the "
              "order phase, task, run: %r %r" % (_why, _row.get("summary")),
              _why is None and "zzz" not in M.canonical(_row)
              and _row.get("summary") == "session.ran P1.1 r9")
    finally:
        _harness.remove_tree(_tmp)

    # THE DRIVE'S OWN UNREPORTED BASIS, spelled as `drive-phase` spells it.
    _basis = ("the run list of ci.yml on audit/p1-demo could not be read when "
              "the sign-off commit read it (gh exited 1: HTTP 502 from the "
              "server, try again later), so whether CI reported on %s is not "
              "known" % ("a" * 40,))
    _kept = (M.normalise_details({"basis": _basis}) or {}).get("basis")
    check("ev18 a `phase.ci` basis as long as the drive's run-list sentence "
          "survives whole - %d chars over a value's bound of %d: %r"
          % (len(_basis), M.MAX_VALUE_CHARS, _kept),
          len(_basis) > M.MAX_VALUE_CHARS and _kept == _basis)
    _huge = (M.normalise_details({"basis": "b" * 5000}) or {}).get("basis")
    _other = (M.normalise_details({"reason": "r" * 500}) or {}).get("reason")
    # THE OTHER DIRECTION: the larger bound is one key's, and it is still a bound.
    check("ev19 ALLOW: the larger bound is `basis`' alone - a basis past it is "
          "cut and says so, and any other key is held to a value's: %d %d"
          % (len(_huge), len(_other)),
          len(_huge) == _excerpt.MAX_CHARS
          and _huge.endswith(M.VALUE_TRUNCATED)
          and len(_other) == M.MAX_VALUE_CHARS)
    _reporting_read_cases(check)
    _redact_across_clip_cases(check)


def _reporting_read_cases(check):
    """`read_all_reporting`: the rows `read_all` has, plus what it could not read."""
    _tmp = tempfile.mkdtemp()
    try:
        _cfg = {"journal": {"dir": "j"}}
        _none = M.read_all_reporting(_tmp, _cfg)
        _path, _why = _pinned_env({"CLAUDE_CODE_SESSION_ID": "rr-session"},
                                  lambda: M.append_event(
            _tmp, M.SESSION_RAN_ACTION, {"taskId": "P1.1"}, {"costUsd": 1},
            config=_cfg))
        _clean = M.read_all_reporting(_tmp, _cfg)
        _bad = "2026-12.unreadable.jsonl"
        os.makedirs(os.path.join(_tmp, "j", _bad))
        _rows, _problems = M.read_all_reporting(_tmp, _cfg)
        check("rr1 a journal that is not there yet is empty and no problem; a "
              "readable one reports none; a file `open` refuses is named, with "
              "the rows of the others kept and `read_all` unchanged: %r %r %r"
              % (_none, len(_clean[0]), _problems),
              _none == ([], []) and _why is None and len(_clean[0]) == 1
              and _clean[1] == [] and len(_rows) == 1
              and len(_problems) == 1 and _bad in _problems[0]
              and os.path.join(_tmp, "j") not in _problems[0]
              and M.read_all(_tmp, _cfg) == _rows)
    finally:
        _harness.remove_tree(_tmp)


def _redact_across_clip_cases(check):
    """A home path split by a cut leaves no part of the user segment behind.

    Built so the cut lands INSIDE the path: a quoted output's tail starts a few
    characters into it, and a `failed` list's clip falls within it. Redacting
    after the cut would see only the tail of the path, which no longer looks like
    one, and the user segment would survive into the committed row."""
    _user = "".join(("qxz", "jvk", "wmpl"))
    _parts = [_user[i:i + 3] for i in range(len(_user) - 2)]
    _home = "/Users/%s/work/shop/src/a.py" % (_user,)
    _total = 900

    def _across(off):
        start = _total - _excerpt.TAIL_CHARS - off
        text = "h" * start + " " + _home + " "
        return text + "t" * (_total - len(text))

    def _leaks(value):
        return [part for part in _parts if part in str(value)]

    _proj = tempfile.mkdtemp()
    try:
        _kept = M.normalise_details({"lastMessage": _across(8),
                                     "failTail": _across(8)},
                                    project=_proj) or {}
        for _key in ("lastMessage", "failTail"):
            _got = _kept.get(_key, "")
            check("rc1 %s: a home path that straddles the start of the excerpt's "
                  "tail leaves no part of the user segment, and the row still "
                  "quotes the output (%d chars): %r"
                  % (_key, len(_got), _leaks(_got)),
                  _excerpt.is_excerpt(_got) and _leaks(_got) == []
                  and _got.endswith("t" * 50))
        _cut = M.MAX_VALUE_CHARS - len(M.VALUE_TRUNCATED)
        for _where in (4, 7, 9, 12):
            _pad = "p" * (_cut - 2 - _where)
            _failed = M.normalise_details({"failed": [_pad, _home]},
                                          project=_proj) or {}
            _got = _failed.get("failed", "")
            check("rc2 a failed list whose clip lands %d chars into a home path "
                  "leaves no part of the user segment, and is itself clipped: "
                  "%r" % (_where, _leaks(_got)),
                  _leaks(_got) == [] and _got.startswith(_pad)
                  and len(_got) <= M.MAX_VALUE_CHARS)
        _cut = _excerpt.MAX_CHARS - len(M.VALUE_TRUNCATED)
        for _where in (9, 12):
            _pad = "p" * (_cut - 1 - _where)
            _got = (M.normalise_details({"basis": "%s %s" % (_pad, _home)},
                                        project=_proj) or {}).get("basis", "")
            check("rc3 a basis whose clip lands %d chars into a home path leaves "
                  "no part of the user segment, and is itself clipped: %r"
                  % (_where, _leaks(_got)),
                  _leaks(_got) == [] and _got.startswith(_pad)
                  and len(_got) <= _excerpt.MAX_CHARS)
    finally:
        _harness.remove_tree(_proj)


def _details_key_cases(check):
    """The allow-list against every writer's handover - and the row it keeps."""
    _live = unlisted_details_keys()
    check("dk1 every literal key a writer under hooks/ or scripts/ hands to a "
          "journal `details` block is one DETAILS_KEYS holds - an unlisted key is "
          "dropped in silence, so the writer believes it recorded a field the "
          "trail never has: %r" % (_live,), _live == [])
    # A key this module has never listed, built rather than written: this file
    # holds the lint, and a literal here would be a key some later reader greps.
    _unlisted = "".join(("never", "Listed", "Key"))
    _planted = [
        ("fx/entry.py",
         "append(p, {'action': 'x.y', 'details': {'phaseId': 'P1', '%s': 1}})\n"
         % (_unlisted,)),
        ("fx/wrapper.py",
         "def _row(project, action, details):\n"
         "    return append(project, {'action': action, 'details': details})\n"
         "_row(p, 'x.y', {'taskId': 'T', '%s': 2})\n" % (_unlisted,)),
        ("fx/store.py",
         "row = {'action': 'x.y'}\n"
         "row['details'] = {'reason': 'r'}\n"
         "row['details']['%s'] = 3\n" % (_unlisted,)),
        ("fx/local.py",
         "def f(p):\n"
         "    details = {'phaseId': 'P1'}\n"
         "    details['%s'] = 4\n"
         "    return append(p, {'action': 'x.y', 'details': details})\n"
         % (_unlisted,)),
    ]
    _got = unlisted_details_keys(_planted)
    check("dk2 a planted unlisted key is named file:line in EVERY shape the lint "
          "reads - an entry literal, a same-module wrapper, a subscript store and "
          "a local `details` - once each: %r" % (_got,),
          _got == ["fx/entry.py:1 %s" % (_unlisted,),
                   "fx/local.py:3 %s" % (_unlisted,),
                   "fx/store.py:3 %s" % (_unlisted,),
                   "fx/wrapper.py:3 %s" % (_unlisted,)])
    # THE OTHER DIRECTION, and it is the one that looks vacuous: a lint that named
    # every key it read would pass dk2 for ever. The same shapes carrying only
    # listed keys - and a dict with a `details` but no `action`, which is not a row.
    _clean = [(label, text.replace(_unlisted, "commit"))
              for label, text in _planted]
    _clean.append(("fx/finding.py",
                   "x = {'details': {'%s': 1}, 'severity': 'low'}\n" % (_unlisted,)))
    _quiet = unlisted_details_keys(_clean)
    check("dk3 ALLOW: the same shapes carrying only listed keys are silent, and a "
          "dict with a `details` field but no `action` is not a trail row: %r"
          % (_quiet,), _quiet == [])

    # The row itself. A block whose keys are all listed normalises to exactly the
    # bytes it was handed; the new key changes no row that never carried it.
    _listed = {"phaseId": "P1", "branch": "audit/p1-demo"}
    _merged = dict(_listed, parent="main")
    check("dk4 ALLOW: a details block whose keys are all listed is kept byte for "
          "byte - the merge row's two old keys, and with `parent` beside them: "
          "%r / %r" % (M.normalise_details(_listed), M.normalise_details(_merged)),
          M.canonical(M.normalise_details(_listed)) == M.canonical(_listed)
          and M.canonical(M.normalise_details(_merged)) == M.canonical(_merged))
    _invented = M.normalise_details({"phaseId": "P1", _unlisted: "x"})
    check("dk5 ...and the allow-list is still an allow-list: a key it does not "
          "hold is dropped, so listing one key did not turn the filter off: %r"
          % (_invented,), _invented == {"phaseId": "P1"})
    # A module whose ONLY trail writer is `append_event`, handing it a local
    # `details`: the builder's arm did not mark the module as a writer, so the
    # local-details pass never ran and the unlisted key went unread.
    _only = [("fx/event_only.py",
              "def f(p):\n"
              "    details = {'costUsd': 1, '%s': 2}\n"
              "    return J.append_event(p, 'x.y', {'taskId': 'T'}, details)\n"
              % (_unlisted,))]
    _got = unlisted_details_keys(_only)
    check("dkw1 a module whose only trail writer is `append_event` has its local "
          "`details` read too: %r" % (_got,),
          _got == ["fx/event_only.py:2 %s" % (_unlisted,)])
    _got = unlisted_details_keys([(label, text.replace(_unlisted, "commit"))
                                  for label, text in _only])
    check("dkw2 ALLOW: the same module with only listed keys is silent - the "
          "mutation this is here for is a walk that reports every local dict: %r"
          % (_got,), _got == [])
    # THE LIVE WALK MUST HAVE READ SOMETHING, and says how much. A walk over no
    # files returns the same empty list a clean tree does.
    _srcs = live_details_sources()
    _labels = dict((label, len(details_handovers(ast.parse(text))))
                   for label, text in _srcs)
    check("dkw3 the live details walk read %d file(s) and %d handover(s), "
          "including a known writer module each of hooks/ and scripts/"
          % (len(_srcs), sum(_labels.values())),
          len(_srcs) > 0 and sum(_labels.values()) > 0
          and _labels.get("hooks/journal-writes.py", 0) > 0
          and _labels.get("scripts/governance/drive-phase.py", 0) > 0)
    _call_mark_round_trip(check)


def _call_mark_round_trip(check):
    """The journal-writes hook's two call marks, through a real append and
    read back off the disk: the reader that folds a hook row asks the row for
    them, so a mark the append drops turns every new row into one that records
    no start. A recorded start of None - the hook could not tie a start to its
    call - is kept as None, not dropped, so the row still says it was asked."""
    tmp = tempfile.mkdtemp(prefix="journal-call-marks-")
    try:
        proj = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(proj, "docs", "audit"))
        cfg = {"journal": {"enabled": True,
                           "dir": os.path.join(proj, "journal")}}
        change = [{"id": "P1.1", "field": "status", "from": "in_progress",
                   "to": "blocked"}]
        for began in ("2026-10-28T10:00:00Z", None):
            M.append(proj, {
                "action": "manifest.edit",
                "target": "docs/audit/audit-plan.json",
                "summary": "P1.1: status in_progress->blocked",
                "actor": {"sessionId": "s-marks", "via": "hook"},
                "details": {"changes": change, "callBegan": began,
                            "hookRun": "0123456789abcdef"}}, config=cfg)
        kept = [(r.get("details") or {}) for r in M.read_all(proj, config=cfg)]
        got = [(d.get("callBegan", "absent"), d.get("hookRun", "absent"))
               for d in kept]
        check("dk6 a row the hook marks keeps `callBegan` and `hookRun` through "
              "the append, read back from the file - a moment, and a start "
              "the hook could not tie to its call kept as None: %r" % (got,),
              got == [("2026-10-28T10:00:00Z", "0123456789abcdef"),
                      (None, "0123456789abcdef")])
    finally:
        _harness.remove_tree(tmp)


# --- ft: free text a caller hands over never carries a machine path ------------
def _journal_bytes(directory):
    """Every journal file under `directory` and its bytes, so "unchanged" is a
    comparison of the whole trail rather than of the one file a row was aimed at."""
    out = {}
    if not os.path.isdir(directory):
        return out
    for name in sorted(os.listdir(directory)):
        with open(os.path.join(directory, name), "rb") as fh:
            out[name] = fh.read()
    return out


def _written(project, entry, config):
    """The row `_append` wrote, or an empty dict when it refused - so a case
    whose row is lost fails its own assertion rather than raising out of the
    whole block and taking every later case with it."""
    try:
        return M._append(project, entry, config=config)[0]
    except ValueError:
        return {}


def _pii_tool():
    """`tools/check-committed-pii.py`, loaded by path: it is not on any import path."""
    import importlib.util
    path = os.path.join(_output.REPO_ROOT, "tools", "check-committed-pii.py")
    spec = importlib.util.spec_from_file_location("check_committed_pii_ft", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _free_text_cases(check):
    """A note, an outcome, a reason: text a verb takes from its caller and chains."""
    tmp = tempfile.mkdtemp(prefix="journal-free-text-")
    try:
        proj = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(proj, "docs", "audit"))
        jdir = os.path.join(proj, "journal")
        cfg = {"journal": {"enabled": True, "dir": jdir}}

        def entry(summary, reason=None):
            row = {"action": "task.note", "target": "", "summary": summary,
                   "actor": {"sessionId": "s-free", "via": "cli"}}
            if reason is not None:
                row["details"] = {"taskId": "P1.1", "reason": reason}
            return row

        # A row first, so "unchanged" compares a trail holding something.
        M.append(proj, entry("P1.1 started"), config=cfg)
        before = _journal_bytes(jdir)
        # Neutral, and built so this file never spells one whole.
        home = "/" + "/".join(("Users", "someone", "notes", "scratch.md"))
        said = "kept the probe at %s for later" % (home,)
        row1 = _written(proj, entry("P1.1 note", reason=said), cfg)
        check("ft1 a reason quoting a home-directory path is WRITTEN, with the "
              "path's token redacted in place - a writer never loses its own row "
              "over what a value holds, and the row never carries the path: %r"
              % (row1.get("details"),),
              (row1.get("details") or {}).get("reason")
              == "kept the probe at %s for later" % (M.OUTSIDE_TOKEN,)
              and "someone" not in M.canonical(row1)
              and _journal_bytes(jdir) != before)
        check_ft = getattr(M, "check_free_text", None)
        msg = (check_ft(proj, "--reason", said) if check_ft else None) or ""
        check("ft2 the CALLER's check names the field and the shape, says how to "
              "say it instead, and never echoes the value - a refusal that "
              "printed the path would publish it in whatever log caught it: %r"
              % (msg,),
              "--reason" in msg and "posix-home" in msg
              and "repo-relative" in msg and "<home>" in msg
              and "someone" not in msg and home not in msg)
        check("ft2b ALLOW twin: the same check answers None for prose that "
              "names no machine - the mutation this catches is a check that "
              "refuses every value",
              check_ft is not None
              and check_ft(proj, "--reason", "kept the probe in docs/x.md")
              is None)
        win = "C:\\" + "\\".join(("Users", "someone", "proj", "a.ts"))
        row3 = _written(proj, entry("saw %s fail" % (win,)), cfg)
        check("ft3 a Windows user directory in the SUMMARY is redacted the "
              "same way and the row still lands: %r" % (row3.get("summary"),),
              row3.get("summary") == "saw %s fail" % (M.OUTSIDE_TOKEN,)
              and "someone" not in M.canonical(row3))

        inside = os.path.join(proj, "docs", "audit", "notes.md")
        row = _written(proj, entry("P1.1 wrote %s" % (inside,),
                                   reason="see %s twice" % (inside,)), cfg)
        check("ft4 ALLOW: an absolute path INSIDE the repo is written as its "
              "repo-relative spelling, in the summary and in a details value, "
              "and the checkout's root appears nowhere in the row: %r / %r"
              % (row.get("summary"), row.get("details", {}).get("reason")),
              row.get("summary") == "P1.1 wrote docs/audit/notes.md"
              and row["details"]["reason"] == "see docs/audit/notes.md twice"
              and proj not in M.canonical(row)
              and os.path.realpath(proj) not in M.canonical(row))

        prose = ("the Users list and the home page both moved; see "
                 "src/users/home.ts and docs/home/readme.md")
        row2 = _written(proj, entry(prose, reason=prose), cfg)
        check("ft5 ALLOW: prose using 'home' and 'Users' as words, and "
              "repo-relative paths that merely resemble a home directory, is "
              "written byte for byte - the mutation this catches is a check that "
              "refuses every row mentioning either word: %r"
              % (row2.get("summary"),),
              row2.get("summary") == prose
              and row2["details"]["reason"] == prose)

        # The root reached through something that is not a path of its own: a
        # search path joins it to a directory outside the repo, so no token
        # resolves inside and the root is still spelled out.
        joined = "PATH=/opt/bin:%s/bin" % (proj,)
        row6 = _written(proj, entry("ran with %s" % (joined,)), cfg)
        msg_r = (check_ft(proj, "--reason", joined) if check_ft else None) or ""
        check("ft6 the checkout's absolute root, where no token can be rewritten "
              "to repo-relative, is redacted out of the row that lands, and the "
              "caller's check refuses it without echoing it: %r / %r"
              % (row6.get("summary"), msg_r),
              bool(row6) and proj not in M.canonical(row6)
              and os.path.realpath(proj) not in M.canonical(row6)
              and M.OUTSIDE_TOKEN in row6.get("summary", "")
              and proj not in msg_r
              and (os.name == "nt" or "checkout-root" in msg_r))

        # A scoped commit's withdrawal quotes git's own refusal, and from a
        # linked worktree that names the MAIN checkout's `.git` - outside this
        # tree, and here under a home directory. Program output: redacted.
        git_dir = "/" + "/".join(("Users", "someone", "main", ".git",
                                  "worktrees", "x", "index.lock"))
        refusal = "fatal: Unable to create '%s': File exists." % (git_dir,)
        row8 = _written(proj, {
            "action": "commit.withdrawn", "target": "P1.1",
            "summary": "the commit was not made: %s" % (refusal,),
            "details": {"taskId": "P1.1", "reason": refusal},
            "actor": {"sessionId": "s-free", "via": "cli"}}, cfg)
        check("ft8 a withdrawal reason quoting an outside .git path is WRITTEN "
              "tokenised, in the summary and in details.reason: %r"
              % ((row8.get("details") or {}).get("reason"),),
              (row8.get("details") or {}).get("reason")
              == "fatal: Unable to create '%s': File exists." % (M.OUTSIDE_TOKEN,)
              and "someone" not in M.canonical(row8)
              and ".git/worktrees" not in M.canonical(row8))

        # A checkout rooted at a SHORT path - a container's /src - must not
        # turn every relative path or URL holding that segment into its root.
        short = ("/src",)
        rel_url = "touched lib/src/foo.ts, see https://example.com/src/x"
        redact = getattr(M, "redacted_free_text", None)
        check("ft9 ALLOW: under a short checkout root, a relative path and a URL "
              "carrying the same segment are neither refused nor rewritten: %r"
              % ((M.machine_path_shape(rel_url, short),
                  redact(None, rel_url, short) if redact else None),),
              M.machine_path_shape(rel_url, short) is None
              and check_ft is not None
              and check_ft(None, "--text", rel_url, short) is None
              and redact is not None and redact(None, rel_url, short) == rel_url)
        check("ft9b ...and the root itself, at a token start, is still the "
              "checkout's root - the twin a check that never fires would pass",
              M.machine_path_shape("ran /src/foo.ts", short) == "checkout-root"
              and M.machine_path_shape("X=/src", short) == "checkout-root")

        # A relative `home/<x>` at a token start: a repository may hold a
        # `home/` directory, so the WRITER takes it; the committed-bytes
        # detector still reads it, because a human reviews what that flags.
        rel_home = "/".join(("home", "someone", "notes.md"))
        detector = dict((r[0], r[1]) for r in
                        M.MACHINE_PATH_SHAPES)["posix-home"]
        check("ft10 a relative home/<x> is flagged by the detector's pattern and "
              "NOT refused by the writer's check; the absolute spelling is "
              "refused: %r" % (M.machine_path_shape(rel_home),),
              detector.search(rel_home) is not None
              and M.machine_path_shape(rel_home) is None
              and check_ft is not None
              and check_ft(None, "--text", rel_home) is None
              and M.machine_path_shape("/" + rel_home) == "posix-home")

        # A root holding a space is split in two by the token grammar, so no
        # single token carries it: the whole value falls to the constant.
        spaced = ("/srv/my repo",)
        check("ft12 a machine path no single token carries is still never "
              "written: the whole value becomes the outside token: %r"
              % ((redact(None, "ran /srv/my repo/x", spaced)
                  if redact else None),),
              redact is not None
              and redact(None, "ran /srv/my repo/x", spaced) == M.OUTSIDE_TOKEN
              and redact(None, "ran /srv/other/x", spaced)
              == "ran /srv/other/x")

        why = getattr(M, "append_why", None)
        off = {"journal": {"enabled": False, "dir": jdir}}
        got_off = why(proj, entry("P1.1 x"), config=off) if why else None
        got_on = why(proj, entry("P1.1 y"), config=cfg) if why else None
        check("ft11 an append that still fails says WHY, and one that lands "
              "says nothing: %r / %r" % (got_off, got_on),
              got_off is not None and got_off[0] is False
              and "disabled" in (got_off[1] or "")
              and got_on is not None and bool(got_on[0]) and got_on[1] is None)

        # The ROW tuples are compared by identity, not the patterns: `re`
        # caches compiled patterns by their text, so a detector that re-spelled
        # the same regex would hand back the very same pattern object and an
        # identity check on the pattern would pass over a copy.
        tool = _pii_tool()
        rows = dict((r[0], r) for r in tool.DETECTORS)
        shared = M.MACHINE_PATH_SHAPES
        check("ft7 the detector's rows for the writer's shapes ARE the writer's "
              "rows - one definition, two readers - and the patterns agree too: "
              "%r" % ([r[0] for r in shared],),
              [r[0] for r in shared]
              == ["posix-home", "windows-user-path", "session-slug",
                  "escaped-path", "tempdir-session", "unexpanded-home"]
              and all(rows.get(r[0]) is r for r in shared)
              and all(rows[r[0]][1].pattern == r[1].pattern for r in shared))
    finally:
        _harness.remove_tree(tmp)
    _shape_parity_cases(check)
    _scrub_cases(check)


def _shape_parity_cases(check):
    """Every shape the commit-time detector flags, judged by the writer too.

    Each sample is built so this file never spells one whole, and each has an
    allow twin a widened shape would wrongly catch."""
    tmp = tempfile.mkdtemp(prefix="journal-shape-parity-")
    try:
        proj = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(proj, "src", "real"))
        tool = _pii_tool()
        samples = (
            ("session-slug", "/x/" + "-".join(("", "Users", "someone",
                                               "Desktop", "x")) + "/s",
             "see docs/users-guide.md"),
            ("escaped-path", "%2F".join(("q=", "Users", "someone", "x")),
             "q=%2Fdocs%2Fx"),
            ("tempdir-session", "/".join(("", "private", "tmp", "claude-501",
                                          "probe")),
             "src/tmp/claude-7.ts"),
            ("unexpanded-home", "cwd=" + "~" + "/probe/notes.md",
             "costs ~5% more, see src/~/x"),
        )
        got = []
        for name, raw, allow in samples:
            said = "probe at %s here" % (raw,)
            red = M.redacted_free_text(proj, said)
            msg = M.check_free_text(proj, "--text", said) or ""
            got.append((name, M.machine_path_shape(said), name in msg,
                        raw not in red and M.OUTSIDE_TOKEN in red
                        and M.machine_path_shape(red) is None,
                        M.machine_path_shape(allow),
                        M.redacted_free_text(proj, allow) == allow))
        check("sp1 each detector shape is named by the writer, refused at the "
              "caller's door by that name, and redacted out of a plugin value: %r"
              % (got,),
              all(g[1] == g[0] and g[2] and g[3] for g in got))
        check("sp2 ALLOW twins: a kebab file name, an encoded repo path, a "
              "nested tmp directory and a tilde that is no home are neither "
              "named nor rewritten - the mutation this catches is a shape "
              "widened past its detector: %r" % (got,),
              all(g[4] is None and g[5] for g in got))

        slug = "-".join(("", "Users", "someone", "Desktop", "x"))
        placed = ("dir %s here" % (slug,),
                  "/".join(("~", ".claude", "projects", slug, "s.jsonl")),
                  "/".join(("", "private", "tmp", "claude-501", slug, "s")),
                  "/projects/" + "-".join(("", "home", "someone", "src")),
                  "/projects/" + "-".join(("", "private", "tmp", "probe")),
                  '"%s"' % (slug,),
                  "\\".join(("D:", "data", ".claude", "projects",
                              "C-" + slug)))
        got_slug = [(p, M.machine_path_shape(p)) for p in placed]
        check("sp7 a session slug is named by the writer at every placement a "
              "real one takes - a token start, the projects directory, a "
              "scratch tempdir, quoted, and the Windows drive spelling: %r"
              % (got_slug,),
              all(g[1] == "session-slug" for g in got_slug))
        kebab = ("the my-home-page component, the add-Users-list view and "
                 "go-home-now")
        check("sp8 ALLOW twin: kebab prose holding -home-<word> and "
              "-Users-<word> mid-word is neither named, refused nor "
              "rewritten - the mutation this catches is a slug shape with no "
              "token start: %r" % (M.machine_path_shape(kebab),),
              M.machine_path_shape(kebab) is None
              and M.check_free_text(proj, "--text", kebab) is None
              and M.redacted_free_text(proj, kebab) == kebab)
        # A WORD THAT STARTS A TOKEN AFTER WHITESPACE is the placement sp8
        # leaves open: an option name or a bare user name in prose, no second
        # segment and no separator beside it. Mixed with a kebab word, because
        # the redactor's fallback replaced such a whole sentence at once.
        # Each placement sp10 takes has its whitespace-led twin here: the same
        # lone segment inside a quoted value, after a key and `=`, inside
        # parentheses and on an indented line, but with a space before it -
        # plus a single-dash drive spelling and a markdown code span.
        lone_u = "-".join(("", "Users", "bob"))
        lone_h = "-".join(("", "home", "dir"))
        proses = (
            "fix the go-home-now button; rename " + lone_h
            + " option, abc " + lone_u + " here",
            '{"b":"see %s here"}' % (lone_u,),
            "set HOME = " + lone_h + " for it",
            "( see " + lone_u + " )",
            "first line\n  " + lone_h + " is an option",
            "the C" + lone_u + " page",
            "an option named `" + lone_h + "`",
        )
        got_prose = [(p, M.machine_path_shape(p),
                      M.check_free_text(proj, "--text", p),
                      M.redacted_free_text(proj, p) == p,
                      tool.scan_text("x.md", p, "plan")) for p in proses]
        check("sp9 ALLOW: prose naming a -home-<word> option and a -Users-<name> "
              "led by whitespace, at every placement sp10 convicts, is neither "
              "named, refused, rewritten nor flagged - the mutation this "
              "catches is a slug shape that takes the user segment alone "
              "wherever it stands: %r"
              % ([g for g in got_prose
                  if not (g[1] is None and g[2] is None and g[3]
                          and g[4] == [])],),
              all(g[1] is None and g[2] is None and g[3] and g[4] == []
                  for g in got_prose))
        lone = ("/projects/" + lone_u,
                "-".join(("", "home", "bob")) + "/s.jsonl",
                "\\".join(("D:", "p", "C-" + lone_u)),
                '{"b":"%s"}' % (lone_u,),
                "HOME=" + lone_u,
                "cwd (" + lone_u + ")",
                "first line\n" + lone_u + " here",
                "dir C-" + lone_u + " here",
                "path:" + lone_u)
        got_lone = [(p, M.machine_path_shape(p)) for p in lone]
        check("sp10 ...and the same lone user segment bounded by a separator, "
              "a quote, a key's `=`, a colon, a parenthesis, a line start or "
              "a drive letter IS a slug - the mutation this catches is a "
              "narrowing that demands a second segment or a separator: %r"
              % ([g for g in got_lone if g[1] != "session-slug"],),
              all(g[1] == "session-slug" for g in got_lone))
        tilde = "use " + "~" + "/.config"
        check("sp11 a home tilde in prose stays refused at the door, because "
              "the commit-time detector fails the build on it: %r"
              % (M.check_free_text(proj, "--text", tilde),),
              "unexpanded-home" in (M.check_free_text(proj, "--text", tilde)
                                    or ""))

        hosted = "file://localhost" + "/".join(("", "Users", "someone",
                                                "r.html"))
        said = "open %s now" % (hosted,)
        hits = [h[2] for h in tool.scan_text("x.md", said, "plan")]
        check("sp12 a file URL naming a host before a home directory is "
              "refused, redacted and flagged: %r"
              % ((M.check_free_text(proj, "--text", said),
                  M.redacted_free_text(proj, said), hits),),
              "posix-home" in (M.check_free_text(proj, "--text", said) or "")
              and M.redacted_free_text(proj, said)
              == "open %s now" % (M.OUTSIDE_TOKEN,)
              and "posix-home" in hits)
        web = "open https://localhost" + "/".join(("", "Users", "someone",
                                                   "r.html")) + " now"
        check("sp13 ALLOW twin: an https URL with the very same host and path "
              "is neither refused, rewritten nor flagged - the mutation this "
              "catches is a host start granted to every scheme: %r"
              % ((M.check_free_text(proj, "--text", web),
                  tool.scan_text("x.md", web, "plan")),),
              M.check_free_text(proj, "--text", web) is None
              and M.redacted_free_text(proj, web) == web
              and tool.scan_text("x.md", web, "plan") == [])

        url = "file://" + "/".join(("", "Users", "someone", "r.html"))
        said = "open %s now" % (url,)
        hits = [h[2] for h in tool.scan_text("x.md", said, "plan")]
        check("sp3 a file URL into a home directory is refused, redacted and "
              "flagged by the detector: %r"
              % ((M.check_free_text(proj, "--text", said),
                  M.redacted_free_text(proj, said), hits),),
              "posix-home" in (M.check_free_text(proj, "--text", said) or "")
              and M.redacted_free_text(proj, said)
              == "open %s now" % (M.OUTSIDE_TOKEN,)
              and "posix-home" in hits)
        web = "open https://example.com/Users/guide now"
        check("sp4 ALLOW twin: an https URL whose path merely holds the word is "
              "neither refused, rewritten nor flagged: %r"
              % ((M.check_free_text(proj, "--text", web),
                  tool.scan_text("x.md", web, "plan")),),
              M.check_free_text(proj, "--text", web) is None
              and M.redacted_free_text(proj, web) == web
              and tool.scan_text("x.md", web, "plan") == [])

        try:
            os.symlink("real", os.path.join(proj, "src", "link"))
            os.symlink(tmp, os.path.join(proj, "src", "out"))
        except (OSError, NotImplementedError, AttributeError) as exc:
            _harness.skip(check, "sp5", "os.symlink is refused here (%s: %s)"
                          % (type(exc).__name__, exc), True)
            return
        through = os.path.join(proj, "src", "link", "x.py")
        check("sp5 a path through a symlinked directory inside the repo keeps "
              "the spelling the writer used: %r"
              % (M.repo_relative_or_token(proj, through),),
              M.repo_relative_or_token(proj, through) == "src/link/x.py"
              and M.repo_relative_or_token(
                  proj, os.path.join(proj, "src", "real", "x.py"))
              == "src/real/x.py")
        check("sp6 ...and a link spelled under the root that resolves OUTSIDE it "
              "is still the outside token - inside or outside is the realpath's "
              "answer: %r"
              % (M.repo_relative_or_token(proj, os.path.join(proj, "src", "out",
                                                             "x")),),
              M.repo_relative_or_token(proj, os.path.join(proj, "src", "out",
                                                          "x"))
              == M.OUTSIDE_TOKEN)
    finally:
        _harness.remove_tree(tmp)


def _scrub_cases(check):
    """The save boundary scrubs every string of a row, not only the fields
    `_normalise` knew to redact."""
    tmp = tempfile.mkdtemp(prefix="journal-scrub-")
    try:
        proj = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(proj, ".claude"))
        home = "/".join(("", "Users", "someone", ".config", "tool"))
        said = "sandbox read %s and %s" % (home, os.path.join(proj, "src", "a.py"))
        path = M.append(proj, {"action": "probe " + said, "target": "P1.1",
                               "summary": "ok"})
        text = open(path, encoding="utf-8").read() if path else ""
        check("sc1 an `action` the plugin composed carries neither the home "
              "path nor the checkout root once stored: %r" % (text[:200],),
              bool(path) and "someone" not in text and proj not in text
              and "src/a.py" in text)
        clean = M.append(proj, {"action": "task.start", "target": "P1.1",
                                "summary": "plain words, docs/a.md"})
        rows, _t = M.read_file(clean)
        # ALLOW twin: a row naming no machine is stored as it was said, so a
        # scrub that rewrote everything fails here.
        check("sc2 a row without a machine path keeps its words: %r"
              % (rows[-1].get("summary"),),
              rows[-1]["action"] == "task.start"
              and rows[-1]["summary"] == "plain words, docs/a.md")
        outside = os.path.join(tmp, "elsewhere", "t.txt")
        again = M.append(proj, {"action": "x", "target": outside})
        last, _t = M.read_file(again)
        check("sc3 an outside-repo target stays as given, because it is a "
              "drift-map key: %r" % (last[-1]["target"],),
              last[-1]["target"] == outside)
    finally:
        _harness.remove_tree(tmp)


def _moment_order_cases(check):
    """Every place the trail orders rows by `ts` orders them by the MOMENT the
    stamp names. Each fixture puts an offset or a fractional stamp where its
    text and its moment disagree: 10:30+02:00 is 08:30Z, an hour BEFORE a
    09:30Z row whose text sorts first."""
    early = "2026-03-01T10:30:00+02:00"
    late = "2026-03-01T09:30:00Z"
    root = _harness.fixture_root("journal-moment-order-")
    try:
        M.append(root, {"action": "x.early", "actor": "p", "ts": early,
                        "target": "a"})
        M.append(root, {"action": "x.late", "actor": "p", "ts": late,
                        "target": "a"})
        got = [r.get("action") for r in M.read_all(root)]
        check("jmo1 read_all hands rows back oldest MOMENT first - the offset "
              "row was written first and IS first, though its text sorts "
              "after: %r" % (got,),
              got == ["x.early", "x.late"])
    finally:
        _harness.remove_tree(root)

    _order = [r["side"] for r in M._merge_tails([{"ts": early, "side": "ours"}],
                                                [{"ts": late, "side": "theirs"}])]
    check("jmo2 the merge interleave takes the EARLIER moment first, not the "
          "smaller spelling: %r" % (_order,),
          _order == ["ours", "theirs"])
    _order = [r["side"] for r in M._merge_tails(
        [{"ts": "2026-03-01T09:30:00.500Z", "side": "ours"}],
        [{"ts": late, "side": "theirs"}])]
    check("jmo3 ...and half a second into 09:30:00 comes after 09:30:00 sharp, "
          "though '.' sorts before 'Z': %r" % (_order,),
          _order == ["theirs", "ours"])

    _cands = [("one.jsonl", 0, {"ts": early, "stateHash": "sha-early"}),
              ("two.jsonl", 0, {"ts": late, "stateHash": "sha-late"})]
    _top = M.newest_anchor(_cands)
    check("jmo4 the anchor for a target is its newest row by MOMENT, so the "
          "file is compared with the hash written LAST: %r" % (_top,),
          _top[1] == "sha-late" and _top[0] == late)

    _counts = {"shared": 1, "oursOnly": 1, "theirsOnly": 1,
               "oursDigest": "d1", "theirsDigest": "d2"}
    # Far enough ahead that both beat the clock: 2999-01-01T01:00+05:00 is
    # 2998-12-31T20:00Z, an hour BEFORE the Z row whose text sorts first.
    _marker = M._merge_marker(
        [{"ts": "2999-01-01T01:00:00+05:00", "action": "a"},
         {"ts": "2998-12-31T21:00:00Z", "action": "b"}], "f.jsonl", None,
        _counts)
    check("jmo5 a merge marker lands at the LATEST moment of the rows it "
          "describes, never at the greatest spelling, which here is an hour "
          "earlier: %r" % (_marker.get("ts"),),
          _marker.get("ts") == "2998-12-31T21:00:00Z")
    _now_marker = M._merge_marker([{"ts": late, "action": "a"}], "f.jsonl",
                                  None, _counts)
    check("jmo6 SECOND DIRECTION: rows all in the past leave the marker at NOW, "
          "not at the newest row: %r" % (_now_marker.get("ts"),),
          _now_marker.get("ts") != late
          and str(_now_marker.get("ts")).endswith("Z"))


def _said(ts, writer, word, key="T1"):
    """A row as `read_all` hands it back: its moment, and the file it came
    from in `_file`."""
    return {"ts": ts, "_file": "2026-10.%s.jsonl" % (writer,), "word": word,
            "key": key}


def _words_of(row):
    return [(row["key"], row["word"])]


def _last_word_cases(check):
    """`last_words` answers what the trail last said about each key, and says
    when it cannot: two writers' rows sharing one second carry no order
    between them, so each writer's last word there is a possible last word.
    One writer's rows are in the order it appended them."""
    moment, later = "2026-10-30T19:07:52Z", "2026-10-30T19:07:53Z"
    # Both arrangements read_all could produce for a cross-file tie: which
    # file sorts first must not decide it.
    for label, rows in (
            ("a", [_said(moment, "a", "reopen"), _said(moment, "b", "confirm")]),
            ("b", [_said(moment, "a", "confirm"), _said(moment, "b", "reopen")])):
        got = M.last_words(rows, _words_of)
        check("lw1%s two writers speaking of one key in the same second leave "
              "BOTH words as possible last words, whichever file sorts "
              "first: %r" % (label, got),
              got == {"T1": set(["reopen", "confirm"])})
    got = M.last_words([_said(moment, "a", "reopen"),
                        _said(moment, "a", "confirm")], _words_of)
    check("lw2 one writer's same-second rows are in append order: its last "
          "row is the one last word: %r" % (got,),
          got == {"T1": set(["confirm"])})
    got = M.last_words([_said(moment, "b", "confirm"),
                        _said(later, "a", "reopen")], _words_of)
    check("lw3 a later second wins outright, whatever the files are "
          "called: %r" % (got,), got == {"T1": set(["reopen"])})
    got = M.last_words([_said(moment, "a", "reopen"),
                        _said(moment, "b", "confirm"),
                        _said(later, "b", "confirm")], _words_of)
    check("lw4 an ambiguous second is settled by a later one that speaks of "
          "the key: %r" % (got,), got == {"T1": set(["confirm"])})
    got = M.last_words([_said(moment, "a", "reopen"),
                        _said(moment, "b", "confirm"),
                        _said(later, "b", "confirm", key="T2")], _words_of)
    check("lw5 ...and NOT by a later second that speaks only of another "
          "key: %r" % (got,),
          got == {"T1": set(["reopen", "confirm"]), "T2": set(["confirm"])})
    got = M.last_words([_said(moment, "a", "w", key="T1"),
                        _said(moment, "b", "w", key="T2")], _words_of)
    check("lw6 a key one writer alone spoke of in a shared second has one "
          "last word - the tie is per key, not per second: %r" % (got,),
          got == {"T1": set(["w"]), "T2": set(["w"])})
    check("lw7 a row that says nothing contributes nothing: %r"
          % (M.last_words([_said(moment, "a", "w")], lambda row: []),),
          M.last_words([_said(moment, "a", "w")], lambda row: []) == {})
    # The same tie off disk, through read_all: the file names are chosen so
    # the second writer's rows sort FIRST in one fixture and last in the other.
    for label, names in (("a", ("a-second", "b-first")),
                         ("b", ("b-second", "a-first"))):
        root = _harness.fixture_root("journal-last-word-")
        try:
            M.append(root, {"action": "x.said", "ts": moment, "target": "T1",
                            "actor": {"sessionId": names[1]},
                            "summary": "confirm"})
            M.append(root, {"action": "x.said", "ts": moment, "target": "T1",
                            "actor": {"sessionId": names[0]},
                            "summary": "reopen"})
            rows = M.read_all(root)
            files = sorted(set(r.get("_file") for r in rows))
            got = M.last_words(rows, lambda row: [
                (row.get("target"), row.get("summary"))])
        finally:
            _harness.remove_tree(root)
        check("lw8%s off disk, two writers' files holding one second each: "
              "both words stand, and the rows came from two files %r: %r"
              % (label, files, got),
              len(files) == 2 and got == {"T1": set(["reopen", "confirm"])})


def _verb_row_default_cases(check):
    """Under the default configuration the per-call recorder is off and the
    plugin's own verbs still write their rows: a task commit's row is appended,
    the chain verifies, and the commit carrying its `Audit-Row` trailer is
    found by the reader the drive asks."""
    import _invariants
    root = _harness.fixture_root("journal-verb-default-")
    try:
        cfg = M.load_config(root)
        per_call = M._config_mod().journal_records_calls(cfg)
        nonce = "vr-nonce-0001"
        landed = M.append_from_cli(root, {
            "action": "audit.task.committed", "target": "P1.1",
            "actor": {"sessionId": "vr-sess", "via": "commit-task-work"},
            "summary": "P1.1's work was committed",
            "details": {_invariants.NONCE_KEY: nonce, "taskId": "P1.1",
                        "phaseId": "P1"}})
        rows = M.read_all(root)
        res = M.verify(root)
        check("vr1 with no journal.enabled set the per-call recorder is off "
              "(%r) and a verb's own row is still written and verifies: %r"
              % (per_call, [r.get("action") for r in rows]),
              per_call is False and bool(landed)
              and [(r.get("details") or {}).get(_invariants.NONCE_KEY)
                   for r in rows] == [nonce]
              and res["ok"] and not res["findings"])
        git = ["git", "-c", "user.email=t@t.t", "-c", "user.name=t",
               "-c", "commit.gpgsign=false", "-C", root]
        _harness.git(None, "init", "-q", prefix=git)
        _harness.git(None, "add", "-A", prefix=git)
        _harness.git(None, "commit", "-qm",
                     "feat(P1.1): work\n\n%s: %s"
                     % (_invariants.ROW_TRAILER, nonce), prefix=git)
        found, why = _invariants.trailer_carriers(root, [nonce])
        carriers = (found or {}).get(nonce) or []
        check("vr2 ...and the commit carrying that row's trailer is found by "
              "the reader the drive asks, in its last paragraph: %r %s"
              % (carriers, why),
              len(carriers) == 1 and carriers[0]["inLast"]
              and carriers[0]["subject"] == "feat(P1.1): work")
    finally:
        _harness.remove_tree(root)


def _selftest():
    def body(check):
        _cases(check)
        _moment_order_cases(check)
        _last_word_cases(check)
        _verb_row_default_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__journal_io.py --selftest\n")
    raise SystemExit(2)
