#!/usr/bin/env python3
"""
The command around the config rules: read a file, print findings, pick an exit code.

The rules themselves are `_config_rules.py`, imported below. They used
to live in this file, and moving them was not tidying: three modules needed them
and reached this entry point through `_loader.load_script("validate-config.py")` —
`_panel_settings`, `_panel_state` and `audit-doctor`,
three of the seventeen edges `_deps.KNOWN_LAYER_DEBT` recorded, and the
`_panel_settings` one was the deepest inversion in the table.

Output classes:
  FINDING  — the config is INVALID / would be misread (exit 1).
  WARNING  — tolerated but suspicious (unknown/typo'd keys); exit stays 0.

Usage:
  python3 validate-config.py <config-path>
  python3 validate-config.py <config-path> --set KEY=VALUE

`--set` is the one door a shell has to the config that the edit-tool guard does
not close: it writes ONE key of `SETTABLE_KEYS`, VALUE parsed as JSON, through
`_panel_write.write_config` - the panel's own writer, so the whole-config
validation, the atomic write and the `config.write` journal row are the same
ones the panel's Save produces. A config that does not exist yet is
created holding only that key. It is refused inside a runner-started writer or
reviewer session, whose model is the very party the config's budget and effort
bound, and refused for a key off the list, so it is a route and not a general
editor.

Exit codes: 0 = valid (warnings allowed) / written · 1 = findings / refused ·
2 = usage error or unreadable/unparseable file.

This module carries no inline `--selftest` any more; its cases live in
`tests/test_validate_config.py` — see `tests/_harness.py`.
The flag is still accepted and still exits 0, pointing there.
"""
import json
import os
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

import _config_rules  # noqa: E402  (the rules this command is a front end for)
import _journal_io     # noqa: E402  (WRITER_SESSION_ENV: the mark a runner session carries)
import _panel_write    # noqa: E402  (write_config: validate, write atomically, journal)

# ONE name, the same restraint `validate-manifest.py` takes: re-exporting the
# rules' key sets and sub-checkers here would put their whole surface back on an
# entry point, which is the shape the layer split was undoing.
# `tests/test_validate_config.py` cc3 fails if an alias creeps back.
validate_config = _config_rules.validate_config


# --- --set ----------------------------------------------------------------------
# What a command-line door may change: the two numbers a run's cost and thinking
# depth are bounded by. Every other key stays with the panel and the review of the
# diff, so growing this list is a decision to make in this tuple.
SETTABLE_KEYS = ("executor.writerBudgetUsd", "executor.writerEffort")


def set_request(arg, env):
    """`(key, value, problem)` for one `--set KEY=VALUE` argument, judged against
    `env` (the process environment, passed in so a case needs no patching).

    The session mark is judged FIRST and on its own: a writer or reviewer session
    is refused whatever it asks for, because naming a valid key must not change
    the answer. A blank mark is no mark, the rule `_journal_io` reads it by."""
    role = str(env.get(_journal_io.WRITER_SESSION_ENV) or "").strip()
    if role:
        return None, None, (
            "refused: this is a %s session (%s is set) - the budget and effort "
            "that bound a session are not for that session to change; set them "
            "from the main session" % (role, _journal_io.WRITER_SESSION_ENV))
    key, eq, raw = arg.partition("=")
    if not eq:
        return None, None, "--set takes KEY=VALUE, got %r" % (arg,)
    if key not in SETTABLE_KEYS:
        return None, None, ("refused: %r is not settable here; the keys are %s"
                            % (key, ", ".join(SETTABLE_KEYS)))
    try:
        return key, json.loads(raw), None
    except ValueError:
        return None, None, ("refused: the value %r is not JSON (a string needs "
                            "its quotes: --set %s='\"high\"')" % (raw, key))


def _with_key(key, value):
    """The change `write_config` applies under its lock: `key` set to `value`
    on a copy of the config it was handed, nothing else touched."""
    block, leaf = key.split(".")

    def mutate(cfg):
        current = cfg.get(block)
        if current is not None and not isinstance(current, dict):
            return cfg      # not ours to repair; the validator refuses it by name
        return dict(cfg, **{block: dict(current or {}, **{leaf: value})})
    return mutate


def _same_file(left, right):
    """True when both paths name one file, whatever spelling each arrived in.

    A string comparison reads a Windows 8.3 short-name directory (`RUNNER~1`)
    and its long form, or a symlinked directory and its target, as two files.
    `samefile` asks the filesystem when both exist; when one is absent there is
    nothing to ask, so the resolved, case-normalised spellings are compared."""
    if os.path.exists(left) and os.path.exists(right):
        return os.path.samefile(left, right)
    return (os.path.normcase(os.path.realpath(left))
            == os.path.normcase(os.path.realpath(right)))


def _shown(path):
    """`path` spelled the way the host spells paths, for a message only.

    `_panel_write._config_path` joins with `/`, so on Windows it prints a
    mixed-separator path; `normpath` is applied to what is printed, never to
    what is compared or written. An absent path stays absent."""
    return os.path.normpath(path) if path else path


def _set(path, arg):
    key, value, problem = set_request(arg, os.environ)
    if problem:
        sys.stderr.write("%s\n" % problem)
        return 1
    project = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    expected = _panel_write._config_path(project)
    if not _same_file(path, expected):
        sys.stderr.write("refused: --set writes <project>/.claude/audit.config.json, "
                         "and %s is not that file (%s)\n"
                         % (path, _shown(expected)))
        return 1
    # A project with no config yet is the case the budget refusal covers, so an
    # absent file is created holding only this key (`read_config` reads it as {}).
    res = _panel_write.write_config(project, mutate=_with_key(key, value),
                                    via="validate-config")
    for line in res.get("warnings") or []:
        print("WARNING: " + line)
    if not res.get("ok"):
        for line in res.get("findings") or []:
            print("FINDING: " + line)
        sys.stderr.write("refused: %s = %s was not written\n"
                         % (key, json.dumps(value)))
        return 1
    if res.get("unchanged"):
        print("OK: %s already %s; nothing written" % (key, json.dumps(value)))
        return 0
    if not res.get("journaled"):
        print("WARNING: written, but not journaled (%s)"
              % (res.get("journaledReason") or res.get("journaledWhy")))
    print("OK: %s = %s written to %s%s" % (
        key, json.dumps(value), _shown(res.get("path")),
        " (journaled)" if res.get("journaled") else ""))
    return 0


# --- cli ------------------------------------------------------------------------
def main(argv):
    if len(argv) == 3 and argv[1] == "--set":
        return _set(argv[0], argv[2])
    if len(argv) != 1:
        sys.stderr.write("usage: validate-config.py <config-path> "
                         "[--set KEY=VALUE]\n")
        return 2
    try:
        with open(argv[0], "r", encoding="utf-8") as fh:
            obj = json.load(fh)
    except Exception as exc:
        sys.stderr.write("ERROR: cannot read/parse %s: %s\n" % (argv[0], exc))
        return 2

    try:
        findings, warnings = validate_config(obj)
    except Exception as exc:  # defensive; validate_config should never raise
        print("FINDING: internal validator error: %s" % exc)
        return 1

    for line in warnings:
        print("WARNING: " + line)
    if findings:
        for line in findings:
            print("FINDING: " + line)
        print("\nINVALID: %d finding(s) in %s" % (len(findings), argv[0]))
        return 1
    print("OK: %s valid%s"
          % (argv[0], " (%d warning(s))" % len(warnings) if warnings else ""))
    return 0


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(main(sys.argv[1:]))
