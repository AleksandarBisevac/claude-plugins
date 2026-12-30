#!/usr/bin/env python3
"""
The cases for `_areas.py`, moved out of it - an importable helper.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

ONE CASE HERE COMPUTES A PATH, AND A TEST FILE SITS ONE DIRECTORY OVER, so it was
checked rather than carried. `d1` builds a manifest whose area root is `"scripts"`
and asks `missing_roots` to resolve it against the PLUGIN directory. Inline that
read `os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` - two levels up
from `_areas.py`. From here the same expression would still land on the plugin
directory by coincidence (`tests/` is also one level down), and a case that is
right by coincidence is a case that breaks the next time the file moves. It names
`_harness.SCRIPTS_DIR`'s parent instead, which is the plugin directory by
construction.

THE `oa26`-`oa28` FIXTURES ARE A CODE SIDE, WHICH IS THE OTHER HALF OF THAT, and
they are built from the REAL modules rather than written by hand: `claim_drift`
substitutes only the DOCUMENT through `text=`, so a case about a row's CODE side
has to hand it a tree. Each reads the module the row names off
`_harness.SCRIPTS_DIR`, mutates it in memory, and writes the result at the row's
own relative path under a `tempfile.mkdtemp()` removed in `finally` - never beside
this file, because a code-side fixture DOES hold a `.py` and every tree scanner
here would find it.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import os
import re
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _areas as M                                 # noqa: E402
import _manifest_vocab                             # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- normalisation -----------------------------------------------------------
    check("a1 a bare string is one tag", M.areas_of("api") == ["api"])
    check("a2 a list keeps written order", M.areas_of(["b", "a"]) == ["b", "a"])
    check("a3 absent/empty/wrong-typed areas are no tags",
          M.areas_of(None) == [] and M.areas_of("") == [] and M.areas_of(7) == []
          and M.areas_of(["", None, 3]) == [])
    check("a4 tags are trimmed, so ' api' and 'api' are one tag on both sides",
          M.areas_of([" api ", "api"]) == ["api"])
    check("a5 a repeated tag is ONE tag - the double-count that made a 1/1 phase "
          "read 2/2 in the rollup's per-area totals",
          M.areas_of(["api", "api", "web"]) == ["api", "web"])

    MAN = {"meta": {"reviewSkill": "house-review",
                    "areas": {"api": {"root": "services/api",
                                      "reviewSkill": "backend-review",
                                      "skills": ["python-conv"]},
                              "web": {"root": "apps/web", "skills": ["ts-conv"]},
                              "sec": {"root": ".", "reviewSkill": "sec-review"}}},
           "phases": [{"id": "P1", "area": "api"},
                      {"id": "P2", "area": ["web", "sec"]},
                      {"id": "P3"}]}

    # --- registry access ---------------------------------------------------------
    check("r1 the registry reads from a manifest",
          sorted(M.registry(MAN)) == ["api", "sec", "web"])
    check("r2 ...and from a bare meta, which is what the panel holds",
          sorted(M.registry({"areas": MAN["meta"]["areas"]})) == ["api", "sec", "web"])
    check("r3 a missing or malformed registry is {}, never a raise",
          M.registry({}) == {} and M.registry({"meta": {"areas": []}}) == {}
          and M.registry(None) == {} and M.registry({"meta": 5}) == {})
    check("r4 a malformed ENTRY is dropped from resolution and left to the "
          "validator to report",
          M.registry({"meta": {"areas": {"a": "nope", "b": {"root": "x"}}}})
          == {"b": {"root": "x"}})
    check("r5 an unknown tag resolves to {}, so callers can .get without a guard",
          M.entry_of(MAN, "nope") == {} and M.entry_of(MAN, None) == {})
    check("r6 root_of trims and drops the trailing slash",
          M.root_of({"root": " apps/web/ "}) == "apps/web" and M.root_of({}) == ""
          and M.root_of({"root": "  "}) == "" and M.root_of({"root": "/"}) == ".")

    # --- review skill resolution -------------------------------------------------
    sk, basis = M.resolve_review_skill(MAN, MAN["phases"][0])
    check("v1 an area answers when the phase does not, and names itself",
          (sk, basis) == ("backend-review", "area api"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill(MAN, MAN["phases"][1])
    check("v2 a tag that declares nothing is skipped, not treated as an answer: "
          "web is first and silent, so sec answers",
          (sk, basis) == ("sec-review", "area sec"), repr((sk, basis)))
    # v2 alone does NOT test precedence — with only one declaring area, any order
    # gives the same answer, and reversing the loop left it green. Two DECLARING
    # areas is the only shape that can tell written order from any other rule.
    sk, basis = M.resolve_review_skill(MAN, {"id": "PX", "area": ["api", "sec"]})
    check("v2b written order decides between two areas that BOTH declare",
          (sk, basis) == ("backend-review", "area api"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill(MAN, {"id": "PX", "area": ["sec", "api"]})
    check("v2c ...and the same two tags the other way round answer the other way",
          (sk, basis) == ("sec-review", "area sec"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill(MAN, MAN["phases"][2])
    check("v3 an untagged phase falls through to meta",
          (sk, basis) == ("house-review", "meta"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill(MAN, {"id": "P4", "area": "api",
                                             "reviewSkill": "phase-review"})
    check("v4 the phase still wins over its area",
          (sk, basis) == ("phase-review", "phase"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill(MAN, {"id": "P5", "area": "api",
                                             "reviewSkill": None})
    check("v5 an explicit null on the phase is an ANSWER - 'not this one' must not "
          "fall through to the area that would have reviewed it",
          (sk, basis) == (None, "phase"), repr((sk, basis)))
    sk, basis = M.resolve_review_skill({"meta": {"areas": {"api": {"reviewSkill": None}}}},
                                       {"area": "api"})
    check("v6 ...and the same at the area level, over a meta default",
          (sk, basis) == (None, "area api"), repr((sk, basis)))
    check("v7 nothing anywhere is (None, '') - no basis to print",
          M.resolve_review_skill({"meta": {}}, {"id": "P1"}) == (None, ""))
    check("v8 resolution never raises on hostile shapes",
          M.resolve_review_skill(None, None) == (None, "")
          and M.resolve_review_skill({"meta": {"areas": {"a": 3}}}, {"area": "a"})
          == (None, ""))

    # --- skills resolution -------------------------------------------------------
    check("s1 area skills come first, then the task's",
          M.resolve_skills(MAN, MAN["phases"][0], {"skills": ["task-skill"]})
          == ["python-conv", "task-skill"])
    check("s2 several areas union in written order",
          M.resolve_skills(MAN, MAN["phases"][1], {"skills": ["t"]}) == ["ts-conv", "t"])
    check("s3 a skill named in both places is loaded once, area-first",
          M.resolve_skills(MAN, MAN["phases"][0], {"skills": ["python-conv", "x"]})
          == ["python-conv", "x"])
    check("s4 no area and no task skills is an empty list, not None",
          M.resolve_skills(MAN, MAN["phases"][2], None) == [])
    check("s5 junk entries are dropped, not rendered",
          M.resolve_skills({"meta": {"areas": {"a": {"skills": ["ok", 3, "  "]}}}},
                           {"area": "a"}, {"skills": [None, " y "]}) == ["ok", "y"])

    # --- (e) explicit-null opt-out (v0.37 B1) ------------------------------------
    # `task.skills: null` is an ANSWER — "no skills apply to this task" — and
    # STOPS the area fallback, mirroring reviewSkill (v5/v6) and owner (o4).
    # `[]`/absent stays "unconsidered": the area default applies, as before.
    check("e1 task.skills null loads NOTHING - the area default is stopped, "
          "not merged",
          M.resolve_skills(MAN, MAN["phases"][0], {"skills": None}) == [])
    check("e2 skills_opted_out tells null (an answer) from []/absent/junk (not)",
          M.skills_opted_out({"skills": None}) is True
          and M.skills_opted_out({"skills": []}) is False
          and M.skills_opted_out({}) is False
          and M.skills_opted_out(None) is False
          and M.skills_opted_out({"skills": "x"}) is False)
    check("e2b bare_skill drops the plugin qualifier and only that: audit:x and x "
          "are one skill, a name with no qualifier is returned whole, and only "
          "the last qualifier is dropped",
          M.bare_skill("audit:writing-python") == "writing-python"
          and M.bare_skill("writing-python") == "writing-python"
          and M.bare_skill("a:b:c") == "c" and M.bare_skill("") == "")
    check("e3 [] and absent still take the area default - the two unconsidered "
          "shapes did not change meaning",
          M.resolve_skills(MAN, MAN["phases"][0], {"skills": []}) == ["python-conv"]
          and M.resolve_skills(MAN, MAN["phases"][0], {}) == ["python-conv"])
    check("e4 an area-level null contributes nothing and stops nothing - the "
          "area IS the fallback; there is no level beneath it to stop",
          M.resolve_skills({"meta": {"areas": {"a": {"skills": None}}}},
                           {"area": "a"}, {"skills": ["t"]}) == ["t"])
    check("e5 a junk skills CONTAINER contributes nothing - a bare string used "
          "to load one 'skill' per character (found during v0.37 B, fixed here)",
          M.resolve_skills({}, {}, {"skills": "my-skill"}) == []
          and M.resolve_skills({"meta": {"areas": {"a": {"skills": "conv"}}}},
                               {"area": "a"}, None) == [])

    # --- (fr) areas reached by where a task's files sit --------------------------
    # The plan's areas are registered with roots and the phase carries no tag.
    fr_man = {"meta": {"defaultSkills": ["house"],
                       "areas": {"web": {"root": "services/web", "skills": ["web-conv"]},
                                 "api": {"root": "services/api/",
                                         "skills": ["api-conv", "house"]},
                                 "docs": {"skills": ["docs-conv"]}}}}

    def fr(files, skills=None):
        task = {"files": files}
        if skills is not False:
            task["skills"] = skills if skills is not None else ["own"]
        return M.resolve_skills(fr_man, {"id": "P1"}, task)

    check("fr1 a task of an untagged phase declaring services/api/x.py resolves "
          "the skills of the area rooted at services/api, between the plan default "
          "and its own: %r" % (fr(["services/api/x.py"]),),
          fr(["services/api/x.py"]) == ["house", "api-conv", "own"])
    check("fr2 THE TWIN: a root services/api does not hold services/api-v2/x.py: %r"
          % (fr(["services/api-v2/x.py"]),),
          fr(["services/api-v2/x.py"]) == ["house", "own"])
    check("fr3 a `:line` suffix is dropped before matching: %r"
          % (fr(["services/api/x.py:12"]),),
          fr(["services/api/x.py:12"]) == ["house", "api-conv", "own"])
    check("fr4 a glob is held by its fixed prefix: services/api/**/*.py matches, "
          "services/*.py does not: %r"
          % ((fr(["services/api/**/*.py"]), fr(["services/*.py"])),),
          fr(["services/api/**/*.py"]) == ["house", "api-conv", "own"]
          and fr(["services/*.py"]) == ["house", "own"])
    check("fr5 skills null on the task still resolves to [] over a held root",
          fr(["services/api/x.py"], skills=False) == ["house", "api-conv"]
          and M.resolve_skills(fr_man, {}, {"files": ["services/api/x.py"],
                                            "skills": None}) == [])
    check("fr6 several held roots load in REGISTRY order, not files order, and a "
          "tagged area comes before a file-root one: %r"
          % (M.resolve_skills(fr_man, {"area": "api"},
                              {"files": ["services/api/a.py", "services/web/b.py"]}),),
          fr(["services/api/a.py", "services/web/b.py"])
          == ["house", "web-conv", "api-conv", "own"]
          and M.resolve_skills(fr_man, {"area": "api"},
                               {"files": ["services/web/b.py"]})
          == ["house", "api-conv", "web-conv"])
    check("fr7 an area with no root, and a `files` value that is not a list, "
          "contribute nothing at this level",
          M.file_root_areas(fr_man, {"files": ["docs/x.md"]}) == []
          and M.file_root_areas(fr_man, {"files": "services/api/x.py"}) == [])

    def held(root, files):
        return M.file_root_areas({"meta": {"areas": {"a": {"root": root}}}},
                                 {"files": files})

    check("fr8 a repository-root area holds every declared file, however the root "
          "is spelled, and a root written ./services is the root services: %r"
          % ([held(r, ["x.py", "services/a.py"]) for r in (".", "/", "./")],),
          all(held(r, ["x.py", "services/a.py"]) == ["a"] for r in (".", "/", "./"))
          and held("./services", ["services/a.py"]) == ["a"]
          and M.root_of({"root": "./services/"}) == "services")
    check("fr8b THE TWIN: a root services holds neither x.py nor an empty files "
          "list, and a repository-root area holds nothing from an empty list: %r"
          % (held("services", ["x.py"]),),
          held("services", ["x.py"]) == [] and held("./services", ["x.py"]) == []
          and held(".", []) == [] and held(".", [" "]) == [])
    check("fr9 a bracketed directory is a literal path: root app/[id] holds "
          "app/[id]/page.tsx and not app/[slug]/page.tsx: %r"
          % (held("app/[id]", ["app/[id]/page.tsx"]),),
          held("app/[id]", ["app/[id]/page.tsx"]) == ["a"]
          and held("app/[id]", ["app/[slug]/page.tsx"]) == [])
    check("fr9b THE TWIN: a glob entry is still held only by its fixed prefix - "
          "services/*.py is not held by services/api, and services/api/**/*.py "
          "is: %r" % (held("services/api", ["services/*.py"]),),
          held("services/api", ["services/*.py"]) == []
          and held("services/api", ["services/api/**/*.py"]) == ["a"]
          and held("services/api", ["services/api/?.py"]) == ["a"])

    # --- (ds) the plan-wide default skill list -----------------------------------
    # `meta.defaultSkills` is the level ABOVE the areas: a plan whose phases carry
    # no area resolved nothing before it. The fixture's values are chosen so the
    # three levels cannot be confused - `shared` sits in the default AND the area
    # AND the task, so only first-occurrence-wins leaves it once and only the
    # default-first order leaves it at the front.
    DMAN = {"meta": {"defaultSkills": ["house", "shared"],
                     "areas": {"api": {"root": "services/api",
                                       "skills": ["python-conv", "shared"]}}},
            "phases": [{"id": "P1", "area": "api"}, {"id": "P2"}]}
    check("ds1 a phase with NO area resolves the plan default - the case that "
          "resolved nothing before the key existed",
          M.resolve_skills(DMAN, DMAN["phases"][1], {"id": "P2.1"})
          == ["house", "shared"],
          repr(M.resolve_skills(DMAN, DMAN["phases"][1], {"id": "P2.1"})))
    check("ds2 the plan default loads FIRST, then the area's, then the task's, "
          "each skill once at its first mention",
          M.resolve_skills(DMAN, DMAN["phases"][0],
                           {"skills": ["task-skill", "python-conv", "house"]})
          == ["house", "shared", "python-conv", "task-skill"],
          repr(M.resolve_skills(DMAN, DMAN["phases"][0],
                                {"skills": ["task-skill", "python-conv", "house"]})))
    check("ds3 task.skills null opts out of the plan default too - an answer, "
          "not a miss, exactly as it stops the area default",
          M.resolve_skills(DMAN, DMAN["phases"][1], {"skills": None}) == []
          and M.resolve_skills(DMAN, DMAN["phases"][0], {"skills": None}) == [])
    check("ds4 [] and absent task skills still take the plan default - the "
          "unconsidered shapes did not change meaning",
          M.resolve_skills(DMAN, DMAN["phases"][1], {"skills": []})
          == ["house", "shared"]
          and M.resolve_skills(DMAN, DMAN["phases"][1], None) == ["house", "shared"])
    check("ds5 a junk default contributes nothing: a bare string is not iterated "
          "per character, and non-string or blank entries are dropped",
          M.resolve_skills({"meta": {"defaultSkills": "house"}}, {}, {}) == []
          and M.resolve_skills({"meta": {"defaultSkills": None}}, {}, {}) == []
          and M.resolve_skills({"meta": {"defaultSkills": [3, " ", " ok "]}},
                               {}, {}) == ["ok"])
    check("ds6 with the key ABSENT nothing changed - the second-direction case: "
          "a guard that always added something would fail here",
          M.resolve_skills(MAN, MAN["phases"][2], {"skills": ["t"]}) == ["t"]
          and M.resolve_skills(MAN, MAN["phases"][0], {}) == ["python-conv"])
    check("ds7 plan_skill_refs lists a default skill once, labelled by the first "
          "task that resolves it - the doctor and the status gate see what applies",
          M.plan_skill_refs({"meta": {"defaultSkills": ["house"]},
                             "phases": [{"id": "P1", "tasks": [{"id": "P1.1"},
                                                               {"id": "P1.2"}]}]})
          == [("P1.1 skill", "house")])
    f, w = M.validate_default_skills({"defaultSkills": ["a", "b"]})
    check("ds8 a list of skill names validates clean, and so does an absent key "
          "and an empty list",
          not f and not w and M.validate_default_skills({}) == ([], [])
          and M.validate_default_skills({"defaultSkills": []}) == ([], [])
          and M.validate_default_skills(None) == ([], []), repr((f, w)))
    f, _ = M.validate_default_skills({"defaultSkills": "writing-python"})
    check("ds9 a non-list is a finding naming the key and what it was: %r" % (f,),
          len(f) == 1 and "meta.defaultSkills" in f[0] and "str" in f[0])
    f, _ = M.validate_default_skills({"defaultSkills": None})
    check("ds10 ...an explicit null is a non-list too: the key is written, so "
          "it is refused rather than read as absent: %r" % (f,),
          len(f) == 1 and "NoneType" in f[0])
    f, _ = M.validate_default_skills({"defaultSkills": ["ok", 3, "", None]})
    check("ds11 non-string or blank entries are ONE finding counting them: %r"
          % (f,),
          len(f) == 1 and "3 bad" in f[0])

    # --- conflicts + unregistered tags -------------------------------------------
    check("c1 two areas declaring DIFFERENT reviewers is a conflict worth naming",
          M.review_skill_conflicts(MAN, {"area": ["api", "sec"]})
          == [("api", "backend-review"), ("sec", "sec-review")])
    check("c2 agreement is not a conflict",
          M.review_skill_conflicts({"meta": {"areas": {"a": {"reviewSkill": "r"},
                                                       "b": {"reviewSkill": "r"}}}},
                                   {"area": ["a", "b"]}) == [])
    check("c3 one declaring area is not a conflict",
          M.review_skill_conflicts(MAN, {"area": ["web", "api"]}) == [])
    check("c4 unregistered tags are reported per phase, in order",
          M.unregistered_tags({"meta": {"areas": {"api": {}}},
                               "phases": [{"id": "P1", "area": ["api", "apu"]},
                                          {"id": "P2", "area": "web"}]})
          == [("P1", "apu"), ("P2", "web")])
    check("c5 NO registry means no unregistered tags - free-text tagging is the "
          "v0.16 feature and stays legal",
          M.unregistered_tags({"meta": {}, "phases": [{"id": "P1", "area": "x"}]}) == [])
    check("c6 used_tags lists every tag in first-seen order",
          M.used_tags(MAN) == ["api", "web", "sec"])

    # --- phase_tags: the read-time spend-attribution join ------------------------
    check("t1 phase_tags maps every phase id to its tags in written order",
          M.phase_tags(MAN) == {"P1": ["api"], "P2": ["web", "sec"], "P3": []})
    check("t2 an untagged phase is PRESENT with [] - 'known phase, no tags' must "
          "stay distinguishable from 'phase the plan never heard of'",
          M.phase_tags(MAN).get("P3") == [] and "P9" not in M.phase_tags(MAN))
    check("t3 tags arrive trimmed and deduped, the same normalisation both sides "
          "of every other lookup get",
          M.phase_tags({"phases": [{"id": "P1", "area": [" api ", "api", ""]}]})
          == {"P1": ["api"]})
    check("t4 hostile shapes are an empty map, never a raise - a phase without an "
          "id or that is not a dict is skipped",
          M.phase_tags(None) == {} and M.phase_tags({}) == {}
          and M.phase_tags({"phases": [3, {"area": "x"}, {"id": "P1"}]})
          == {"P1": []})

    # --- owner resolution ----------------------------------------------------------
    OMAN = {"meta": {"areas": {"api": {"root": "services/api", "owner": "jane@x.com"},
                               "web": {"root": "apps/web"},
                               "sec": {"root": ".", "owner": "raj@x.com"},
                               "none": {"root": "lib", "owner": None}}},
            "phases": [{"id": "P1", "area": "api"}]}
    check("o1 the area that declares an owner answers, and names itself",
          M.owner_of(OMAN, OMAN["phases"][0]) == ("jane@x.com", "api"))
    check("o2 a tag with no owner KEY is skipped, not read as 'nobody' - web is "
          "first and silent, so api answers",
          M.owner_of(OMAN, {"area": ["web", "api"]}) == ("jane@x.com", "api"))
    check("o3 written order decides between two areas that BOTH declare",
          M.owner_of(OMAN, {"area": ["api", "sec"]}) == ("jane@x.com", "api")
          and M.owner_of(OMAN, {"area": ["sec", "api"]}) == ("raj@x.com", "sec"))
    check("o4 an explicit null is an ANSWER - 'nobody owns this' stops the lookup "
          "and still names the area that said so",
          M.owner_of(OMAN, {"area": ["none", "api"]}) == (None, "none"))
    check("o5 nothing declared anywhere is (None, '') - distinguishable from o4",
          M.owner_of(OMAN, {"area": "web"}) == (None, "")
          and M.owner_of(OMAN, {"id": "PX"}) == (None, ""))
    check("o6 hostile shapes never raise",
          M.owner_of(None, None) == (None, "")
          and M.owner_of({"meta": {"areas": {"a": 3}}}, {"area": "a"}) == (None, "")
          and M.owner_of({"meta": {"areas": {"a": {"owner": 7}}}}, {"area": "a"})
          == (None, "a"))
    check("o7 an owner arrives trimmed; a whitespace-only owner reads as nobody "
          "but keeps the declaring tag",
          M.owner_of({"meta": {"areas": {"a": {"owner": " jane "}}}}, {"area": "a"})
          == ("jane", "a")
          and M.owner_of({"meta": {"areas": {"a": {"owner": "  "}}}}, {"area": "a"})
          == (None, "a"))
    f, w = M.validate_registry({"api": {"root": "a", "owner": "jane@x.com"}})
    check("o8 'owner' is a KNOWN key - it must not draw the unknown-key warning",
          not f and not w, repr((f, w)))
    f, _ = M.validate_registry({"api": {"root": "a", "owner": 3}})
    check("o9 a non-string non-null owner is a finding",
          len(f) == 1 and "owner" in f[0], repr(f))
    f, _ = M.validate_registry({"api": {"root": "a", "owner": ""}})
    check("o10 an empty-string owner is a finding - null is how you say nobody",
          len(f) == 1 and "owner" in f[0] and "null" in f[0], repr(f))
    f, w = M.validate_registry({"api": {"root": "a", "owner": None}})
    check("o11 an explicit null owner is legal and quiet - and NOTHING here asks "
          "the ledger whether the identity exists; that is the doctor's question",
          not f and not w, repr((f, w)))

    # --- `skills: null` on an AREA ---------------------------------------------
    # THREE READERS OF ONE RULE, one of them out of step. The schema permits null
    # and documents why -- "allowed for symmetry with task.skills and EQUIVALENT
    # to []: the area is itself the fallback, so there is nothing beneath it for a
    # null to stop" -- and `resolve_skills` already treats the two identically.
    # This validator refused it, and CI runs BOTH the schema (ajv) and this: a
    # manifest carrying it passed one gate and failed the other. Found by a live
    # run that hit the refusal and then mis-cited the convention doc to explain
    # it, which is what a rule with two answers does to a reader.
    #
    # The intended shape was two lines up all along: `owner` and `reviewSkill`
    # both write `is not None and not isinstance(...)`. This branch omitted the
    # first half.
    f, w = M.validate_registry({"api": {"root": "a", "skills": None}})
    check("o12 an explicit null skills list is legal and quiet, exactly as the "
          "schema publishes it - narrowing the SCHEMA instead would have removed "
          "a documented spelling, which COMPATIBILITY.md makes a MAJOR release: "
          "%r" % ((f, w),),
          not f and not w)
    check("o13 ...and null RESOLVES the way the schema says it does, contributing "
          "nothing - the validator accepting it would be worth little if the "
          "resolver disagreed, and this is the pair that says they do not",
          M.resolve_skills(
              {"meta": {"areas": {"a": {"skills": None}}}},
              {"id": "P1", "area": "a"}, {"id": "P1.1", "skills": ["own"]})
          == M.resolve_skills(
              {"meta": {"areas": {"a": {"skills": []}}}},
              {"id": "P1", "area": "a"}, {"id": "P1.1", "skills": ["own"]}))
    # THE REGRESSION MY OWN REPAIR NEARLY SHIPPED. Letting null past the type
    # check sent it into the per-entry loop, which iterated it and raised
    # TypeError - a validator that CRASHES, which is worse than the finding the
    # repair removed. Caught by driving the validator, not by reading the branch.
    f, w = M.validate_registry({"api": {"root": "a", "skills": [1, ""]}})
    check("o14 a malformed skills ENTRY is still a finding, so the null path did "
          "not disable the per-entry check on its way through - the branch is "
          "`elif isinstance(...)` and not a bare `else` for exactly this reason: "
          "%r" % (f,),
          len(f) == 1 and "skills" in f[0] and "non-empty" in f[0])
    f, w = M.validate_registry({"api": {"root": "a", "skills": "conv"}})
    check("o15 ...and a non-list, non-null skills value is STILL refused, naming "
          "both legal spellings - the paired negative, since a check that simply "
          "stopped refusing would pass o12 exactly as the repair does: %r" % (f,),
          len(f) == 1 and "skills" in f[0] and "null" in f[0])

    # --- (n) declared non-string reviewSkill values (v0.36 A5) -------------------
    # The validator flags `reviewSkill: 3` as a finding; resolution must not hand
    # the raw junk to display surfaces meanwhile — it reached the panel as the
    # integer 3. Same hardening owner_of got in group o: invalid -> None, the
    # basis still names the level that declared it.
    sk, basis = M.resolve_review_skill({"meta": {"areas": {"x": {"reviewSkill": 3}}}},
                                       {"area": "x"})
    check("n1 a non-string area reviewSkill resolves to None but keeps its "
          "basis - the o6 hardening, applied to the reviewer lookup",
          (sk, basis) == (None, "area x"), repr((sk, basis)))
    check("n2 ...and at the phase level",
          M.resolve_review_skill({}, {"reviewSkill": 3}) == (None, "phase"))
    check("n3 ...and at the meta level",
          M.resolve_review_skill({"meta": {"reviewSkill": ["x"]}}, {})
          == (None, "meta"))
    check("n4 a padded skill name arrives trimmed, like every other value here",
          M.resolve_review_skill({}, {"reviewSkill": " backend-review "})
          == ("backend-review", "phase"))
    check("n5 an empty string reads as None with the declaring basis - it was "
          "already falsy, pinned now",
          M.resolve_review_skill({}, {"reviewSkill": ""}) == (None, "phase"))

    # --- registry validation -----------------------------------------------------
    f, w = M.validate_registry(MAN["meta"]["areas"])
    check("g1 a good registry has no findings", not f, repr(f))
    check("g2 ...and no warnings either, so a clean manifest stays quiet",
          not w, repr(w))
    check("g3 an absent registry is silent", M.validate_registry(None) == ([], []))
    f, _ = M.validate_registry([])
    check("g4 a non-object registry is a finding",
          len(f) == 1 and "must be an object" in f[0])
    f, _ = M.validate_registry({"api": "services/api"})
    check("g5 the likeliest typo - a bare path where the object goes - is a finding",
          len(f) == 1 and "got str" in f[0], repr(f))
    f, _ = M.validate_registry({"api": {"root": 3}})
    check("g6 a non-string root is a finding", len(f) == 1 and "root" in f[0], repr(f))
    f, w = M.validate_registry({"api": {}})
    check("g7 no root at all is a WARNING - the registry is informational",
          not f and len(w) == 1 and "no 'root'" in w[0], repr((f, w)))
    f, w = M.validate_registry({"api": {"root": "/Users/me/proj/services/api"}})
    check("g8 an absolute root is a FINDING: it cannot resolve in a second clone",
          len(f) == 1 and "absolute" in f[0] and w == [], repr((f, w)))
    f, w = M.validate_registry({"api": {"root": "C:/proj/api"}})
    check("g9 ...including the Windows spelling, which has no leading slash",
          len(f) == 1 and "absolute" in f[0] and w == [], repr((f, w)))
    f, w = M.validate_registry({"api": {"root": "../sibling"}})
    check("g10 a root leaving the project directory is a finding",
          len(f) == 1 and "'..'" in f[0] and w == [], repr((f, w)))
    f, w = M.validate_registry({"api": {"root": "services/../../x"}})
    check("g10b ...and so is a '..' segment anywhere in it",
          len(f) == 1 and "'..'" in f[0], repr((f, w)))
    # The allow side of g8-g10b: a name that merely contains dots, and a root
    # with a colon past the drive position, are ordinary relative paths.
    f, w = M.validate_registry({"api": {"root": "services/..api/v1.2/a:b"},
                                "web": {"root": "./apps/web"}})
    check("g10c a relative root with dots inside a segment is accepted",
          f == [] and w == [], repr((f, w)))
    _, w = M.validate_registry({"api": {"root": "a", "reviewskill": "x"}})
    check("g11 a miscased key warns rather than being a reviewer that never runs",
          len(w) == 1 and "unknown key" in w[0], repr(w))
    f, _ = M.validate_registry({"api": {"root": "a", "skills": "one-skill"}})
    check("g12 a bare string where the skills ARRAY goes is a finding - it would "
          "otherwise load one skill per character", len(f) == 1 and "skills" in f[0],
          repr(f))
    f, _ = M.validate_registry({"api": {"root": "a", "skills": ["ok", ""]}})
    check("g13 an empty skill name in the array is a finding", len(f) == 1, repr(f))
    f, _ = M.validate_registry({"api": {"root": "a", "description": 3}})
    check("g14 a non-string description is a finding", len(f) == 1, repr(f))
    f, _ = M.validate_registry({"api": {"reviewSkill": None, "root": "a"}})
    check("g15 ...but an explicitly null reviewSkill is legal - it is how an area "
          "says 'tests are the signer here'", not f, repr(f))
    f, _ = M.validate_registry({"  ": {"root": "a"}})
    check("g16 a blank tag name is a finding", len(f) == 1, repr(f))
    _, w = M.validate_registry({" api": {"root": "a"}})
    check("g17 a padded tag warns, since it is MATCHED trimmed and would otherwise "
          "look unregistered", len(w) == 1 and "whitespace" in w[0], repr(w))
    check("g18 validation never raises on hostile shapes",
          M.validate_registry({"a": None})[0] and M.validate_registry("x")[0])

    # --- roots on disk -----------------------------------------------------------
    # The project directory is the PLUGIN directory - `scripts` below has to
    # resolve as a real one. Named off `_harness.SCRIPTS_DIR` rather than off this
    # file, which sits in `tests/`; see the module docstring.
    here = _harness.SCRIPTS_DIR
    man = {"meta": {"areas": {"here": {"root": "scripts"},
                              "gone": {"root": "no/such/dir"},
                              "unstated": {"description": "no root"}}}}
    miss = M.missing_roots(man, os.path.dirname(here))
    check("d1 a root that is not a directory is reported, one that is is not, and "
          "an area with no root is skipped rather than called missing",
          miss == [("gone", "no/such/dir")], repr(miss))

    # --- deleting a section of orchestrator.md turns a named case red ------------
    # The measurement this block answers: each of the document's `##` sections was
    # deleted in turn and the whole gate set run, and NOT ONE deletion was
    # noticed. A check that read a sentence appearing twice in the file survived
    # every one of them, which is why these anchors are SECTION-scoped.
    #
    # `a1` is the live claim; `a2`-`a5` are the four repairs it can report, each
    # driven on a FIXTURE tree so they keep working when the real document
    # changes. `a6`/`a7` are the coverage declaration, checked in both
    # directions - a list of exemptions that only grows is the shape this whole
    # block replaces.
    live = M.claim_drift()
    check("oa1 THE LIVE CLAIM: every anchored claim in reference/orchestrator.md "
          "is stated by the section that owns it, with the value the CODE says - "
          "%r" % (live,), live == [])
    cov = M.anchor_coverage()
    check("oa2 ...and the document really was read: %d '## ' section(s) found "
          "and %d anchored. A splitter that stopped matching would make oa1 an "
          "empty set agreeing with itself, which is exactly what a "
          "whole-document check was already doing here"
          % (len(cov["sections"]), len(cov["anchored"])),
          len(cov["sections"]) > 1 and len(cov["anchored"]) > 1
          and len(cov["anchored"]) <= len(cov["sections"]), repr(cov["sections"]))
    # The document side is a FIXTURE STRING and the code side stays the real
    # tree, which is the whole point of `claim_drift(text=...)`: a fixture tree
    # holding both would report every row as "the code moved" and the document
    # cases would pass for the wrong reason. Measured - the first version of
    # these cases did exactly that.
    real = os.path.join(_harness.SCRIPTS_DIR, os.pardir, M._ORCHESTRATOR)
    with open(real, "r", encoding="utf-8") as fh:
        body = fh.read()
    cut = M.doc_sections(body)
    names = [n for n, _b in cut]
    killed = "Concurrency lock"
    kept = "\n".join(["## %s\n%s" % (n, b) for n, b in cut if n != killed])
    after = M.claim_drift(text=kept)
    check("oa3 DELETING A SECTION IS A FINDING, and it names the section: "
          "cutting '## %s' out reports every claim anchored to it rather than "
          "passing because the rest of the document is intact. This is the "
          "same measurement taken above - each section was deleted in turn and "
          "not one deletion was noticed by anything" % killed,
          killed in names
          and [c for c, p in after if c.startswith("lock-exit")]
          and all("nowhere to live" in p for c, p in after
                  if c.startswith("lock-exit")), repr(after))
    # ...and the SECOND direction: the CODE moves, the document does not. This is
    # the half a presence assertion cannot reach, and the reason every row reads
    # a literal out of the module rather than trusting one written here.
    renum = M.claim_drift(text=body.replace("| **3** | held by a **live** run |",
                                            "| **7** | held by a **live** run |"))
    check("oa4 ...and so is the document stating a value the CODE does not: "
          "renumbering the lock's live-holder exit in the table alone is caught, "
          "because the row reads `_locks.py` and compares. Delete the comparison "
          "and this is the case that goes red",
          any(c == "lock-exit-live" and "does not state" in p
              for c, p in renum), repr(renum))
    # THE FLOOR UNDER EVERY MUTATION CASE ABOVE AND BELOW: the fixture door is
    # the same door. oa3, oa4, oa6, oa7, oa12 and oa33 all hand the document in
    # as `text`, and if that parameter took a different path through the function
    # than the file does, every one of them would be testing something the live
    # claim never runs. Handing in the real bytes must produce the real verdict.
    # (The over-fire direction - a row that reports regardless of what it read -
    # is oa1: an unconditional row makes the LIVE claim red, so it needs no case
    # of its own, and one asserting it here would be oa1 spelled twice.)
    check("oa5 the fixture door is the same door: handing the real document in "
          "as `text` gives the same verdict as reading it off disk, which is "
          "what makes every mutation case above a test of the live check",
          M.claim_drift(text=body) == M.claim_drift() == [],
          repr((M.claim_drift(text=body), M.claim_drift())))
    extra = body + "\n## Frobnication\n\nSomething new nobody anchored.\n"
    check("oa6 a NEW section with no anchor and no declared reason is a finding "
          "- a section in neither set is the silent drift this check exists to "
          "catch, and arriving quietly is how a document accumulates it",
          any(c == "Frobnication" and "neither set" in p
              for c, p in M.claim_drift(text=extra)),
          repr(M.claim_drift(text=extra)))
    trimmed = "\n".join(["## %s\n%s" % (n, b) for n, b in cut
                         if n not in M.UNANCHORED_SECTIONS])
    check("oa7 ...and a DECLARED unanchored section that is gone (or has since "
          "been anchored) is a stale row, so the exemption list shrinks by being "
          "deleted rather than by going quiet",
          any("declared unanchored" in p
              for _c, p in M.claim_drift(text=trimmed)),
          repr(M.claim_drift(text=trimmed)))
    check("oa8 ...and every declared exemption carries a REASON long enough to "
          "be one: a label would let a section be exempted without anyone "
          "saying what would have to be built to anchor it",
          bool(M.UNANCHORED_SECTIONS)
          and all(len(why) >= 120 for why in M.UNANCHORED_SECTIONS.values()),
          repr(sorted((n, len(w)) for n, w in M.UNANCHORED_SECTIONS.items())))
    # THE VERB REFERENCE IS SCANNED TOO. The prose the command bodies shed moved
    # into a shipped reference no claim row anchors in, so it is in `ANCHOR_DOCS`
    # and its sections are declared against IT: a new section there is a finding,
    # a declaration whose section left that file is stale against that file, and
    # neither is judged against the orchestrator's sections.
    _vdoc = getattr(M, "_VERBS_IN_FULL", None)
    _vreal = M.anchor_coverage(doc=_vdoc) if _vdoc else {}
    check("oa38 `reference/verbs-in-full.md` is one of the documents the anchor "
          "scan reads, every `## ` section it holds is declared against it, and "
          "none of those declarations reads as stale for the orchestrator: %r"
          % (_vreal,),
          bool(_vdoc) and _vdoc in M.ANCHOR_DOCS
          and len(_vreal.get("sections") or []) >= 4
          and _vreal.get("undeclared") == [] and _vreal.get("stale_declarations") == []
          and M.anchor_coverage()["stale_declarations"] == [])
    if _vdoc:
        _vsecs = [(n, "") for n in _vreal.get("sections") or []]
        _vnew = M.anchor_coverage(sections=_vsecs + [("A new verb", "")], doc=_vdoc)
        _vgone = M.anchor_coverage(sections=_vsecs[1:], doc=_vdoc)
        _vorch = M.anchor_coverage(sections=[("Reporting", "")]
                                   + [(n, "") for n in _vreal.get("sections") or []],
                                   doc=M._ORCHESTRATOR)
    else:
        _vnew = _vgone = _vorch = {}
    check("oa39 ...and the scan is per document in both directions: a new section "
          "of the verb reference is undeclared, one whose section left it is a "
          "stale declaration THERE, and a verb-reference section pasted into the "
          "orchestrator is undeclared there rather than covered by a row that "
          "names the other file: %r" % ((_vnew.get("undeclared"),
                                          _vgone.get("stale_declarations"),
                                          _vorch.get("undeclared")),),
          _vnew.get("undeclared") == ["A new verb"]
          and len(_vgone.get("stale_declarations") or []) == 1
          and sorted(_vorch.get("undeclared") or [])
          == sorted(_vreal.get("sections") or ["?"]))
    empty = M.claim_drift(text="no sections at all, just prose\n")
    check("oa9 a document with no '## ' at all is ONE finding about the SCAN, "
          "not a clean run and not a wall of findings about the document - an "
          "empty section list must never read as 'nothing wrong'",
          len(empty) == 1 and "no '## ' sections found" in empty[0][1],
          repr(empty))
    check("oa10 an unreadable document is a finding rather than a clean answer - "
          "the reason `_read` returns "
          "None instead of the empty string that satisfies every `not in`",
          [r for r in M.claim_drift(_harness.SCRIPTS_DIR)
           if "unreadable" in str(r[1])],
          repr(M.claim_drift(_harness.SCRIPTS_DIR)[:2]))
    # A row whose CODE side has moved must be a finding too, not a pass: the
    # basis is gone, and a row with no basis making no claim is the shape
    # `CONTRIBUTING.md`'s cost example forbids.
    _saved = M.CLAIM_ANCHORS
    try:
        M.CLAIM_ANCHORS = (("gone-fact", "Concurrency lock", "value",
                            os.path.join("scripts", "governance", "_locks.py"),
                            r"NO_SUCH_CONSTANT\s*=\s*(\d+)", "", "| %s |"),)
        moved = M.claim_drift(text=body)
        check("oa11 a row whose CODE no longer carries the fact it is anchored "
              "to is a FINDING, not a pass. Without this the way to silence any "
              "row is to delete the constant it reads, which is a direction "
              "this document has already rotted in",
              any(c == "gone-fact" and "no longer carries the fact" in p
                  for c, p in moved), repr(moved))
    finally:
        M.CLAIM_ANCHORS = _saved
    # --- second pass: the two things a review found this block claiming --------
    # 1. A LIST CLAIM. `## Keeping a failed run's record` names the evidence
    #    statuses a run can strand, and that list went stale inside the very
    #    change that added these anchors: the section was anchored, but only by a
    #    row reading a check NAME, so `claim_drift` was blind to the list -
    #    the same class of gap, in the very commit meant to close it.
    check("oa13 the evidence vocabulary is DERIVED from the enum that owns it, "
          "not restated: every member of `_status_facts.NO_SIGN_OFF_EVIDENCE` is "
          "named by the section, and every word the section names is a member",
          not [p for c, p in M.claim_drift()
               if c == "audit-state-statuses"],
          repr([p for c, p in M.claim_drift() if c == "audit-state-statuses"]))
    # DROPS THE NEWEST MEMBER, and one member rather than three: the previous
    # spelling anchored on the whole head of the list, so adding `gate-mutated` to
    # the section - the very edit this anchor exists to force - stopped the
    # mutation landing and the case reported an empty finding list instead of
    # going red for a reason. A one-member drop is also the real shape: a word
    # joins the enum and the document is updated everywhere except here.
    _gained = body.replace("`gate-mutated`, ", "")
    check("oa14 ...and a member the section STOPS naming is a finding, which is "
          "the direction that was blind - a status the code produces and the "
          "orchestrator has never heard of",
          any(c == "audit-state-statuses" and "does not name it" in p
              for c, p in M.claim_drift(text=_gained)),
          repr(M.claim_drift(text=_gained)))
    # THE INVENTED WORD IS INVENTED ON PURPOSE, and it did not start that way:
    # this case was written against `gate-mutated`, which was in no enum on the
    # branch that wrote it and IS one here, so the case broke on the merge that
    # added the member. A fixture naming a real-but-absent word tests the rule
    # only until somebody implements that word. `never-a-status` cannot become a
    # member, so the case survives every future addition to the enum.
    _invented = body.replace("`could-not-run`\nevidence can sit",
                             "`could-not-run` and `never-a-status`\n"
                             "evidence can sit")
    check("oa15 ...and a word the section names that the enum does NOT have is "
          "also a finding. This is the half that stops a status being written "
          "into the prose before the code produces it, which this document has "
          "already been caught doing",
          any(c == "audit-state-statuses" and "no such member" in p
              for c, p in M.claim_drift(text=_invented)),
          repr(M.claim_drift(text=_invented)))
    # --- the fixed lock names, read from the tuple that owns them --------------
    # `## Concurrency lock` once said "the two tiers" while `_locks.FIXED_NAMES`
    # had grown a member the sentence never learned, and the build guide copied
    # the same stale count. The repair reads the tuple instead of writing a
    # corrected number, so a name added to or dropped from it moves this row
    # rather than leaving a second document to catch by hand.
    check("oa30 the fixed lock names are DERIVED from `_locks.FIXED_NAMES`, not "
          "restated: every member the tuple holds is named by the section, and "
          "every name the section calls fixed is a member of the tuple",
          not [p for c, p in M.claim_drift() if c == "lock-fixed-names"],
          repr([p for c, p in M.claim_drift() if c == "lock-fixed-names"]))
    _dropped_usage = body.replace("`index` and `usage` are the fixed\nnames;",
                                  "`index` is the fixed\nname;")
    check("oa31 ...and a name the tuple holds that the section stops naming is "
          "a finding - the direction this very section rotted in once, before "
          "this row existed to catch it",
          _dropped_usage != body
          and any(c == "lock-fixed-names" and "does not name it" in p
                  for c, p in M.claim_drift(text=_dropped_usage)),
          repr([p for c, p in M.claim_drift(text=_dropped_usage)
                if c == "lock-fixed-names"]))
    _invented_lock = body.replace(
        "`index` and `usage` are the fixed\nnames;",
        "`index`, `usage` and `worktree` are the fixed\nnames;")
    check("oa32 ...and a name the section adds that the tuple does not hold is "
          "a finding too - a lock nothing in the library issues, printed as "
          "though `valid_name` would accept it",
          _invented_lock != body
          and any(c == "lock-fixed-names" and "no such member" in p
                  for c, p in M.claim_drift(text=_invented_lock)),
          repr([p for c, p in M.claim_drift(text=_invented_lock)
                if c == "lock-fixed-names"]))
    # --- the third place is a `##` section, so the scan reads it ---------------
    # `doc_sections` splits on `## ` alone, so a section written one level
    # deeper is body text of whatever `##` precedes it: no anchor can name it and
    # coverage cannot report it undeclared. The section once sat at that depth.
    # The words `full_status` answers with are read off `_manifest_vocab`'s
    # constants, so the section is anchored to the code it describes.
    check("oa34 `## The third place` is a section the anchor scan reads, and "
          "the words it says `full_status` answers with are exactly the "
          "`FULL_STATUS_*` constants `_manifest_vocab` spells them with",
          "The third place" in M.anchor_coverage()["anchored"]
          and not [p for c, p in M.claim_drift()
                   if c == "full-status-words"],
          repr([p for c, p in M.claim_drift() if c == "full-status-words"]))
    _demoted = body.replace("\n## The third place\n", "\n### The third place\n")
    check("oa35 ...and demoting that heading back under the section before it "
          "is a finding, not a quiet exit from the scan",
          _demoted != body
          and any(c == "full-status-words" and "no single '## The third place"
                  in p for c, p in M.claim_drift(text=_demoted)),
          repr([p for c, p in M.claim_drift(text=_demoted)
                if c == "full-status-words"]))
    _dropped_word = body.replace("`unknown` or `not_declared`",
                                 "or `unknown`")
    check("oa36 ...and a word `full_status` can answer with that the section "
          "stops naming is a finding - a verdict a surface prints that this "
          "document never explained",
          _dropped_word != body
          and any(c == "full-status-words" and "'not_declared'" in p
                  and "does not name it" in p
                  for c, p in M.claim_drift(text=_dropped_word)),
          repr([p for c, p in M.claim_drift(text=_dropped_word)
                if c == "full-status-words"]))
    # The row reads the run of string constants ABOVE `FULL_STATUS = (`, not the
    # tuple itself, which holds names. This case is what ties the two: a member
    # dropped from the tuple, or one defined away from that run and added to the
    # tuple, makes the row's parse and the tuple disagree.
    _fs_row = [r for r in M.LIST_ANCHORS if r[0] == "full-status-words"][0]
    _fs_src, _fs_err = M._read(os.path.join(M._output.PLUGIN_ROOT, _fs_row[2]))
    _fs_match = (re.search(_fs_row[3], _fs_src, re.S)
                 if _fs_err is None else None)
    _fs_parsed = (set(re.findall(r'"([^"]+)"', _fs_match.group(1)))
                  if _fs_match else set())
    check("oa37 the words the `full-status-words` row parses out of "
          "`_manifest_vocab.py` are exactly the members of "
          "`_manifest_vocab.FULL_STATUS`, so the run it reads cannot drift from "
          "the tuple every surface answers with",
          bool(_fs_parsed) and _fs_parsed == set(_manifest_vocab.FULL_STATUS),
          "parsed=%r tuple=%r err=%r"
          % (sorted(_fs_parsed), sorted(_manifest_vocab.FULL_STATUS), _fs_err))
    # --- the clause a five-claim section was not holding ------------------------
    # `## Phase sign-off` told the reader `/audit:task scope` refuses a `done`
    # task, and a prior fix had already reversed that: driven on one fixture with
    # only the status changed, the released v2.2.0 exits 2 and this tree exits 0
    # having widened `files`. The ADVICE survived - a finding in an undeclared
    # file still wants a new task, because the widening settles the index and
    # records no new work - so a reader checks the reasoning, finds it sound, and
    # never re-checks the clause under it. The section was already anchored
    # several claims deep and not one of them read that sentence, which is what a
    # per-SECTION coverage figure actually buys; `_areas.py --coverage` prints the
    # per-claim answer.
    #
    # THE SECTION NOW LIVES IN `reference/phase-signoff.md`, not in `orchestrator.md`
    # — split into its own file so a command that never signs a phase off does not
    # read it — so `body` — orchestrator's own text — no longer carries it and
    # cases below build a SCRATCH plugin root instead: the real `orchestrator.md`
    # (so `claim_drift`'s own-sections bailout never fires), a `phase-signoff.md` of
    # the case's choosing, and the real `audit-task.py` unless a case mutates it.
    def _pso_scratch(pso_text, verb_src=None):
        root = tempfile.mkdtemp(prefix="areas-phase-signoff-")
        orch_dir = os.path.join(root, os.path.dirname(M._ORCHESTRATOR))
        os.makedirs(orch_dir)
        with open(os.path.join(_harness.SCRIPTS_DIR, os.pardir, M._ORCHESTRATOR),
                  "r", encoding="utf-8") as fh:
            orch_real = fh.read()
        with open(os.path.join(root, M._ORCHESTRATOR), "w",
                  encoding="utf-8") as fh:
            fh.write(orch_real)
        with open(os.path.join(root, M._PHASE_SIGNOFF), "w",
                  encoding="utf-8") as fh:
            fh.write(pso_text)
        if verb_src is None:
            with open(os.path.join(_harness.SCRIPTS_DIR, "manifest",
                                   "audit-task.py"), "r", encoding="utf-8") as fh:
                verb_src = fh.read()
        verb_rel = os.path.join("scripts", "manifest", "audit-task.py")
        os.makedirs(os.path.join(root, os.path.dirname(verb_rel)))
        with open(os.path.join(root, verb_rel), "w", encoding="utf-8") as fh:
            fh.write(verb_src)
        return root

    with open(os.path.join(_harness.SCRIPTS_DIR, os.pardir, M._PHASE_SIGNOFF),
              "r", encoding="utf-8") as fh:
        pso_body = fh.read()

    check("oa20 the statuses `scope` REFUSES are read out of the verb, not "
          "restated beside it: `## Phase sign-off` names every status the guard "
          "in `_locked_scope` turns away, and every status it names is one",
          not [p for c, p in M.claim_drift()
               if c == "scope-refusal-statuses"],
          repr([p for c, p in M.claim_drift()
                if c == "scope-refusal-statuses"]))
    # THIS DOCUMENT ITSELF ROTTED THIS WAY ONCE: it named a status the verb does
    # not refuse. One word swapped inside the anchored sentence, which is the
    # smallest edit that reproduces the fault.
    _refused_wrong = pso_body.replace(
        "that refusal narrowed to `cancelled` alone,",
        "that refusal narrowed to `done` alone,")
    _scratch21 = _pso_scratch(_refused_wrong)
    try:
        _drift21 = M.claim_drift(plugin_root=_scratch21)
        check("oa21 ...and naming a status the verb does NOT refuse is a finding in "
              "both halves at once - the word the code has no member for, and the "
              "member the section stopped naming. This is exactly the shape a "
              "released version once shipped: the clause read `done` while the code "
              "refused only `cancelled`",
              _refused_wrong != pso_body
              and any(c == "scope-refusal-statuses" and "no such member" in p
                      for c, p in _drift21)
              and any(c == "scope-refusal-statuses" and "does not name it" in p
                      for c, p in _drift21),
              repr([p for c, p in _drift21 if c == "scope-refusal-statuses"]))
    finally:
        shutil.rmtree(_scratch21, ignore_errors=True)
    # ...and the WHOLE clause put back the way it read before this fix, which is
    # the mutation a reverting edit would actually make. It takes the marker with
    # it, so the finding is about the list no longer being locatable rather than
    # about a member - a reworded mechanism is a mechanism somebody has to
    # re-check.
    _pre_f303 = pso_body.replace(
        "It no longer refuses a finished\n   task — that refusal narrowed to "
        "`cancelled` alone,\n   and a `done` task will take a widening",
        "It refuses a `done` task on purpose, and every task is `done` by the "
        "time you are reading this step")
    _scratch22 = _pso_scratch(_pre_f303)
    try:
        _drift22 = M.claim_drift(plugin_root=_scratch22)
        check("oa22 ...and reverting the clause to a sentence a prior fix had "
              "already falsified is a finding too, because it takes the anchored "
              "mechanism with it: the list can no longer be located, which is the "
              "repair rather than a member to add",
              _pre_f303 != pso_body
              and any(c == "scope-refusal-statuses" and "cannot be located" in p
                      for c, p in _drift22),
              repr([p for c, p in _drift22 if c == "scope-refusal-statuses"]))
    finally:
        shutil.rmtree(_scratch22, ignore_errors=True)
    # THE OTHER DIRECTION, AND THE ONE A DOCUMENT CASE CANNOT REACH: the VERB
    # changes under a correct document. The row is repointed at a guard in the
    # same file that really does refuse two statuses - `cancel`'s - so the
    # comparison is driven against real bytes rather than a hand-written pair.
    # Widening `scope`'s refusal back over `done` is what this simulates, and it
    # must be reported as the member the section never learned.
    _saved_lists = M.LIST_ANCHORS
    _scratch23 = _pso_scratch(pso_body)
    try:
        M.LIST_ANCHORS = tuple(
            row if row[0] != "scope-refusal-statuses"
            else (row[0], row[1], row[2],
                  r'if status in \(([^)]*)\):\s*\n'
                  r'\s*# Terminal is terminal',
                  row[4])
            for row in _saved_lists)
        _widened = M.claim_drift(plugin_root=_scratch23)
        check("oa23 ...and a VERB that starts refusing a status the document "
              "does not name is a finding under a document nobody touched. "
              "Without this half the anchor only ever watches the prose, which "
              "lets a reversed guard leave the prose clause standing unnoticed",
              any(c == "scope-refusal-statuses" and "'done'" in p
                  and "does not name it" in p for c, p in _widened),
              repr([p for c, p in _widened
                    if c == "scope-refusal-statuses"]))
    finally:
        M.LIST_ANCHORS = _saved_lists
        shutil.rmtree(_scratch23, ignore_errors=True)
    # --- the window this row searches, and what bounds it -----------------------
    # THE PATTERN USED TO BE UNBOUNDED - `.*?` under `re.S` - and the shape it
    # anchors on is not unique to the verb it names: a status test beside an
    # `out(` prefix is ordinary code here, where the row above it anchors on a
    # constant NAME that occurs once. So deleting `_locked_scope`'s refusal did
    # not report a deleted refusal. The scan read past the end of the function,
    # latched onto `retarget`'s guard further down the file, and told the reader
    # `## Phase sign-off` fails to name `done` - a status `scope` no longer
    # refuses at all, sending the repair to the document. `_list_anchor_drift`
    # already carried the branch that is right for a deleted guard and the
    # window made it unreachable.
    #
    # DRIVEN ON THE REAL BYTES with the status test neutralised, which is the
    # smallest edit that takes the shape out of the function and leaves
    # everything below it standing. A hand-written verb here would be a fixture
    # that agrees with whichever pattern wrote it.
    #
    # THE WITNESS BELOW THE FUNCTION IS THE VERB'S OWN GUARD, MOVED. The shape
    # the unbounded scan slid onto used to be `retarget`'s refusal further down
    # the file; that one now reads the DERIVED phase status and no longer
    # carries the shape, so no guard below `_locked_scope` did - and the two
    # cases below went green under either pattern, which is the day the comment
    # beside `oa27` said would come. The scope guard's own statement is appended
    # after the last function instead: real bytes, in the position an unbounded
    # scan reaches and a bounded one cannot.
    with open(os.path.join(_harness.SCRIPTS_DIR, "manifest", "audit-task.py"),
              "r", encoding="utf-8") as fh:
        _verb_src = fh.read()
    _guard_test = '    if node.get("status") == "cancelled":\n'
    _g_at = _verb_src.find(_guard_test)
    _g_end = _verb_src.find("% (tid,))\n", _g_at) + len("% (tid,))\n")
    _witness = ("\n\ndef _moved_scope_guard(node, tid, out):\n"
                + _verb_src[_g_at:_g_end] + "        return 2\n")
    _blinded = _verb_src.replace(_guard_test, "    if False:\n") + _witness
    _scratch = _pso_scratch(pso_body, verb_src=_blinded)
    try:
        _gone = [p for c, p in M.claim_drift(plugin_root=_scratch)
                 if c == "scope-refusal-statuses"]
        check("oa26 a DELETED guard is reported as a deleted guard: with the "
              "status test gone from `_locked_scope`, the row says the file no "
              "longer carries the vocabulary it is anchored to and says nothing "
              "about a member. An unbounded scan used to read the NEXT verb's "
              "guard instead and blame the document for not naming a status "
              "`scope` had stopped refusing",
              _verb_src.count(_guard_test) == 1 and _g_at > 0
              and _g_end > _g_at and _blinded != _verb_src
              and any("no longer carries the vocabulary" in p for p in _gone)
              and not any("does not name it" in p or "no such member" in p
                          for p in _gone),
              repr(_gone))
        # ...and the case above is DISCRIMINATING rather than green by luck. The
        # guard spelling here is derived from the row's own pattern instead of
        # copied, so it cannot drift from what it claims to compare, and it must
        # still find a match in these same bytes: the deletion case only proves
        # a bound while there is something below the function for an unbounded
        # scan to slide onto, and the day `retarget`'s guard moves it would go
        # green under either pattern.
        _pat = [r[3] for r in M.LIST_ANCHORS
                if r[0] == "scope-refusal-statuses"][0]
        _loose = _pat.replace(r"(?:(?!\n\S).)*?", ".*?")
        check("oa27 ...and the bound is what makes that true: the UNBOUNDED "
              "spelling of this very row still matches those bytes, further "
              "down the file, where the bounded one does not match at all. A "
              "proof of a bound has to show the two patterns disagreeing on one "
              "input",
              _loose != _pat
              and re.search(_loose, _blinded, re.S) is not None
              and re.search(_pat, _blinded, re.S) is None,
              repr((_loose != _pat,
                    bool(re.search(_loose, _blinded, re.S)),
                    bool(re.search(_pat, _blinded, re.S)))))
    finally:
        shutil.rmtree(_scratch, ignore_errors=True)
    # --- an empty vocabulary is a finding about the SCAN -----------------------
    # A pattern can match and still parse to nothing - the enum is emptied, or a
    # capture is narrowed to a group that no longer holds a member - and an empty
    # set agrees with EVERY document, so the set difference both directions of
    # this row rest on reports a clean answer over nothing at all. That refusal
    # was written before either list row and had no case, which is the shape
    # `no-silent-pass` calls a filter narrowing to nothing and reading as "all
    # clear". It is load-bearing in more places now that a second row leans on
    # it.
    #
    # THE FIXTURE IS THE ENUM EMPTIED, on the real module's bytes, by a
    # substitution rather than a rewritten line - so it survives the declaration
    # being reformatted, and it asserts that it landed. `audit-state-statuses` is
    # the row it is driven through because its capture CAN come back empty;
    # `scope-refusal-statuses` cannot be reached this way at all, since its group
    # requires a quoted member to match in the first place.
    _facts_rel = os.path.join("scripts", "status", "_status_facts.py")
    with open(os.path.join(_harness.SCRIPTS_DIR, "status", "_status_facts.py"),
              "r", encoding="utf-8") as fh:
        _facts_src = fh.read()
    _emptied = re.sub(r"(NO_SIGN_OFF_EVIDENCE = frozenset\(\{)[^}]*(\})",
                      r"\1\2", _facts_src, count=1)
    _scratch = tempfile.mkdtemp(prefix="areas-code-side-")
    try:
        os.makedirs(os.path.join(_scratch, os.path.dirname(_facts_rel)))
        with open(os.path.join(_scratch, _facts_rel), "w",
                  encoding="utf-8") as fh:
            fh.write(_emptied)
        _void = [p for c, p in M.claim_drift(plugin_root=_scratch, text=body)
                 if c == "audit-state-statuses"]
        check("oa28 an enum that parses to an EMPTY vocabulary is a finding "
              "about the scan, not a clean answer: the row says so and reports "
              "no member, where blinding that refusal turns every word the "
              "section names into 'a status the code does not produce' - a wall "
              "of findings against a document nobody touched, pointing at the "
              "wrong side",
              _emptied != _facts_src
              and "NO_SIGN_OFF_EVIDENCE = frozenset({})" in _emptied
              and any("EMPTY vocabulary" in p for p in _void)
              and not any("no such member" in p for p in _void),
              repr(_void))
    finally:
        shutil.rmtree(_scratch, ignore_errors=True)
    # THE SECOND DIRECTION, and it is the case that looks vacuous: it asserts a
    # vocabulary that HAS members produces no empty-set finding, which is true of
    # the code before that refusal existed. It is the only case that fails when
    # the refusal is made unconditional, and an unconditional one would report
    # every list row on every run - so it stays, with this comment saying which
    # mutation it is here for.
    check("oa29 ...and it stays quiet on a vocabulary that has members: the "
          "live rows report no empty-set finding at all. Make that refusal "
          "unconditional and this is the case that goes red - the direction the "
          "case above cannot see",
          not [p for c, p in M.claim_drift() if "EMPTY vocabulary" in p],
          repr([r for r in M.claim_drift() if "EMPTY vocabulary" in r[1]]))
    # --- coverage is derived from EVERY anchor table, not just the first -------
    # `## Phase sign-off` lives in `_PHASE_SIGNOFF` now, so its coverage is asked
    # of THAT document; `## Keeping a failed run's record` stayed in the
    # orchestrator and is asked with the default `doc`.
    _claims = M.anchor_coverage()["claims"]
    _pso_claims = M.anchor_coverage(doc=M._PHASE_SIGNOFF)["claims"]
    _sign_off = [n for n in _pso_claims if n.startswith("Phase sign-off")]
    _failed_run = [n for n in _claims if n.startswith("Keeping a failed run")]
    check("oa24 the coverage table counts a LIST row as the anchor it is: both "
          "vocabularies show up under the section that carries them. Reading "
          "only `CLAIM_ANCHORS` showed `## Keeping a failed run's record` with "
          "one claim while it carried two",
          len(_sign_off) == 1 and len(_failed_run) == 1
          and "scope-refusal-statuses" in _pso_claims[_sign_off[0]]
          and "audit-state-statuses" in _claims[_failed_run[0]],
          repr((_pso_claims, _claims)))
    _saved_lists, _saved_claims = M.LIST_ANCHORS, M.CLAIM_ANCHORS
    try:
        M.LIST_ANCHORS = (("frob-vocab", "Frobnication",
                           os.path.join("scripts", "status",
                                        "_status_facts.py"),
                           r"NO_SIGN_OFF_EVIDENCE\s*=\s*frozenset\(\{([^}]*)\}",
                           "the statuses this section names"),)
        _frob = body + ("\n## Frobnication\n\nAnchored by a list row alone. "
                        "So `blocked`\nthe statuses this section names\n")
        check("oa25 ...and a section anchored ONLY by a list row is anchored: it "
              "shows in the coverage and is NOT reported as being in neither "
              "set. The consequence of the narrower read had not happened yet, "
              "which is the cheap moment to close it - a finding against a "
              "section that IS anchored is the worst kind of false one",
              "Frobnication" in M.anchor_coverage(text=_frob)["anchored"]
              and not [p for c, p in M.claim_drift(text=_frob)
                       if c == "Frobnication" and "neither set" in p],
              repr([r for r in M.claim_drift(text=_frob)
                    if r[0] in ("Frobnication", "frob-vocab")]))
    finally:
        M.LIST_ANCHORS, M.CLAIM_ANCHORS = _saved_lists, _saved_claims
    # 2. THE STRENGTH DECLARATION. The block comment said every row derives a
    #    value from the code; a review measured that seven did not. Declaring the
    #    strength is worth nothing unless the declaration is checked, so it is.
    check("oa16 every row's DECLARED strength is one it can deliver: a 'value' "
          "row captures a group that can match something else and substitutes "
          "it, a 'presence' row asserts a fixed shape, a 'pinned' row names no "
          "module. This is what stops the block comment over-claiming again",
          M._strength_mismatches() == [], repr(M._strength_mismatches()))
    _saved_rows = M.CLAIM_ANCHORS
    try:
        M.CLAIM_ANCHORS = tuple(
            (row[0], row[1], "value", row[3], row[4], row[5], row[6])
            if row[2] == "presence" else row for row in _saved_rows)
        check("oa17 ...and a presence row RELABELLED 'value' is a finding, "
              "because its capture is a literal spelled inside its own pattern "
              "and a group that can only match itself derives nothing. That is "
              "the exact over-claim, caught by name",
              [c for c, p in M._strength_mismatches()
               if "derives nothing" in p],
              repr(M._strength_mismatches()[:2]))
        M.CLAIM_ANCHORS = tuple(
            (row[0], row[1], "presence", row[3], row[4], row[5], row[6])
            if row[2] == "value" else row for row in _saved_rows)
        check("oa18 ...and the other direction: a value row relabelled "
              "'presence' is a finding too, so the strengths cannot be made to "
              "agree by weakening every claim",
              [c for c, p in M._strength_mismatches()
               if "should claim it" in p],
              repr(M._strength_mismatches()[:2]))
    finally:
        M.CLAIM_ANCHORS = _saved_rows
    check("oa19 the capture reader tells a varying group from a literal one - "
          "that distinction is the whole basis of oa16, and reading it wrong in "
          "either direction relabels every row",
          M._capture_source(r'X\s*=\s*"([^"]+)"') == '[^"]+'
          and M._capture_source(r'"(GATE MUTATED THE TREE)') ==
          "GATE MUTATED THE TREE"
          and M._capture_source(r"(?:not a capture)") is None
          and M._capture_source(r"A(B(C))") == "B(C)",
          repr((M._capture_source(r'X\s*=\s*"([^"]+)"'),
                M._capture_source(r"(?:not a capture)"),
                M._capture_source(r"A(B(C))"))))
    # THE SLICE STARTS AT THE ANCHOR, and this is the case that says so - NOT
    # that its width is bounded, which is a separate claim and oa33 below is
    # the one that makes it. `## Preflight` states two defaults in the same
    # shape - `(default main)` for the development branch, `(default audit)`
    # for the branch prefix - and `meta.developmentBranch`'s own bullet comes
    # FIRST in the section, before `meta.branchPrefix`'s. Planting the decoy
    # there puts it BEHIND the anchor this row searches from, so a forward
    # slice can never reach it at any width: what this proves is that the
    # slice begins where the context match is found, not that it stops
    # somewhere short of the section's end.
    laundered = body.replace(
        "prefix for per-phase branches (default `audit`)",
        "prefix for per-phase branches (default `qa`)").replace(
        "- `meta.developmentBranch` —",
        "- Somewhere else entirely, mentioning (default `audit`) in passing.\n"
        "- `meta.developmentBranch` —")
    check("oa12 a decoy planted BEHIND the anchor is unreachable regardless of "
          "width - the slice runs FORWARD from `meta.branchPrefix`, so a value "
          "written in the earlier, neighbouring bullet can never satisfy this "
          "row's claim",
          "(default `qa`)" in laundered
          and any(c == "branch-prefix-default" and "does not state" in p
                  for c, p in M.claim_drift(text=laundered)),
          repr(M.claim_drift(text=laundered)))
    # THE WIDTH ITSELF, which oa12 does not pin. Here the decoy sits AFTER
    # `meta.branchPrefix` instead of before it - deep enough into the same
    # section that the shipped `_CLAIM_WINDOW` cannot reach it - and the real
    # value beside the anchor is corrupted exactly as in oa12. At the shipped
    # width this is a finding for the same surface reason oa12 is: nothing
    # readable from the anchor states the claim. The two cases only tell apart
    # a decoy's PLACEMENT, and that is the point - widen `_CLAIM_WINDOW` far
    # enough to reach this decoy and THIS is the case that goes red, because
    # the decoy would then read as the answer where oa12's never could.
    far_decoy = body.replace(
        "prefix for per-phase branches (default `audit`).",
        "prefix for per-phase branches (default `qa`).").replace(
        "to the PROJECT dir, like `task.files`. Registering a tag gives",
        "to the PROJECT dir, like `task.files`. Somewhere else entirely, "
        "mentioning (default `audit`) in passing. Registering a tag gives")
    check("oa33 a decoy planted AFTER the anchor but past the shipped width is "
          "still a finding at that width - _CLAIM_WINDOW bounds how far "
          "forward the slice reads, not merely where it starts",
          far_decoy != body
          and any(c == "branch-prefix-default" and "does not state" in p
                  for c, p in M.claim_drift(text=far_decoy)),
          repr([p for c, p in M.claim_drift(text=far_decoy)
                if c == "branch-prefix-default"]))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__areas.py --selftest\n")
    raise SystemExit(2)
