#!/usr/bin/env python3
"""
The cases for `audit-version.py` - which build is running, and whether a newer
one is published.

WHAT IS PINNED, and why each one is here rather than trusted:

- **Every fact carries where it was read, and a fact that could not be read says
  why.** Two of the sources are files Claude Code writes and does not document,
  and one is the network; each can be missing, malformed or unreachable, and a
  line that silently vanished would read as "nothing to report".
- **The verdict is drawn only from what was read.** An unreachable release feed
  is "could not be asked", never "up to date" - the default this command must
  not fall back to.
- **--offline never touches the network**, proven by a fetch that fails the case
  if it is called at all.
- **The update commands appear only when a newer release is known and the
  marketplace is known**, named for that marketplace.

No case reads the real Claude home or the network: the home is a fixture tree
and the fetch is injected.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402  (entry points load by name)

M = _loader.load_script("audit-version.py")


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        if isinstance(doc, str):
            fh.write(doc)
        else:
            json.dump(doc, fh)


def _home(root, auto=True, offered="3.1.0", copies=None, market="quality-gates"):
    """A Claude home holding a marketplace clone, its record and install records.
    Returns (home, installed plugin root)."""
    home = os.path.join(root, "claude-home")
    clone = os.path.join(home, "plugins", "marketplaces", market)
    _write(os.path.join(clone, ".claude-plugin", "marketplace.json"),
           {"name": market, "plugins": [{"name": "audit", "source": "./plugins/audit"}]})
    _write(os.path.join(clone, "plugins", "audit", ".claude-plugin", "plugin.json"),
           {"name": "audit", "version": offered})
    _write(os.path.join(home, "plugins", "known_marketplaces.json"),
           {market: {"installLocation": clone, "lastUpdated": "2026-09-24T10:42:01Z",
                     "autoUpdate": auto}})
    installed = os.path.join(home, "plugins", "cache", market, "audit", "3.0.1")
    _write(os.path.join(installed, ".claude-plugin", "plugin.json"),
           {"name": "audit", "version": "3.0.1",
            "repository": "https://github.com/owner/repo"})
    rows = copies if copies is not None else [
        {"scope": "user", "installPath": installed, "version": "3.0.1"},
        {"scope": "project", "projectPath": "/work/old", "installPath": "/x",
         "version": "2.0.1"}]
    _write(os.path.join(home, "plugins", "installed_plugins.json"),
           {"version": 2, "plugins": {"audit@%s" % market: rows}})
    return home, installed


def _agrees_quietly(market, text):
    """True when the record alone answered - auto-update on, its file the source -
    and the rendered `text` claims no disagreement and no settings source."""
    return (market.get("autoUpdate") is True
            and "known_marketplaces.json" in market.get("autoUpdateSource", "")
            and "settings win" not in text
            and "known_marketplaces.json says" not in text)


def _release(tag="v3.1.0"):
    def fetch(url, timeout):
        return {"tag_name": tag, "published_at": "2026-09-30T00:00:00Z",
                "html_url": "https://github.com/owner/repo/releases/tag/" + tag}
    return fetch


def _cases(check):
    root = _harness.fixture_root("audit-version")
    try:
        home, plug = _home(root)

        run = M.running(plug)
        check("v1 the running version is read from the copy's own plugin.json, and "
              "the line names that file: %r" % (run,),
              run["version"] == "3.0.1" and run["basis"].endswith("plugin.json"))
        gone = M.running(os.path.join(root, "nowhere"))
        check("v1b ...and a copy whose plugin.json cannot be read reports no version "
              "and says why, instead of guessing one: %r" % (gone["basis"],),
              gone["version"] is None and "could not be read" in gone["basis"])

        check("v2 versions compare as numbers, with or without a leading v, and a "
              "tag that is not a version is None",
              M.parse_version("v3.10.0") > M.parse_version("3.9.1")
              and M.parse_version("release-candidate") is None)

        pv = M.parse_version
        check("v2b a pre-release is OLDER than its release and newer than the one "
              "before, as semver orders them; build metadata is ignored",
              pv("3.0.0") < pv("3.1.0-beta") < pv("3.1.0")
              and pv("3.1.0+build.7") == pv("3.1.0")
              and pv("3.1.0-alpha") < pv("3.1.0-beta"))
        check("v2c ...and anything after the numbers that is neither is not a version",
              pv("3.1.0beta") is None and pv("3.1") is None)
        check("v2d a running pre-release is NOT up to date with the release of the same "
              "number - the release is newer",
              M.verdict({"version": "3.1.0-beta"}, None, {"tag": "v3.1.0"})[0]
              == M.E_NEWER)

        name, basis = M.marketplace_of(plug, home)
        check("v3 the marketplace is found from Claude Code's install record for this "
              "exact path: %r" % ((name, basis),),
              name == "quality-gates" and "installed_plugins.json" in basis)
        home2, plug2 = _home(os.path.join(root, "bycache"), copies=[])
        name2, basis2 = M.marketplace_of(plug2, home2)
        check("v3b ...else from the cache path the copy sits in: %r" % ((name2, basis2),),
              name2 == "quality-gates" and "cache path" in basis2)
        name3, basis3 = M.marketplace_of(os.path.join(root, "checkout"), home)
        check("v3c ...and a copy run from a checkout names no marketplace and says "
              "where it runs from: %r" % (basis3,),
              name3 is None and "not from an installed marketplace copy" in basis3)

        mk = M.marketplace_facts(home, "quality-gates")
        check("v4 the marketplace line reads what the clone OFFERS, when it was "
              "refreshed and whether it auto-updates, naming the undocumented file: %r"
              % (mk,),
              mk["offered"] == "3.1.0" and mk["autoUpdate"] is True
              and mk["lastUpdated"] and "does not document" in mk["basis"])
        check("v4b ...a marketplace the record does not hold is an error that names "
              "it, not an empty line",
              "has no 'other'" in M.marketplace_facts(home, "other").get("error", ""))
        broken = os.path.join(root, "broken-home")
        _write(os.path.join(broken, "plugins", "known_marketplaces.json"), "{not json")
        check("v4c ...and a malformed record says it is not JSON",
              "not JSON" in M.marketplace_facts(broken, "quality-gates")["error"])

        copies, why = M.installed_copies(home, "quality-gates")
        check("v5 every installed copy is listed by scope, project and version",
              [(c["scope"], c["version"]) for c in copies]
              == [("user", "3.0.1"), ("project", "2.0.1")] and why == "")
        check("v5b ...and an unreadable install record says why",
              M.installed_copies(os.path.join(root, "empty"), "quality-gates")[0] is None)

        pub = M.latest_release("https://github.com/owner/repo", fetch=_release())
        check("v6 the newest release is read from the repository plugin.json names, "
              "with the API it asked: %r" % (pub,),
              pub["tag"] == "v3.1.0" and "api.github.com/repos/owner/repo" in pub["basis"])

        def down(url, timeout):
            raise OSError("network is unreachable")
        err = M.latest_release("https://github.com/owner/repo", fetch=down)
        check("v6b ...an unreachable feed is named with the URL and the reason: %r"
              % (err,),
              "could not be asked" in err["error"] and "unreachable" in err["error"])
        check("v6c ...a repository that is not on GitHub has no feed, and says so",
              "not a GitHub URL" in M.latest_release("https://example.org/x",
                                                    fetch=_release())["error"])
        check("v6d ...and a release whose tag is not a version is refused, not "
              "compared",
              "error" in M.latest_release("https://github.com/owner/repo",
                                          fetch=_release("nightly")))

        v = M.verdict
        check("v7 equal versions are up to date",
              v({"version": "3.1.0"}, None, {"tag": "v3.1.0"})
              == (M.E_OK, "up to date with the newest published release"))
        check("v7b a newer published release exits 1 and names the tag",
              v({"version": "3.0.1"}, None, {"tag": "v3.1.0"})[0] == M.E_NEWER
              and "v3.1.0" in v({"version": "3.0.1"}, None, {"tag": "v3.1.0"})[1])
        check("v7c a build ahead of the newest release says it is unreleased",
              "ahead" in v({"version": "3.2.0"}, None, {"tag": "v3.1.0"})[1])
        unknown = v({"version": "3.0.1"}, {"offered": "3.0.1"}, {"error": "x"})
        check("v7d SECOND DIRECTION: an unanswered feed is NEVER up to date - it says "
              "the question could not be asked: %r" % (unknown,),
              unknown[0] == M.E_OK and "could not be asked" in unknown[1]
              and "up to date" not in unknown[1])
        check("v7e ...unless the marketplace clone already offers a newer version, "
              "which is itself the answer",
              v({"version": "3.0.1"}, {"offered": "3.1.0"}, {"error": "x"})[0]
              == M.E_NEWER)

        def forbidden(url, timeout):
            raise AssertionError("--offline asked the network")
        off = M.collect(offline=True, fetch=forbidden, home=home, plugin_root=plug)
        check("v8 --offline never calls the network, and says the release was not "
              "asked: %r" % (off["published"],),
              off["published"] == {"error": "not asked: --offline"})

        facts = M.collect(fetch=_release(), home=home, plugin_root=plug)
        text = M.render(facts)
        check("v9 a newer release prints the documented update commands, named for "
              "this marketplace:\n%s" % (text,),
              "claude plugin marketplace update quality-gates" in text
              and "claude plugin update audit@quality-gates" in text)
        check("v9b ...and an older installed copy is flagged as older",
              "2.0.1 in /work/old  (older than the running copy)" in text)
        home_nv, plug_nv = _home(os.path.join(root, "nightly"), copies=[
            {"scope": "project", "projectPath": "/work/nightly", "installPath": "/y",
             "version": "nightly-build"}])
        nv_text = M.render(M.collect(fetch=_release("v3.0.1"), home=home_nv,
                                     plugin_root=plug_nv))
        check("v9e an installed copy whose version does not read as one is said to be "
              "not comparable - never called older on a default:\n%s" % (nv_text,),
              "nightly-build in /work/nightly  (version not comparable)" in nv_text
              and "nightly-build in /work/nightly  (older" not in nv_text)
        same = M.render(M.collect(fetch=_release("v3.0.1"), home=home, plugin_root=plug))
        check("v9c SECOND DIRECTION: up to date prints no update commands",
              "claude plugin update" not in same)
        home_off, plug_off = _home(os.path.join(root, "autooff"), auto=False)
        off_text = M.render(M.collect(fetch=_release(), home=home_off,
                                      plugin_root=plug_off))
        check("v9d auto-update OFF says how to turn it on; ON says nothing of the kind",
              "auto-update is off for quality-gates" in off_text
              and "auto-update is off" not in text)

        lines = []
        code = M.main(["--json"], fetch=_release(), home=home, plugin_root=plug,
                      out=lines.append)
        doc = json.loads(lines[0])
        check("v10 --json is one parseable object carrying every fact and the exit "
              "it returned: %r" % (sorted(doc),),
              code == M.E_NEWER and doc["exit"] == code
              and {"running", "marketplace", "installed", "published", "verdict",
                   "update"} <= set(doc))
        check("v10b an unknown flag is a usage error",
              M.main(["--frobnicate"], fetch=_release(), home=home,
                     plugin_root=plug, out=lambda _s: None) == M.E_USAGE)

        env_home = M.claude_home({"CLAUDE_CONFIG_DIR": "/custom/home"})
        check("v11 CLAUDE_CONFIG_DIR moves the Claude home, as Claude Code honours it",
              env_home == "/custom/home"
              and M.claude_home({}).endswith(os.path.join("", ".claude")))

        # --- autoUpdate declared in a settings file (user, project, local) ---------
        def _settings(path, auto, name="quality-gates"):
            _write(path, {"extraKnownMarketplaces": {name: {
                "source": {"source": "github", "repo": "owner/repo"},
                "autoUpdate": auto}}})

        # The record says nothing (null) so only a settings file can answer; a
        # reader that looks at known_marketplaces.json alone says "not recorded".
        home_s, plug_s = _home(os.path.join(root, "settings"), auto=None)
        user_file = os.path.join(home_s, "settings.json")
        proj = os.path.join(root, "settings", "proj")
        os.makedirs(proj)
        _settings(user_file, True)
        # The project comes from CLAUDE_PROJECT_DIR here, as it does for a command
        # run by the user: pinned to the fixture so no settings file of the real
        # working directory can answer in its place.
        saved = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = proj
        try:
            facts_s = M.collect(offline=True, home=home_s, plugin_root=plug_s)
        finally:
            if saved is None:
                del os.environ["CLAUDE_PROJECT_DIR"]
            else:
                os.environ["CLAUDE_PROJECT_DIR"] = saved
        text_s = M.render(facts_s)
        check("v12 repro that FAILS on current code - autoUpdate true under "
              "extraKnownMarketplaces in a user settings.json is reported with that "
              "file as its source, vs auto-update not recorded:\n%s" % (text_s,),
              facts_s["marketplace"].get("autoUpdate") is True
              and facts_s["marketplace"].get("autoUpdateSource") == user_file
              and "auto-update on" in text_s and user_file in text_s
              and "not recorded" not in text_s)

        # project overrides user, local overrides project: three values that
        # alternate, so a reader taking the first or the last file blindly is wrong.
        proj_file = os.path.join(proj, ".claude", "settings.json")
        local_file = os.path.join(proj, ".claude", "settings.local.json")
        _settings(proj_file, False)
        mk_p = M.collect(offline=True, home=home_s, plugin_root=plug_s,
                         project=proj)["marketplace"]
        check("v12b a project settings.json overrides the user one, and the source "
              "names the project file: %r" % (mk_p.get("autoUpdateSource"),),
              mk_p.get("autoUpdate") is False
              and mk_p.get("autoUpdateSource") == proj_file)
        _settings(local_file, True)
        mk_l = M.collect(offline=True, home=home_s, plugin_root=plug_s,
                         project=proj)["marketplace"]
        check("v12c ...and settings.local.json overrides both; every reading is kept "
              "in order: %r" % ([r["path"] for r in mk_l.get("autoUpdateReadings", [])],),
              mk_l.get("autoUpdate") is True
              and mk_l.get("autoUpdateSource") == local_file
              and [r["path"] for r in mk_l.get("autoUpdateReadings", [])]
              == [user_file, proj_file, local_file])

        # settings against the record: they disagree, the line says who wins.
        home_d, plug_d = _home(os.path.join(root, "disagree"), auto=True)
        _settings(os.path.join(home_d, "settings.json"), False)
        text_d = M.render(M.collect(offline=True, home=home_d, plugin_root=plug_d,
                                    project=os.path.join(root, "disagree")))
        check("v12d settings that disagree with known_marketplaces.json: the line "
              "reports the settings value, names both files and says which wins:\n%s"
              % (text_d,),
              "auto-update off" in text_d and "known_marketplaces.json says on" in text_d
              and "settings win" in text_d)
        # SECOND DIRECTION: agreement, and the record alone, must not invent a
        # disagreement or a settings source.
        home_a, plug_a = _home(os.path.join(root, "agree"), auto=True)
        mk_a = M.collect(offline=True, home=home_a, plugin_root=plug_a,
                         project=os.path.join(root, "agree"))["marketplace"]
        text_a = M.render(M.collect(offline=True, home=home_a, plugin_root=plug_a,
                                    project=os.path.join(root, "agree")))
        check("v12e SECOND DIRECTION: with no settings file the record alone answers, "
              "its file is the source and nothing claims a disagreement:\n%s" % (text_a,),
              _agrees_quietly(mk_a, text_a))
        # The red side of v12e: the same agree fixture, rendered with the
        # disagreement note forced through the reader the render takes the answer
        # from, must fail v12e's predicate - a predicate that cannot fail would
        # leave v12e green over a render that invents a disagreement.
        real_resolve = M._home.resolve_auto_update

        def _forced(record, readings):
            value, source, _note = real_resolve(record, readings)
            return value, source, ("known_marketplaces.json says on, user "
                                   "settings.json says off; settings win (forced)")
        M._home.resolve_auto_update = _forced
        try:
            mk_f = M.collect(offline=True, home=home_a, plugin_root=plug_a,
                             project=os.path.join(root, "agree"))["marketplace"]
            text_f = M.render(M.collect(offline=True, home=home_a, plugin_root=plug_a,
                                        project=os.path.join(root, "agree")))
        finally:
            M._home.resolve_auto_update = real_resolve
        check("v12j the agree case with the disagreement note forced claims one, and "
              "v12e's predicate says so (False), while it still holds on the real "
              "render:\n%s" % (text_f,),
              "settings win" in text_f and mk_f.get("autoUpdate") is True
              and _agrees_quietly(mk_f, text_f) is False
              and _agrees_quietly(mk_a, text_a) is True)
        # The fixture root is a random name that can itself hold the bare word
        # 'says'; the absence check reads the disagreement phrase, so rendering
        # the agree case under such a root stays green, and v12e itself goes
        # red when the render claims a disagreement on agreement.
        says_root = os.path.join(root, "audit-version_63sayss")
        home_y, plug_y = _home(os.path.join(says_root, "agree"), auto=True)
        text_y = M.render(M.collect(offline=True, home=home_y, plugin_root=plug_y,
                                    project=os.path.join(says_root, "agree")))
        check("v12i the agree case rendered under a root whose name holds 'says' "
              "claims no disagreement:\n%s" % (text_y,),
              "says" in text_y and "settings win" not in text_y
              and "known_marketplaces.json says" not in text_y)
        # ...and a settings file that AGREES with the record is no disagreement
        # either: the case that goes red if the disagreement note becomes
        # unconditional.
        home_g, plug_g = _home(os.path.join(root, "agreeset"), auto=True)
        _settings(os.path.join(home_g, "settings.json"), True)
        text_g = M.render(M.collect(offline=True, home=home_g, plugin_root=plug_g,
                                    project=os.path.join(root, "agreeset")))
        check("v12h a settings file that agrees with known_marketplaces.json is read "
              "and claims no disagreement:\n%s" % (text_g,),
              "auto-update on, read from %s" % (os.path.join(home_g, "settings.json"),)
              in text_g and "settings win" not in text_g)

        # the advice line must point at what was read.
        home_o, plug_o = _home(os.path.join(root, "adviceoff"), auto=None)
        off_file = os.path.join(home_o, "settings.json")
        _settings(off_file, False)
        text_o = M.render(M.collect(offline=True, home=home_o, plugin_root=plug_o,
                                    project=os.path.join(root, "adviceoff")))
        check("v12f the turn-it-on advice names the settings file that holds the false "
              "value:\n%s" % (text_o,),
              "auto-update is off for quality-gates" in text_o
              and text_o.count(off_file) >= 2)

        # a value that is not a boolean is not a reading, and a broken file is said.
        home_b, plug_b = _home(os.path.join(root, "badsettings"), auto=None)
        _write(os.path.join(home_b, "settings.json"),
               {"extraKnownMarketplaces": {"quality-gates": {"autoUpdate": "yes"}}})
        proj_b = os.path.join(root, "badsettings", "proj")
        _write(os.path.join(proj_b, ".claude", "settings.json"), "{not json")
        mk_b = M.collect(offline=True, home=home_b, plugin_root=plug_b,
                         project=proj_b)["marketplace"]
        check("v12g a non-boolean autoUpdate and a settings file that is not JSON are "
              "not readings: the value stays unrecorded and both are named: %r"
              % (mk_b.get("autoUpdateNotes"),),
              mk_b.get("autoUpdate") is None
              and len(mk_b.get("autoUpdateNotes", [])) == 2
              and any("not a boolean" in n for n in mk_b.get("autoUpdateNotes", []))
              and any("not JSON" in n for n in mk_b.get("autoUpdateNotes", [])))

        # the published pricing table: fetched, validated, cached; offline leaves it.
        priced = {"pricingAsOf": "2099-01-01", "source": "https://example.test/p",
                  "pricing": {"claude-new-9": {"in": 7.0, "out": 35.0,
                                               "cacheW5m": 8.75, "cacheW1h": 14.0,
                                               "cacheR": 0.7}}}
        asked = []

        def both(url, timeout):
            asked.append(url)
            if url.endswith("/pricing.json"):
                return priced
            return _release()(url, timeout)
        home_p, plug_p = _home(os.path.join(root, "pricing"))
        cache = os.path.join(home_p, "audit", "published-pricing.json")
        got = M.collect(fetch=both, home=home_p, plugin_root=plug_p)
        stored = json.load(open(cache, encoding="utf-8")) if os.path.isfile(cache) else None
        check("vp1 the version command fetches pricing.json off the default branch "
              "and stores it in the cache: %r / %r" % (got.get("pricing"), asked),
              stored == priced
              and "https://raw.githubusercontent.com/owner/repo/HEAD/pricing.json" in asked
              and got["pricing"].get("cache") == cache and got["pricing"]["used"] is True)
        before = open(cache, encoding="utf-8").read() if os.path.isfile(cache) else None
        off_p = M.collect(offline=True, fetch=forbidden, home=home_p, plugin_root=plug_p)
        after = open(cache, encoding="utf-8").read() if os.path.isfile(cache) else None
        check("vp2 an offline run asks nothing, leaves the cache byte for byte and "
              "says so: %r" % (off_p.get("pricing"),),
              before is not None and after == before
              and "--offline" in off_p["pricing"]["error"]
              and "unchanged" in off_p["pricing"]["error"])
        bad = M.collect(fetch=_release(), home=home_p, plugin_root=plug_p)
        check("vp3 a fetched file that is not a pricing table leaves the cache and "
              "names why: %r" % (bad.get("pricing"),),
              open(cache, encoding="utf-8").read() == before
              and "is not a pricing table" in bad["pricing"]["error"]
              and "pricing      " in M.render(bad))
    finally:
        _harness.remove_tree(root)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_audit_version.py --selftest\n")
