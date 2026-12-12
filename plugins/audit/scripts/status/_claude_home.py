#!/usr/bin/env python3
"""
Claude Code's own records of what it installed, read in one place.

`installed_plugins.json` and `known_marketplaces.json` are files Claude Code
writes under its home directory and does not document, so every reader here is
FAIL-OPEN: a record that is missing, unreadable or shaped differently comes back
as `None` beside the sentence saying why, and each caller says that the basis is
an undocumented file wherever it prints a fact drawn from one.

WHY A MODULE OF ITS OWN. `/audit:version` read these files first, and it is an
entry point, which nothing below it may import. `/audit:doctor`'s `plugin files`
row needs the same records - which commit a marketplace install was made from,
and where the clone that holds it lives - so the readers moved down to a layer
both can reach, rather than a second reader being written beside the first.

`settings.json` is the other side of the same fact: Claude Code documents an
`autoUpdate` boolean on each `extraKnownMarketplaces.<name>` entry there, while
`known_marketplaces.json` is only the record it keeps. A marketplace's auto-update
state is read from both, never from the record alone, because a value the user
wrote in settings is absent from the record until Claude Code next writes it.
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

PLUGIN_NAME = "audit"
UNDOCUMENTED = "a file Claude Code writes and does not document"


# --- reading -------------------------------------------------------------------
def claude_home(env=None):
    """Claude Code's home: CLAUDE_CONFIG_DIR when set, else ~/.claude."""
    env = os.environ if env is None else env
    return env.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"),
                                                         ".claude")


def project_dir(env=None, cwd=None):
    """The project Claude Code is running for: CLAUDE_PROJECT_DIR, else the cwd."""
    env = os.environ if env is None else env
    return env.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()


def read_json(path):
    """(document, why) - the parsed file, or None and the reason it is absent."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), ""
    except OSError as exc:
        return None, "%s could not be read (%s)" % (path, exc.strerror or exc)
    except ValueError as exc:
        return None, "%s is not JSON (%s)" % (path, exc)


def installed_plugins(home):
    doc, why = read_json(os.path.join(home, "plugins", "installed_plugins.json"))
    plugins = doc.get("plugins") if isinstance(doc, dict) else None
    return (plugins if isinstance(plugins, dict) else None), why


def marketplace_of(plugin_root, home):
    """(name, basis) - the marketplace this copy was installed from, or None.

    Read off Claude Code's install record for this exact path, else off the
    cache path it installs into (`plugins/cache/<marketplace>/<plugin>/<ver>`).
    A copy run from a checkout matches neither, and that is said."""
    plugins, _why = installed_plugins(home)
    target = os.path.realpath(plugin_root)
    for key, entries in sorted((plugins or {}).items()):
        name, _at, market = key.partition("@")
        if name != PLUGIN_NAME or not market:
            continue
        for entry in entries if isinstance(entries, list) else []:
            path = entry.get("installPath") if isinstance(entry, dict) else None
            if path and os.path.realpath(path) == target:
                return market, "installed_plugins.json names this path"
    parts = os.path.realpath(plugin_root).split(os.sep)
    if "cache" in parts:
        i = len(parts) - 1 - parts[::-1].index("cache")
        if len(parts) > i + 2 and parts[i + 2] == PLUGIN_NAME:
            return parts[i + 1], "the cache path this copy sits in"
    return None, ("this copy runs from %s, not from an installed marketplace copy"
                  % (plugin_root,))


def settings_sources(home, project):
    """`[(scope, path)]` in the order Claude Code layers them, later overriding
    earlier: user (`<home>/settings.json`), project (`<project>/.claude/settings.json`),
    local (`<project>/.claude/settings.local.json`).

    A path that resolves to one already listed is dropped, because a project
    directory equal to the home would otherwise read the user file twice and report
    it as an override of itself."""
    wanted = [("user settings.json", os.path.join(home, "settings.json"))]
    if project:
        wanted += [("project settings.json",
                    os.path.join(project, ".claude", "settings.json")),
                   ("local settings.local.json",
                    os.path.join(project, ".claude", "settings.local.json"))]
    seen, out = set(), []
    for scope, path in wanted:
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            out.append((scope, path))
    return out


def settings_auto_update(home, project, name):
    """`(readings, notes)` - every `extraKnownMarketplaces.<name>.autoUpdate` the
    settings files declare, in precedence order (the last one wins), and what was
    seen but not usable.

    A file that does not exist is the ordinary case and says nothing. A file that
    exists but cannot be read or parsed, and an `autoUpdate` that is not a boolean,
    are NOT readings: each is returned as a note naming the file, so an unusable
    value never reads as `off` and never as an absence."""
    readings, notes = [], []
    for scope, path in settings_sources(home, project):
        if not os.path.isfile(path):
            continue
        doc, why = read_json(path)
        if doc is None:
            notes.append("%s was not used: %s" % (scope, why))
            continue
        markets = doc.get("extraKnownMarketplaces") if isinstance(doc, dict) else None
        entry = markets.get(name) if isinstance(markets, dict) else None
        if not isinstance(entry, dict) or "autoUpdate" not in entry:
            continue
        value = entry["autoUpdate"]
        if isinstance(value, bool):
            readings.append({"source": scope, "path": path, "value": value})
        else:
            notes.append("%s (%s) sets autoUpdate to %r, which is not a boolean, so "
                         "it was not used" % (scope, path, value))
    return readings, notes


def resolve_auto_update(record, readings):
    """`(value, source, note)` - the auto-update state and the file it came from.

    The settings files win over `known_marketplaces.json`: settings is where the
    user declares the value, and the record is what Claude Code last wrote down
    about it, so it can lag a settings edit. Among settings files the later one
    wins. This is this command's reading of the two, not a precedence Claude Code
    documents, and `note` says so when the two disagree. `value` is None with
    `source` None when nothing recorded a boolean."""
    record_value = record["value"] if isinstance(record["value"], bool) else None
    if readings:
        last = readings[-1]
        note = None
        if record_value is not None and record_value != last["value"]:
            note = ("known_marketplaces.json says %s, %s says %s; settings win "
                    "(this command's reading - Claude Code documents no order "
                    "between the two)" % ("on" if record_value else "off",
                                          last["source"],
                                          "on" if last["value"] else "off"))
        return last["value"], last["path"], note
    if record_value is not None:
        return record_value, record["path"], None
    return None, None, None


def marketplace_facts(home, name, project=None):
    """What the marketplace clone offers, when it was refreshed, and whether it
    auto-updates - or why that could not be read. `project` adds the project and
    local settings files to the user one when looking for `autoUpdate`."""
    doc, why = read_json(os.path.join(home, "plugins", "known_marketplaces.json"))
    entry = doc.get(name) if isinstance(doc, dict) else None
    if not isinstance(entry, dict):
        return {"name": name, "error": why or ("known_marketplaces.json has no %r"
                                               % (name,))}
    readings, notes = settings_auto_update(home, project, name)
    record_path = os.path.join(home, "plugins", "known_marketplaces.json")
    record = {"value": entry.get("autoUpdate"), "path": record_path}
    auto, source, disagree = resolve_auto_update(record, readings)
    recorded = ([{"source": "known_marketplaces.json", "path": record_path,
                  "value": record["value"]}]
                if isinstance(record["value"], bool) else [])
    out = {"name": name, "lastUpdated": entry.get("lastUpdated"),
           "autoUpdate": auto, "autoUpdateSource": source,
           "autoUpdateReadings": recorded + readings, "autoUpdateNotes": notes,
           "autoUpdateDisagreement": disagree,
           "autoUpdateSearched": [record_path] + [
               path for _scope, path in settings_sources(home, project)],
           "location": entry.get("installLocation"), "offered": None,
           "basis": "known_marketplaces.json, %s" % UNDOCUMENTED}
    clone, sub, cwhy = marketplace_source(home, name)
    if clone is not None:
        pj, _pwhy = read_json(os.path.join(clone, sub, ".claude-plugin",
                                           "plugin.json"))
        offered = (pj or {}).get("version") if isinstance(pj, dict) else None
        out["offered"] = offered if isinstance(offered, str) else None
    if out["offered"] is None:
        out["offeredWhy"] = cwhy or ("the clone at %s names no %r plugin with a "
                                     "version" % (clone, PLUGIN_NAME))
    return out


def installed_copies(home, name):
    """Every installed copy of this plugin from `name`, by scope and project."""
    plugins, why = installed_plugins(home)
    if plugins is None:
        return None, why
    rows = []
    for entry in plugins.get("%s@%s" % (PLUGIN_NAME, name)) or []:
        if isinstance(entry, dict):
            rows.append({"scope": entry.get("scope"),
                         "project": entry.get("projectPath"),
                         "version": entry.get("version"),
                         "installPath": entry.get("installPath")})
    return rows, ""


def same_dir(recorded, project):
    """Whether a record's `projectPath` is `project` itself, compared resolved."""
    if not isinstance(recorded, str) or not recorded or not project:
        return False
    return (os.path.normcase(os.path.realpath(recorded))
            == os.path.normcase(os.path.realpath(project)))


def _text(value):
    return value if isinstance(value, str) and value else None


def _records_at(plugins, target):
    """Every record of this plugin whose install path resolves to `target`."""
    found = []
    for key, entries in sorted(plugins.items()):
        name, _at, market = key.partition("@")
        if name != PLUGIN_NAME or not market:
            continue
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            path = entry.get("installPath")
            if path and os.path.realpath(path) == target:
                found.append({"marketplace": market, "installPath": path,
                              "version": entry.get("version"),
                              "gitCommitSha": _text(entry.get("gitCommitSha")),
                              "scope": entry.get("scope"),
                              "project": entry.get("projectPath"),
                              "lastUpdated": _text(entry.get("lastUpdated"))})
    return found


def _updated(record):
    # ISO 8601 text in one format, so text order is time order; a record with
    # none sorts before every record that has one.
    return record["lastUpdated"] or ""


def _own_record(records, project):
    """The record that is `project`'s own: its project-scope one, else its local
    one, else the user-scope one; None when every record is somebody else's."""
    tiers = ([r for r in records
              if r["scope"] == "project" and same_dir(r["project"], project)],
             [r for r in records
              if r["scope"] == "local" and same_dir(r["project"], project)],
             [r for r in records if r["scope"] == "user"])
    for tier in tiers:
        if tier:
            return max(tier, key=_updated)
    return None


def install_record(plugin_root, home, project=None):
    """`(record, why)` - Claude Code's install record for the copy at `plugin_root`,
    as `project` sees it.

    `record` is `{"marketplace", "installPath", "version", "gitCommitSha", "scope",
    "project", "lastUpdated", "rewrittenBy"}`, or None beside the reason.

    Several installs of one version share one cache directory, and their records
    need NOT name the same commit: each later install rewrites the directory. So
    the record is chosen by whose it is (`_own_record`), never by position, and
    `rewrittenBy` is the newest record on the path when the records disagree and
    the directory's content is therefore that one's rather than `record`'s - or
    when no record is `project`'s own, so the newest one is all there is. It is
    None otherwise. A caller comparing files compares with `rewrittenBy`'s commit
    when it is set."""
    plugins, why = installed_plugins(home)
    if plugins is None:
        return None, why or "installed_plugins.json holds no plugins map"
    records = _records_at(plugins, os.path.realpath(plugin_root))
    if not records:
        return None, ("installed_plugins.json records no install at %s"
                      % (plugin_root,))
    committed = [r for r in records if r["gitCommitSha"]]
    newest = max(committed, key=_updated) if committed else None
    own = _own_record(records, project)
    chosen = own or newest or records[0]
    rewritten = None
    if len(set(r["gitCommitSha"] for r in committed)) > 1:
        if own is None:
            rewritten = newest
        elif (newest["gitCommitSha"] != chosen["gitCommitSha"]
              and _updated(newest) > _updated(chosen)):
            rewritten = newest
    return dict(chosen, rewrittenBy=rewritten), ""


def marketplace_source(home, name):
    """`(clone, subdir, why)` - where marketplace `name`'s clone lives and which
    directory of it holds this plugin, off `known_marketplaces.json` and the
    clone's own `marketplace.json`. `clone` is None beside the reason."""
    doc, why = read_json(os.path.join(home, "plugins", "known_marketplaces.json"))
    entry = doc.get(name) if isinstance(doc, dict) else None
    location = entry.get("installLocation") if isinstance(entry, dict) else None
    if not isinstance(location, str) or not location:
        return None, None, why or ("known_marketplaces.json records no clone "
                                   "for %r" % (name,))
    catalog, cwhy = read_json(os.path.join(location, ".claude-plugin",
                                           "marketplace.json"))
    plugins = catalog.get("plugins") if isinstance(catalog, dict) else None
    for plugin in plugins if isinstance(plugins, list) else []:
        if isinstance(plugin, dict) and plugin.get("name") == PLUGIN_NAME:
            source = plugin.get("source")
            if not isinstance(source, str):
                return None, None, ("the clone at %s names %r from a source that "
                                    "is not a path inside it" % (location,
                                                                 PLUGIN_NAME))
            sub = os.path.normpath(source).replace(os.sep, "/")
            return location, ("" if sub == "." else sub), ""
    return None, None, cwhy or ("the clone at %s names no %r plugin"
                                % (location, PLUGIN_NAME))


# --- usage hint -----------------------------------------------------------------
# An older cached copy asked for a subcommand only a newer copy knows answers with
# argparse's bare "invalid choice", which carries no version and no way forward, and
# reads as "the helper does not exist". The hint below is appended to every usage
# error of a parser it is attached to: this copy's version and path, and the
# installed copy that applies to this project when that one is newer.
PROJECT_SCOPES = ("project", "local")


def _version_key(text):
    """A dotted version as a tuple of ints, or None when it is not one."""
    if not isinstance(text, str) or not text.strip():
        return None
    parts = text.strip().split(".")
    return tuple(int(p) for p in parts) if all(p.isdigit() for p in parts) else None


def _holds(root, path):
    """Whether `path` is `root` or sits inside it, compared resolved."""
    if not isinstance(root, str) or not root:
        return False
    root, path = os.path.realpath(root), os.path.realpath(path)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def applicable_copy(home, project):
    """`(copy, why)` - the installed copy Claude Code would load for `project`.

    A copy installed at project (or local) scope for this project is chosen before
    any user-scope copy, because that is the one the project's sessions load; a
    copy recorded for ANOTHER project never applies here. Within one scope the
    highest recorded version wins. `copy` carries `installed_copies()`'s fields plus
    `marketplace`; it is None beside the reason when nothing applies or the record
    could not be read."""
    plugins, why = installed_plugins(home)
    if plugins is None:
        return None, why or "installed_plugins.json holds no plugins map"
    markets = sorted(key.partition("@")[2] for key in plugins
                     if key.partition("@")[0] == PLUGIN_NAME and key.partition("@")[2])
    tiers = ([], [])
    for market in markets:
        rows, _why = installed_copies(home, market)
        for row in rows or []:
            row = dict(row, marketplace=market)
            if row["scope"] in PROJECT_SCOPES and _holds(row["project"], project):
                tiers[0].append(row)
            elif row["scope"] == "user":
                tiers[1].append(row)
    for tier in tiers:
        if tier:
            return max(tier, key=lambda r: _version_key(r["version"]) or ()), ""
    return None, "installed_plugins.json records no copy that applies to %s" % (
        project,)


def usage_hint(home, project, version, plugin_root):
    """The lines appended to a usage error: this copy, and a newer one if any.

    Every reading of `installed_plugins.json` says it is undocumented, and a record
    that cannot be read is said to be unreadable - never left out, which would read
    as "no newer copy"."""
    record = os.path.join(home, "plugins", "installed_plugins.json")
    basis = "read off %s, %s" % (record, UNDOCUMENTED)
    lines = ["this copy: %s %s at %s" % (
        PLUGIN_NAME, version or "(version unreadable from its .claude-plugin/"
        "plugin.json)", plugin_root)]
    plugins, why = installed_plugins(home)
    if plugins is None:
        return lines + ["install records could not be read (%s); %s" % (
            why or "installed_plugins.json holds no plugins map", basis)]
    try:
        copy, _why = applicable_copy(home, project)
    except Exception as exc:                                   # noqa: BLE001
        # Advisory and fail-open: a record shaped in a way no reader expected costs
        # the hint, never the usage error it rides on.
        return lines + ["install records could not be read (%s: %s); %s" % (
            type(exc).__name__, exc, basis)]
    if copy is None:
        return lines + ["no installed copy applies to this project (%s)" % (basis,)]
    mine, theirs = _version_key(version), _version_key(copy["version"])
    if mine is not None and theirs is not None and theirs > mine:
        return lines + [
            "a newer copy applies to this project: %s %s at %s (%s scope, from %s) "
            "- run /reload-plugins so this session loads it, or run that copy's "
            "script by its path (%s)" % (PLUGIN_NAME, copy["version"],
                                         copy["installPath"], copy["scope"],
                                         copy["marketplace"], basis)]
    if mine is None or theirs is None:
        return lines + ["the copy that applies to this project records version %r "
                        "at %s (%s scope); it cannot be ordered against this "
                        "copy's (%s)" % (copy["version"], copy["installPath"],
                                         copy["scope"], basis)]
    return lines + ["no newer copy applies to this project (%s)" % (basis,)]


def attach_usage_hint(parser, env=None, version=None, plugin_root=None, cwd=None):
    """Make every usage error `parser` raises carry `usage_hint()`; returns `parser`.

    ATTACHED BY AN INSTANCE PATCH of `parser.error`, not a subclass: the house
    writes free functions, and a subclass would have to be the class every entry
    point constructs, where a patch attaches to a parser already built - one line
    beside each `ArgumentParser(...)`. argparse routes an invalid choice, a missing
    argument and an unknown flag through `error()`, so that is the one seam. A
    sub-parser built by `add_subparsers()` has its own `error`, and is attached
    separately where its errors matter.

    Read when the error happens, never when the parser is built, so a command that
    parses cleanly pays nothing. The project is CLAUDE_PROJECT_DIR, else the
    working directory; the home is `claude_home()`."""
    original = parser.error

    def error(message):
        source = os.environ if env is None else env
        project = project_dir(source, cwd)
        hint = usage_hint(claude_home(source), project,
                          _output.plugin_version() if version is None else version,
                          _output.PLUGIN_ROOT if plugin_root is None else plugin_root)
        return original("%s\n%s" % (message, "\n".join(hint)))

    parser.error = error
    return parser


# --- cli ----------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
