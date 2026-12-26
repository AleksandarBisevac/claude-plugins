#!/usr/bin/env python3
"""Cut a release end to end, stopping at the first red step and resuming from it.

WHY THIS EXISTS. `CONTRIBUTING.md` and `tools/verify.sh --release`'s `#R` block
already name every step a release needs, in the order it needs them, but typing
them by hand is how a release goes out with a step skipped or run twice (the
screenshots-before-the-bump mistake `verify.sh` itself records). This runs the
whole sequence, writing each finished step into a state file so a run that dies
partway - a real CI failure, a laptop closing - RESUMES at the step that failed
rather than redoing the bump or re-pushing a branch that already went up.

THE STEPS, IN ORDER, each skipped on a later run once its state file entry
reads "done":

  preflight            the open-bug / provisional-phase question
                        `release_verdict` asks - built only from this
                        repository's own release-guard hook's predicates
                        (under `.claude/hooks/`), read rather than restated -
                        plus the tag being free, BEFORE any file is touched,
                        and whether the GitHub Release body will be cut
                        under `RELEASE_BODY_LIMIT` (a cut is a note, not a
                        refusal), and whether node runs and playwright
                        resolves from this checkout the way the screenshot
                        step imports it (either missing is a refusal that
                        names the directory and `npm ci`)
  bump-version         plugins/audit/.claude-plugin/plugin.json
  finalize-changelog    CHANGELOG.md's `## [Unreleased]` becomes the version
                        and the fragments under changelog.d/ are appended
                        to it, after the text that stood there (a fragment
                        the release cannot place refuses the step)
  followers             `tools/verify.sh --release`'s `#R` list, in its order:
                        README pins, the pinned examples under docs/examples/
                        (the set `tools/check-example-pins.py` reads), the
                        rendered example (+ docs/index.html), the scale demo,
                        the screenshots
  commit                the release commit, which also deletes the fragments
                        the changelog step assembled, and refuses when one
                        of them was withdrawn while its entry stayed
  verify-release        `sh tools/verify.sh --release`, AFTER the commit:
                        its last arm asks whether HEAD carries the pages
                        the followers re-rendered, which is red for as long
                        as one is uncommitted - so before the commit it
                        could never pass. A red here leaves a local commit
                        only; amend it and resume, nothing has gone out
  push-ci-branch        push `ci/v<version>`, dispatch `ci.yml` on it with
                        `-f tier=release` (the per-run jobs plus the Windows
                        re-sample), and
                        record the commit pushed (HEAD at that moment) -
                        the push creates no local `ci/...` branch, so that
                        bare name resolves to nothing afterwards
  wait-ci               wait for THAT exact commit's run to complete
  tag                   the annotated `v<version>` tag
  push-main-tag         push `main`, then the tag
  gh-release            `gh release create` with the CHANGELOG section - or,
                        over GitHub's body limit, whole entries from its top
                        and a link to CHANGELOG.md at the tag (`release_body`)
  check-published       `tools/check-release-published.py`

NOTHING IS PUSHED WITHOUT AN EXPLICIT `--push`, which is `CLAUDE.md`'s own
rule restated as code: permission to commit is not permission to push. Every
remote step is recorded "skipped" - never "done" - when `--push` was not
given, and nothing is run for it. A skipped step is still pending: a later
run WITH `--push` over the same state file runs it, so the documented
prepare-then-publish sequence publishes on its second run instead of finding
every remote step already "done" and printing a success over nothing. A run
that skipped any remote step ends saying it published nothing, not COMPLETE.

ONE DEFAULT STATE FILE, AND A FINISHED RUN IN IT IS HISTORY. With no
`--state`, every version shares `.claude/state/release-run.json`, because a
resume typed with no `--version` reads the version back out of it. A run of
another version found there with every step `done` is moved aside to
`release-run-<its version>.json` and the new version starts fresh, saying so
in one line (`set_aside_finished`). One not finished - a release prepared
without `--push` included - still refuses, naming the version it tracks.

EVERY REMOTE STEP IS NAMED BEFORE IT RUNS: the step's own name is printed as
it starts, so a run watched live names what is about to touch a remote before
it does.

A CANCELLED CI RUN IS NOT A FAILED ONE. `wait-ci` reads the run's
`conclusion` rather than treating "not success" as one undifferentiated red,
and says which it saw.

THE OPEN-BUG / HELD-PHASE QUESTION IS ASKED AGAIN BEFORE EVERY STEP THAT
TOUCHES A REMOTE - `push-ci-branch`, `tag`, `push-main-tag`, `gh-release` -
not only at `preflight`. Time passes between the two (a CI wait can run for
an hour), and a bug filed in that gap must stop the next push rather than
let a preflight answer from before the bug existed keep authorising one.
`release_permitted` is what each of those calls, and `#release-with-bugs`
governs it exactly as it governs the hook: an armed, unexpired bypass slot
for the running session (`CLAUDE_CODE_SESSION_ID`) lets it through, read
rather than restated from the hook's own `bypass_armed`.

`release.py permitted [--repo DIR]` prints that same answer - `ok: ...` naming
what an armed bypass releases over, or `refused: ...` - and exits 0 or 1.
`tools/verify.sh --release` runs it for its open-bug step, so that step is the
guard's predicate and not a second reader that knows no bypass.

`release.py ci <ref>` runs the CI step ALONE: a landed phase that wants CI
run the same way this release's `wait-ci` step runs it does not need a
version or a release in flight to ask for it. It dispatches with no input,
so the workflow's default - the per-run tier - is what runs.

`release.py changelog-check [--repo DIR] [--version X.Y.Z]` prints the
fragments the release would refuse and, with a version, whether its section
still ends with what they assemble to; `tools/verify.sh` runs it in its lint
slice and, with the version, in its release slice.

Exit codes: 0 the whole pipeline (or the lone `ci` step) went green -
1 a step failed, named, with the resume command printed - 2 usage error.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_HERE)

PLUGIN_JSON_REL = os.path.join("plugins", "audit", ".claude-plugin",
                                "plugin.json")
CHANGELOG_REL = "CHANGELOG.md"
FRAGMENTS_REL = "changelog.d"
README_REL = os.path.join("plugins", "audit", "README.md")
DEFAULT_STATE_REL = os.path.join(".claude", "state", "release-run.json")

STEPS = ("preflight", "bump-version", "finalize-changelog", "followers",
         "commit", "verify-release", "push-ci-branch", "wait-ci", "tag",
         "push-main-tag", "gh-release", "check-published")
# The steps that touch a remote at all, and so are recorded "skipped" (nothing
# run, still pending for a later `--push` run) when `--push` was not given.
REMOTE_STEPS = ("push-ci-branch", "wait-ci", "push-main-tag", "gh-release",
                "check-published")

USAGE = ("usage: release.py run --version X.Y.Z [--push] [--state PATH]\n"
         "       release.py ci <ref>\n"
         "       release.py permitted [--repo DIR]\n"
         "       release.py changelog-check [--repo DIR] [--version X.Y.Z]\n"
         "       release.py --selftest\n")

# GitHub refuses a Release whose body is longer than this many characters
# ("body is too long", from `gh release create`): the figure is GitHub's, not
# ours - https://docs.github.com/en/rest/releases/releases - and a section over
# it is cut at an entry boundary by `release_body` rather than sent whole.
RELEASE_BODY_LIMIT = 125000

DEFAULT_CI_TIMEOUT = 60 * 60
DEFAULT_POLL_INTERVAL = 15


# --- loading the files this script reads rather than restates -----------------
def _load_module(name, path):
    """A module loaded by file path - the same pattern `tools/sweep-selftests.py`
    uses to drive `tests/_harness.py` without putting it on
    `sys.path` for every caller."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_guard_release(repo=None):
    """This repository's own release-guard hook, loaded by path.

    THE PREFLIGHT STEP IMPORTS THIS RATHER THAN RESTATING ITS RULE, for the
    reason that hook's own docstring gives about its vocabulary: a second
    reading of "what holds a release" invented here could disagree with the
    first the day either one changed.
    """
    repo = repo or REPO
    path = os.path.join(repo, ".claude", "hooks", "guard-release.py")
    return _load_module("release_guard_release", path)


def release_permitted(ctx):
    """`(True, None)` once the plan carries no open bug and no held phase, or
    a bypass was armed for the running session; `(False, refusal)` otherwise.

    Built ONLY from the guard hook's own `tree_verdict`, loaded by path - the
    decision the hook itself makes, never a second copy of its control flow
    here. Asked immediately before every step that touches a remote, after
    `preflight` asked `release_verdict` for the same answer with its sentence:
    time passes between the two (a CI wait can run for an hour), and a bug
    filed in that gap must stop the next push rather than let a preflight
    answer from before the bug existed keep authorising one.

    The session the bypass is armed for is read from `CLAUDE_CODE_SESSION_ID` -
    absent, no bypass is possible, matching the guard hook's own single-session
    scope for the slot.
    """
    allowed, text = release_verdict(ctx.repo)
    return allowed, (None if allowed else text)


def release_verdict(repo):
    """`(allowed, text)` - the whole open-bug / held-phase answer, with the
    sentence that goes with it: the refusal when `allowed` is False, and when
    it is True either that nothing holds the release or what an armed bypass
    releases over.

    The decision is the guard hook's `tree_verdict`, called as it is: a plan
    that cannot be read refuses (or is released over by an armed slot) on the
    hook's own wording, so there is no branch of this function to disagree with
    `decide`.

    THE ONE READER. `release_permitted` returns this without the sentence, and
    `release.py permitted` prints it for `tools/verify.sh --release` - so the
    pipeline's remote steps and the verify step cannot come to disagree about
    whether a plan with an open bug may be released, which they did while the
    shell step counted open bugs on its own and knew no bypass.
    """
    gr = load_guard_release()
    state, text = gr.tree_verdict("cuts a release", repo, repo,
                                  os.environ.get("CLAUDE_CODE_SESSION_ID"))
    return state != gr.VERDICT_REFUSED, text


def load_rendered_artifacts(repo=None):
    """`tools/check-rendered-artifacts.py`, loaded by path - the one place the
    scale-demo and example refresh commands are written down (`refresh_for`,
    `demo_refresh_command`), so this file does not keep a second copy that
    could name different flags."""
    repo = repo or REPO
    path = os.path.join(repo, "tools", "check-rendered-artifacts.py")
    return _load_module("release_rendered_artifacts", path)


def load_example_pins(repo=None):
    """`tools/check-example-pins.py`, loaded by path: the reader that decides
    which examples pin a tag. `step_followers` repins and `step_commit` stages
    what its `pinned_examples` names, so a pinned example added under
    `docs/examples/` is followed with no edit here and the two steps cannot
    disagree with the check that fails the release over a stale pin."""
    repo = repo or REPO
    path = os.path.join(repo, "tools", "check-example-pins.py")
    return _load_module("release_example_pins", path)


def load_published_check(repo=None):
    """`tools/check-release-published.py`, loaded by path: the one reader of
    the origin remote's URL (`repo_slug`, `slug_from_url`), so the link a cut
    Release body ends with names the repository the same way the check that
    follows the release does, and this file types no owner or repository."""
    repo = repo or REPO
    path = os.path.join(repo, "tools", "check-release-published.py")
    return _load_module("release_published_check", path)


def origin_slug(ctx):
    """`owner/name` of the origin remote as `ctx.runner` reports it, or None
    when origin is unset or names no GitHub repository."""
    def git(args):
        rc, out = ctx.run(["git"] + list(args))
        return out, rc
    return load_published_check(ctx.repo).repo_slug(git)[0]


def excerpt(text, limit=600):
    """A failing command's output, short enough for one line of a refusal."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + (" [... %d more chars ...]" % (len(text) - limit,))


# --- the state file -------------------------------------------------------------
def default_state_path(repo):
    return os.path.join(repo, DEFAULT_STATE_REL)


def load_state(path):
    try:
        with io.open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"steps": {}}
    if not isinstance(data, dict):
        return {"steps": {}}
    data.setdefault("steps", {})
    return data


def save_state(path, state):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(state, indent=2, sort_keys=True))
        fh.write("\n")


def step_done(state, name):
    return (state.get("steps", {}).get(name) or {}).get("status") == "done"


def run_finished(state):
    """Every step `done`. A run without `--push` records its remote steps
    `skipped`, so a release prepared and never published is not finished:
    it is a run still in flight, and the refusal over another version keeps
    holding it."""
    return all(step_done(state, name) for name in STEPS)


_VERSION_TOKEN = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]*$")


def set_aside_finished(state_path, state, version):
    """`(state, line)` for a run asked of the DEFAULT state file.

    The default path is one name shared by every version, because a resume
    typed with no `--version` reads the version back out of it. So a finished
    run of another version sitting there is history, not a release to
    resume: it is moved beside itself as `release-run-<its version>.json` and
    the run starts from an empty state, with `line` saying so. Anything else
    - the same version, no recorded version, a run not finished - comes back
    unchanged with `line` None, and `run_pipeline`'s version check decides.
    A record that cannot be moved without overwriting another, or that names
    a version unfit for a file name, is left where it is and `line` says
    why, so the refusal that follows is not the only thing printed."""
    old = state.get("version")
    if not version or not old or old == version or not run_finished(state):
        return state, None
    if not _VERSION_TOKEN.match(str(old)):
        return state, ("the finished run at %s records version %r, which is "
                       "not usable in a file name, so it was not set aside"
                       % (state_path, old))
    folder, name = os.path.split(state_path)
    stem, ext = os.path.splitext(name)
    archive = os.path.join(folder, "%s-%s%s" % (stem, old, ext))
    if os.path.exists(archive):
        return state, ("the finished %s run at %s was not set aside: %s "
                       "already exists" % (old, state_path, archive))
    try:
        os.replace(state_path, archive)
    except OSError as exc:
        return state, ("the finished %s run at %s could not be set aside: %s"
                       % (old, state_path, exc))
    return {"steps": {}}, ("the state file at %s held release %s, finished "
                           "(every step done) - kept as history at %s; this "
                           "run starts fresh for %s"
                           % (state_path, old, archive, version))


def mark(state, name, status, detail):
    state.setdefault("steps", {})[name] = {
        "status": status, "detail": str(detail),
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


# --- running a command, through one seam a test can replace --------------------
def default_runner(args, cwd=None):
    """`(returncode, combined output)` - a real subprocess. `args` a list runs
    directly; a string runs through the shell, which is what a multi-line
    recipe (`demo_refresh_command()`) needs."""
    try:
        proc = subprocess.run(args, cwd=cwd, shell=isinstance(args, str),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        return 1, "could not run %r: %s" % (args, exc)
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


class Context(object):
    """Everything a step needs, including the one seam the selftest replaces:
    `runner`. `state` is the whole state dict; a step reads and writes it
    directly (`ctx.state["oldVersion"]`) rather than through a second object,
    because the state file IS the one place a step's own history is kept."""

    def __init__(self, repo, version, push, runner=None, state=None,
                 state_path=None, ci_timeout=None, poll_interval=None):
        self.repo = repo
        self.version = version
        self.push = push
        self.runner = runner or default_runner
        self.state = state if state is not None else {"steps": {}}
        self.state_path = state_path or default_state_path(repo)
        self.ci_timeout = ci_timeout if ci_timeout is not None else DEFAULT_CI_TIMEOUT
        self.poll_interval = (poll_interval if poll_interval is not None
                              else DEFAULT_POLL_INTERVAL)

    def run(self, args, cwd=None):
        return self.runner(args, cwd=cwd or self.repo)

    def path(self, rel):
        return os.path.join(self.repo, rel)


# --- the steps ------------------------------------------------------------------
# What `followers` needs from the machine before it can recapture screenshots:
# a `node`, and `playwright` resolvable from where `tools/capture-screenshots
# .mjs` sits (the script imports it by bare name, so Node looks in `tools/`
# and then every parent's `node_modules`). Both are asked through `ctx.run`,
# with the checkout as cwd, so a selftest's runner answers them.
NODE_PROBE = ["node", "--version"]
PLAYWRIGHT_PROBE = [
    "node", "-e",
    "require.resolve('playwright', "
    "{paths: [require('path').join(process.cwd(), 'tools')]})"]


def screenshot_dependency_refusal(ctx):
    """None when node runs and playwright resolves in `ctx.repo`, else the
    sentence that names what is missing, the directory it was asked in and the
    command that installs it. Node is asked first: with no node, a failed
    playwright probe would blame a package for a missing interpreter."""
    rc, out = ctx.run(NODE_PROBE)
    if rc != 0:
        return ("node is not available (asked in %s: `node --version` "
                "failed: %s) - the followers step runs `node tools/"
                "capture-screenshots.mjs`; install Node.js, then run "
                "`npm ci` in %s" % (ctx.repo, excerpt(out), ctx.repo))
    rc, out = ctx.run(PLAYWRIGHT_PROBE)
    if rc != 0:
        return ("playwright does not resolve from %s (%s) - the followers "
                "step imports it for the screenshots after the version is "
                "already bumped; run `npm ci` in %s"
                % (ctx.repo, excerpt(out), ctx.repo))
    return None


def step_preflight(ctx):
    """Refuses before a single file is written: the open-bug / provisional-
    phase question, asked of `release_verdict` so its sentence comes back with
    the answer, that the tag is free, and that the screenshot step's own
    dependencies (node, playwright) resolve in this checkout.
    Captures the PRE-BUMP version into the state, because `followers` needs
    it after `bump-version` has already overwritten `plugin.json` on a later
    run.

    Its note is the verdict's own sentence, so a slot that released over an
    open bug or a held phase says what it released over, and only a plan
    holding nothing reads as holding nothing. It ends with whether the GitHub
    Release body will be cut and where: measured over the Unreleased text plus
    the fragments exactly as `finalize-changelog` will assemble them, and
    nothing is written. A cut is reported, not refused; a body that cannot be
    brought under the limit is refused."""
    allowed, verdict = release_verdict(ctx.repo)
    if not allowed:
        return False, verdict
    rc, out = ctx.run(["git", "rev-parse", "v%s" % (ctx.version,)])
    if rc == 0:
        return False, ("tag v%s already exists - a pushed tag is never moved "
                       "here" % (ctx.version,))
    missing = screenshot_dependency_refusal(ctx)
    if missing:
        return False, missing
    with io.open(os.path.join(ctx.repo, PLUGIN_JSON_REL),
                encoding="utf-8") as fh:
        ctx.state["oldVersion"] = json.load(fh).get("version")
    plan, refusal = release_body_plan(
        ctx, pending_section(ctx.repo, ctx.version), RELEASE_BODY_LIMIT)
    if refusal:
        return False, refusal
    return True, ("%s; tag v%s is free; screenshot dependency resolved (node "
                  "runs, playwright resolves from %s); %s"
                  % (verdict, ctx.version, ctx.repo, describe_body_plan(plan)))


def step_bump_version(ctx):
    path = os.path.join(ctx.repo, PLUGIN_JSON_REL)
    with io.open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data["version"] = ctx.version
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, indent=2))
        fh.write("\n")
    return True, "plugin.json version set to %s" % (ctx.version,)


def _read_changelog(repo):
    with io.open(os.path.join(repo, CHANGELOG_REL), encoding="utf-8") as fh:
        return fh.read()


def changelog_section(repo, version):
    """The `## [version]` section's text, or None when there is no such
    heading."""
    return _section_of(_read_changelog(repo), version)


def _section_of(text, version):
    """`changelog_section`'s reading, over text already in hand."""
    marker = "## [%s]" % (version,)
    index = text.find(marker)
    if index < 0:
        return None
    rest = text[index:]
    nxt = rest.find("\n## [", 1)
    section = rest if nxt < 0 else rest[:nxt]
    return section.strip() + "\n"


# --- changelog fragments ----------------------------------------------------------
# The section words a fragment may name, in the order the assembled text lists
# them. Each is a heading word CHANGELOG.md already opens sections with (a case
# reads the file to prove it), and a fragment's file name carries it lowercase.
KINDS = ("breaking", "added", "changed", "deprecated", "removed", "fixed",
         "security", "documentation", "compatibility")
# `<task-id>.<kind>.md`: a task id holds dots (`P170.1`), so the kind is the
# LAST dotted word before `.md` and `P170.1.md` names none.
_FRAGMENT_NAME = re.compile(r"^(?P<task>[A-Za-z0-9][A-Za-z0-9._-]*)"
                            r"\.(?P<kind>[a-z]+)\.md$")
_OWN_HEADING = re.compile(r"^#{2,3} ", re.M)


def _natural(text):
    """A sort key reading digit runs as numbers, so P170.2 precedes P170.10."""
    return [(0, int(w), "") if w.isdigit() else (1, 0, w)
            for w in re.split(r"(\d+)", text) if w]


def read_fragments(repo):
    """`(fragments, findings)` for `changelog.d/`: the well-formed fragments in
    the order the release writes them (kind order, then task id as numbers),
    each `{"name", "task", "kind", "text"}`, and one sentence per file the
    release could not place. A refused entry is reported, never skipped and
    never raised on: a fragment dropped quietly is a changelog entry that
    vanishes. That covers a directory and a file that cannot be read as
    UTF-8. Dotfiles are not fragments. A folder that does not exist holds
    none."""
    folder = os.path.join(repo, FRAGMENTS_REL)
    if not os.path.isdir(folder):
        return [], []
    fragments, findings = [], []
    for name in sorted(os.listdir(folder)):
        if name.startswith("."):
            continue
        rel = "%s/%s" % (FRAGMENTS_REL, name)
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            findings.append("%s is a directory, not a fragment: the folder "
                            "holds fragment files only" % (rel,))
            continue
        match = _FRAGMENT_NAME.match(name)
        if match is None:
            findings.append("%s is not a fragment: a fragment is <task-id>."
                            "<kind>.md with kind one of %s"
                            % (rel, ", ".join(KINDS)))
            continue
        if match.group("kind") not in KINDS:
            findings.append("%s has unknown kind %r: the kinds are %s"
                            % (rel, match.group("kind"), ", ".join(KINDS)))
            continue
        try:
            with io.open(path, encoding="utf-8") as fh:
                text = fh.read().strip()
        except (OSError, UnicodeDecodeError) as exc:
            findings.append("%s cannot be read: %s" % (rel, exc))
            continue
        if not text:
            findings.append("%s is empty" % (rel,))
        elif _OWN_HEADING.search(text):
            findings.append("%s writes a heading of its own: the release "
                            "writes the kind's heading, a fragment is the "
                            "entry under it" % (rel,))
        else:
            fragments.append({"name": name, "task": match.group("task"),
                              "kind": match.group("kind"), "text": text})
    fragments.sort(key=lambda f: (KINDS.index(f["kind"]), _natural(f["task"]),
                                  f["name"]))
    return fragments, findings


def fragment_findings(repo):
    """Every fragment the release would refuse, as sentences."""
    return read_fragments(repo)[1]


def assemble_fragments(fragments):
    """The text the release appends under the Unreleased text: for each kind
    that has a fragment, `### <Kind>` and the fragments' entries one after the
    other, a blank line between kinds. Empty when there is no fragment."""
    groups = []
    for kind in KINDS:
        texts = [f["text"] for f in fragments if f["kind"] == kind]
        if texts:
            groups.append("### %s\n%s\n" % (kind.capitalize(),
                                              "\n".join(texts)))
    return "\n".join(groups)


def release_text(text, version, assembled):
    """CHANGELOG.md's text with `## [Unreleased]` renamed to `## [version]` and
    `assembled` appended to that section, after the text that stood there. The
    text that stood there is not edited, moved or reflowed: with nothing to
    append, nothing but the heading changes."""
    marker = "## [Unreleased]"
    text = text.replace(marker, "## [%s]" % (version,), 1)
    if not assembled:
        return text
    start = text.index("## [%s]" % (version,))
    stop = text.find("\n## [", start + 1)
    head, tail = (text, "") if stop < 0 else (text[:stop], text[stop:])
    return head.rstrip("\n") + "\n\n" + assembled + tail


# --- the Release body ---------------------------------------------------------
_ENTRY_START = re.compile(r"(?:[-*+]|\d+\.)\s")
_HEADING_LINE = re.compile(r"#{1,6}\s")


def _split_entries(section):
    """`(head, chunks)` of a section's text. An entry is a top-level list item
    (one in column 0, outside a code fence) with whatever follows it up to the
    next item or heading; a chunk is `{"text", "first"}` for an entry together
    with the headings and prose that lead into it, so keeping a chunk keeps its
    heading and no heading is ever left without an entry. `head` is the title
    line and what stands before the first heading or entry. Headings that no
    entry follows belong to no chunk. Without them, `head` plus the chunks'
    text is the section again."""
    head, chunks, pending, entry = [], [], [], None
    fenced = False
    for number, line in enumerate(section.splitlines(True)):
        fence = line.startswith("```")
        if fence:
            fenced = not fenced
        structural = number > 0 and not fenced and not fence
        if structural and _ENTRY_START.match(line):
            entry = {"lead": pending, "text": [line]}
            chunks.append(entry)
            pending = []
        elif structural and _HEADING_LINE.match(line):
            entry = None
            pending.append(line)
        elif entry is not None:
            entry["text"].append(line)
        elif pending:
            pending.append(line)
        else:
            head.append(line)
    return "".join(head), [{"text": "".join(c["lead"] + c["text"]),
                            "first": c["text"][0].strip()} for c in chunks]


def release_body(section, version, limit, slug):
    """What to publish as a Release's body: `{"body", "kept", "left", "last"}`.

    The section itself, byte for byte and with `left` 0, when it fits `limit`
    characters. Otherwise the most whole entries from the top that leave room
    for one closing line saying how many entries were left out and linking to
    CHANGELOG.md at `v<version>` in repository `slug` (`owner/name`); `last`
    is the first line of the last entry kept. Pure: the slug is an argument,
    read from the origin remote by the caller.

    The section comes back whole - over the limit - when it holds no entry to
    cut at, or when not even one entry and the closing line fit beside its
    head. That is the caller's to refuse, by comparing the body's length with
    the limit, rather than a body this function pretends will be accepted."""
    head, chunks = _split_entries(section)
    whole = {"body": section, "kept": len(chunks), "left": 0, "last": None}
    if len(section) <= limit or not chunks:
        return whole
    url = "https://github.com/%s/blob/v%s/CHANGELOG.md" % (slug, version)
    total = len(chunks)

    def closing(left):
        return "%d %s left out - [the full CHANGELOG.md at v%s](%s)\n" % (
            left, "entry" if left == 1 else "entries", version, url)

    best = None
    for kept in range(1, total + 1):
        prefix = (head + "".join(c["text"] for c in chunks[:kept])).rstrip()
        if len(prefix) > limit:
            break
        if len(prefix) + 2 + len(closing(total - kept)) <= limit:
            best = kept
    if best is None:
        return whole
    prefix = (head + "".join(c["text"] for c in chunks[:best])).rstrip()
    return {"body": "%s\n\n%s" % (prefix, closing(total - best)),
            "kept": best, "left": total - best,
            "last": chunks[best - 1]["first"]}


def pending_section(repo, version):
    """The `## [version]` section the release will publish, as it stands or as
    `finalize-changelog` will write it: the Unreleased text with the fragments
    assembled onto it by `release_text`, read and not written. None when
    CHANGELOG.md holds neither that section nor an Unreleased one."""
    text = _read_changelog(repo)
    if _section_of(text, version) is not None:
        return _section_of(text, version)
    if "## [Unreleased]" not in text:
        return None
    return _section_of(release_text(
        text, version, assemble_fragments(read_fragments(repo)[0])), version)


def release_body_plan(ctx, section, limit):
    """`(plan, refusal)`: `release_body` over `section`, with the origin slug
    read through `ctx` only when the section is over `limit` and a link is
    needed. A refusal (plan None) when origin names no GitHub repository, or
    when the body still exceeds `limit` - both would otherwise surface at
    `gh release create`, after the tag is pushed. No section is an empty body,
    which is what `finalize-changelog` is there to refuse."""
    if section is None:
        return {"body": "", "kept": 0, "left": 0, "last": None}, None
    slug = origin_slug(ctx) if len(section) > limit else None
    if len(section) > limit and slug is None:
        return None, ("the Release body is over GitHub's limit and must be "
                      "cut with a link to CHANGELOG.md at v%s, but origin "
                      "names no GitHub repository to link to" % (ctx.version,))
    plan = release_body(section, ctx.version, limit, slug)
    if len(plan["body"]) > limit:
        return None, ("the Release body cannot be brought under GitHub's "
                      "limit of %d characters at an entry boundary: no entry "
                      "to cut at, or the head of the section is too long"
                      % (limit,))
    return plan, None


# How much of the last kept entry's first line a sentence quotes: entries are
# long single bullets, and the sentence is one line of a refusal or a state detail.
QUOTE_LIMIT = 80


def _quoted_prefix(text, limit=QUOTE_LIMIT):
    """`text` itself when it fits `limit` characters, else its first `limit`
    characters and an ellipsis."""
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def describe_body_plan(plan):
    """One sentence on what the Release body will be."""
    if not plan["left"]:
        return "the Release body is the whole section (%d characters)" % (
            len(plan["body"]),)
    return ("the Release body will be cut after entry %d, %r: %d left out, "
            "with a link to CHANGELOG.md at the tag"
            % (plan["kept"], _quoted_prefix(plan["last"]), plan["left"]))


def _held(fragments):
    """What finalize keeps in the run's state: `{name: entry text}` of the
    fragments the section was built from."""
    return {f["name"]: f["text"] for f in fragments}


def _tagged(repo, version):
    """True when `v<version>` is a tag here. A git that cannot answer reads as
    untagged, which leaves `assembled_findings` its general sentence."""
    return default_runner(["git", "rev-parse", "-q", "--verify",
                           "refs/tags/v%s" % (version,)], cwd=repo)[0] == 0


def assembled_findings(repo, version):
    """What is wrong with `## [version]` against the fragments that made it:
    the section must END with what the release assembles from `changelog.d/`.
    Empty when there is no such section, or no fragment beside it - so a
    fragment that is gone is `withdrawn_findings`' question, not this one. A
    section whose version is already tagged was released without these
    fragments, and the finding says that. Otherwise a section
    that does not end so was edited after finalize - or has fragments beside
    it that it never held, which the release would write a second time. The
    text before the assembled part is the Unreleased text as it stood and is
    the owner's, so it is not compared."""
    fragments = read_fragments(repo)[0]
    section = changelog_section(repo, version)
    if not fragments or section is None:
        return []
    names = ", ".join("%s/%s" % (FRAGMENTS_REL, f["name"]) for f in fragments)
    if _tagged(repo, version):
        return ["CHANGELOG.md's ## [%s] is already released (tag v%s exists) "
                "and %s stand beside it: they belong to a later release, so "
                "bump the version before asking about its section"
                % (version, version, names)]
    if section.endswith(assemble_fragments(fragments)):
        return []
    return ["CHANGELOG.md's ## [%s] section does not end with the text the "
            "release assembles from %s: it was edited after finalize, or "
            "those fragments were never part of it" % (version, names)]


def withdrawn_findings(repo, version, held):
    """One sentence per fragment of `held` (`_held`) whose file is gone while
    its entry still stands in `## [version]`, so it would ship anyway. The
    section alone cannot say this: with a whole leading kind group, or every
    fragment, gone, it still ends with what is left. Taking the entry out of
    the section along with the file is a withdrawal, and is not reported."""
    section = changelog_section(repo, version)
    if section is None:
        return []
    return ["%s/%s was assembled into CHANGELOG.md's ## [%s] and has been "
            "withdrawn since, but its entry still stands there: put the file "
            "back, or take the entry out of the section too"
            % (FRAGMENTS_REL, name, version)
            for name, text in sorted(held.items())
            if text in section
            and not os.path.isfile(os.path.join(repo, FRAGMENTS_REL, name))]


def unconsumed_findings(repo, version):
    """Fragments still in `changelog.d/` once `## [version]` exists: the
    release commit deletes the ones it assembled, so any left would be written
    into the next release as well."""
    fragments = read_fragments(repo)[0]
    if not fragments or changelog_section(repo, version) is None:
        return []
    return ["%s/%s is still here beside CHANGELOG.md's ## [%s]: the release "
            "commit deletes what it assembled"
            % (FRAGMENTS_REL, f["name"], version) for f in fragments]


def step_finalize_changelog(ctx):
    """`## [Unreleased]` becomes `## [version]`, with the fragments under
    `changelog.d/` appended to it (`release_text`). The fragments are deleted
    by the commit step and not here, so a run resumed between the two checks
    the assembled section against them rather than trusting it. What the
    section was built from is kept in the state (`assembledFragments`), which
    is what lets a fragment withdrawn afterwards be seen at all."""
    findings = fragment_findings(ctx.repo)
    if findings:
        return False, "; ".join(findings)
    if changelog_section(ctx.repo, ctx.version) is not None:
        findings = (assembled_findings(ctx.repo, ctx.version)
                    + withdrawn_findings(
                        ctx.repo, ctx.version,
                        ctx.state.get("assembledFragments") or {}))
        if findings:
            return False, "; ".join(findings)
        ctx.state.setdefault("assembledFragments",
                             _held(read_fragments(ctx.repo)[0]))
        return True, "CHANGELOG.md already carries ## [%s]" % (ctx.version,)
    path = os.path.join(ctx.repo, CHANGELOG_REL)
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    if "## [Unreleased]" not in text:
        return False, ("CHANGELOG.md has neither a ## [%s] section nor a "
                       "## [Unreleased] one to finalize" % (ctx.version,))
    fragments = read_fragments(ctx.repo)[0]
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(release_text(text, ctx.version,
                              assemble_fragments(fragments)))
    ctx.state["assembledFragments"] = _held(fragments)
    count = len(fragments)
    return True, ("## [Unreleased] renamed to ## [%s]%s"
                  % (ctx.version, ", %d fragment(s) from %s/ appended"
                     % (count, FRAGMENTS_REL) if count else ""))


def _rewrite_readme_pins(ctx):
    old_version = ctx.state.get("oldVersion")
    if not old_version:
        return True, "no prior version recorded - nothing to rewrite"
    path = os.path.join(ctx.repo, README_REL)
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    old_pin = "claude-plugins/v%s/" % (old_version,)
    new_pin = "claude-plugins/v%s/" % (ctx.version,)
    if old_pin not in text:
        return True, "README carries no v%s pin to rewrite" % (old_version,)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace(old_pin, new_pin))
    return True, "README pins rewritten %s -> %s" % (old_pin, new_pin)


def step_followers(ctx):
    """`tools/verify.sh --release`'s `#R` list, in its order. Each recipe is
    READ off `check-rendered-artifacts.py` rather than kept a second time here
    - that is the file the gate itself derives from, so a flag change there
    cannot leave this script producing bytes the gate then rejects."""
    notes = []
    ok, note = _rewrite_readme_pins(ctx)
    if not ok:
        return False, note
    notes.append(note)

    repinned = load_example_pins().repin_examples(ctx.repo,
                                                  "v%s" % (ctx.version,))
    notes.append("example pins repinned to v%s: %s"
                 % (ctx.version, ", ".join(repinned) or "none needed"))

    crt = load_rendered_artifacts()
    for rel in ("examples/acme-store/acme-store-audit.html",
                "examples/acme-store/acme-store-audit.md"):
        recipe = crt.refresh_for(rel)
        rc, out = ctx.run(recipe)
        if rc != 0:
            return False, "refreshing %s failed: %s" % (rel, excerpt(out))
    notes.append("examples/report.sh regenerated the example report")

    rc, out = ctx.run("cp examples/acme-store/acme-store-audit.html "
                      "docs/index.html")
    if rc != 0:
        return False, "docs/index.html copy failed: %s" % (excerpt(out),)
    notes.append("docs/index.html copied")

    recipe = crt.refresh_for("docs/demo-large.html")
    rc, out = ctx.run(recipe)
    if rc != 0:
        return False, "docs/demo-large.html refresh failed: %s" % (excerpt(out),)
    notes.append("docs/demo-large.html regenerated")

    rc, out = ctx.run(["node", "tools/capture-screenshots.mjs"])
    if rc != 0:
        return False, "capture-screenshots.mjs failed: %s" % (excerpt(out),)
    notes.append("screenshots recaptured")
    return True, "; ".join(notes)


def step_verify_release(ctx):
    """`verify.sh --release` shows its open-bug row's verdict even when the
    row passes (`run_noted`), but `ctx.run` captures that output and a pass
    would keep none of it - so an armed slot releasing over an open bug would be
    recorded as a bare green. The note carries `release_verdict`'s sentence
    instead, asked here of the same reader that row runs (`release.py
    permitted`) rather than cut out of the captured text. Asked after the
    run, it can refuse what the run passed - a slot that expired, a bug filed
    meanwhile - and then the step fails, because the pass is no longer the
    answer that reader gives."""
    rc, out = ctx.run(["sh", "tools/verify.sh", "--release"])
    if rc != 0:
        return False, "tools/verify.sh --release failed: %s" % (excerpt(out),)
    allowed, verdict = release_verdict(ctx.repo)
    if not allowed:
        return False, verdict
    return True, "tools/verify.sh --release is green; %s" % (verdict,)


def step_commit(ctx):
    """The release commit. The changelog fragments it assembled are deleted
    in it, after one last check that the section still ends with them and
    that none finalize assembled has been withdrawn. Once this step has
    removed them it forgets them, so a resume after a failed `git commit`
    does not read its own deletions as a withdrawal."""
    findings = (fragment_findings(ctx.repo)
                + assembled_findings(ctx.repo, ctx.version)
                + withdrawn_findings(
                    ctx.repo, ctx.version,
                    ctx.state.get("assembledFragments") or {}))
    if findings:
        return False, "; ".join(findings)
    consumed = ["%s/%s" % (FRAGMENTS_REL, f["name"])
                for f in read_fragments(ctx.repo)[0]]
    if consumed:
        # git removes the working file along with the index entry, and a
        # refusal (a held index lock) removes neither. Deleting from disk
        # first would leave the files tracked in HEAD and invisible to the
        # resumed step, which reads the directory: it would commit them again.
        rc, out = ctx.run(["git", "rm", "-q", "-f", "--ignore-unmatch", "--"]
                          + consumed)
        if rc != 0:
            return False, "git rm of the assembled fragments failed: %s" % (
                excerpt(out),)
        for rel in consumed:        # a fragment git did not track
            if os.path.isfile(os.path.join(ctx.repo, rel)):
                os.remove(os.path.join(ctx.repo, rel))
        ctx.state["assembledFragments"] = {}
    paths = [PLUGIN_JSON_REL, CHANGELOG_REL, README_REL,
             "examples/acme-store/acme-store-audit.html",
             "examples/acme-store/acme-store-audit.md",
             "docs/index.html", "docs/demo-large.html",
             "docs/screenshots"]
    paths += load_example_pins().pinned_examples(ctx.repo)
    rc, out = ctx.run(["git", "add"] + paths)
    if rc != 0:
        return False, "git add failed: %s" % (excerpt(out),)
    rc, out = ctx.run(["git", "commit", "-m", "release: v%s" % (ctx.version,)])
    if rc != 0:
        return False, "git commit failed: %s" % (excerpt(out),)
    return True, "committed release v%s" % (ctx.version,)


def _skip_remote(name, ctx):
    return name in REMOTE_STEPS and not ctx.push


def _ci_branch(version):
    return "ci/v%s" % (version,)


def dispatch_ci(ctx, ref, tier=None):
    """Dispatch ci.yml on `ref`. With no `tier` the workflow's own default runs,
    which is the per-run tier; a release candidate passes `tier="release"`, which
    adds the Windows re-sample job to every per-run job."""
    argv = ["gh", "workflow", "run", "ci.yml", "--ref", ref]
    if tier is not None:
        argv += ["-f", "tier=%s" % (tier,)]
    rc, out = ctx.run(argv)
    if rc != 0:
        return False, "%s failed: %s" % (" ".join(argv), excerpt(out))
    return True, "dispatched ci.yml on %s%s" % (
        ref, "" if tier is None else " (tier %s)" % (tier,))


def wait_ci(ctx, ref, sha=None):
    """Waits for the run matching `ref`'s EXACT commit to complete, and reads
    `conclusion` rather than reducing every non-success to one failure - a
    cancelled run is named as cancelled, not reported as if it had failed.

    `sha` is the commit when the caller already knows it - the release's own
    push records it - and `ref` is resolved locally only when it is not
    given, which is right for `ci <ref>` on a local branch."""
    if sha is None:
        rc, out = ctx.run(["git", "rev-parse", ref])
        if rc != 0:
            return False, "could not resolve %s to a commit: %s" % (
                ref, excerpt(out))
        sha = out.strip()
    deadline = time.time() + ctx.ci_timeout
    while True:
        rc, out = ctx.run(["gh", "run", "list", "--branch", ref,
                           "--workflow", "ci.yml", "--limit", "10",
                           "--json", "databaseId,headSha,status,conclusion"])
        if rc != 0:
            return False, "gh run list failed: %s" % (excerpt(out),)
        try:
            runs = json.loads(out or "[]")
        except ValueError:
            return False, "gh run list did not print JSON: %s" % (excerpt(out),)
        matching = [row for row in runs if row.get("headSha") == sha]
        if matching:
            found = matching[0]
            if found.get("status") == "completed":
                conclusion = found.get("conclusion")
                run_id = found.get("databaseId")
                if conclusion == "success":
                    return True, "ci.yml run %s on %s succeeded" % (run_id, sha)
                if conclusion == "cancelled":
                    return False, ("ci.yml run %s on %s was CANCELLED, not "
                                  "failed - re-dispatch and resume" % (run_id, sha))
                return False, ("ci.yml run %s on %s FAILED (conclusion: %s)"
                              % (run_id, sha, conclusion))
        if time.time() >= deadline:
            return False, ("no completed ci.yml run for %s appeared within "
                           "%ss" % (sha, ctx.ci_timeout))
        time.sleep(ctx.poll_interval)


def step_push_ci_branch(ctx):
    """Records the commit it pushes, read from HEAD BEFORE the push: the push
    names a remote ref only, so no local `ci/...` branch exists afterwards
    for `wait-ci` to resolve."""
    allowed, refusal = release_permitted(ctx)
    if not allowed:
        return False, refusal
    branch = _ci_branch(ctx.version)
    rc, out = ctx.run(["git", "rev-parse", "HEAD"])
    if rc != 0 or not out.strip():
        return False, "could not read HEAD before the push: %s" % (excerpt(out),)
    sha = out.strip()
    rc, out = ctx.run(["git", "push", "origin",
                       "HEAD:refs/heads/%s" % (branch,)])
    if rc != 0:
        return False, "push to %s failed: %s" % (branch, excerpt(out))
    ctx.state["ciBranch"] = branch
    ctx.state["ciSha"] = sha
    ok, detail = dispatch_ci(ctx, branch, tier="release")
    if not ok:
        return False, detail
    return True, "pushed %s (%s) and %s" % (branch, sha, detail)


def step_wait_ci(ctx):
    """Waits on the commit `push-ci-branch` recorded. A state file written
    before that was recorded falls back to the remote-tracking ref the push
    left, never the bare branch name."""
    branch = ctx.state.get("ciBranch") or _ci_branch(ctx.version)
    sha = ctx.state.get("ciSha")
    if not sha:
        rc, out = ctx.run(["git", "rev-parse", "origin/%s" % (branch,)])
        if rc != 0 or not out.strip():
            return False, ("no pushed commit is recorded and origin/%s does "
                           "not resolve: %s" % (branch, excerpt(out)))
        sha = out.strip()
    return wait_ci(ctx, branch, sha=sha)


def step_tag(ctx):
    allowed, refusal = release_permitted(ctx)
    if not allowed:
        return False, refusal
    message = changelog_section(ctx.repo, ctx.version) or (
        "release v%s" % (ctx.version,))
    rc, out = ctx.run(["git", "tag", "-a", "v%s" % (ctx.version,),
                       "-m", message])
    if rc != 0:
        return False, "git tag failed: %s" % (excerpt(out),)
    return True, "tagged v%s" % (ctx.version,)


def step_push_main_tag(ctx):
    allowed, refusal = release_permitted(ctx)
    if not allowed:
        return False, refusal
    rc, out = ctx.run(["git", "push", "origin", "main"])
    if rc != 0:
        return False, "push main failed: %s" % (excerpt(out),)
    rc, out = ctx.run(["git", "push", "origin", "v%s" % (ctx.version,)])
    if rc != 0:
        return False, "push v%s failed: %s" % (ctx.version, excerpt(out))
    return True, "pushed main and v%s" % (ctx.version,)


def step_gh_release(ctx):
    allowed, refusal = release_permitted(ctx)
    if not allowed:
        return False, refusal
    plan, refusal = release_body_plan(
        ctx, changelog_section(ctx.repo, ctx.version), RELEASE_BODY_LIMIT)
    if refusal:
        return False, refusal
    notes = plan["body"]
    fd, notes_path = tempfile.mkstemp(prefix="release-notes-", suffix=".md")
    try:
        with io.open(fd, "w", encoding="utf-8") as fh:
            fh.write(notes)
        rc, out = ctx.run(["gh", "release", "create", "v%s" % (ctx.version,),
                           "--title", "v%s" % (ctx.version,),
                           "--notes-file", notes_path])
    finally:
        try:
            os.remove(notes_path)
        except OSError:
            pass
    if rc != 0:
        return False, "gh release create failed: %s" % (excerpt(out),)
    return True, "created the GitHub Release for v%s; %s" % (
        ctx.version, describe_body_plan(plan))


def step_check_published(ctx):
    rc, out = ctx.run(["python3", "tools/check-release-published.py"])
    if rc != 0:
        return False, "check-release-published.py: %s" % (excerpt(out),)
    return True, excerpt(out)


STEP_FUNCS = {
    "preflight": step_preflight,
    "bump-version": step_bump_version,
    "finalize-changelog": step_finalize_changelog,
    "followers": step_followers,
    "verify-release": step_verify_release,
    "commit": step_commit,
    "push-ci-branch": step_push_ci_branch,
    "wait-ci": step_wait_ci,
    "tag": step_tag,
    "push-main-tag": step_push_main_tag,
    "gh-release": step_gh_release,
    "check-published": step_check_published,
}


def resume_command(ctx):
    words = ["python3", "tools/release.py", "run", "--version", ctx.version,
             "--state", ctx.state_path]
    if ctx.push:
        words.append("--push")
    return " ".join(words)


def run_pipeline(ctx, out=None):
    """Runs every step not already `done` in `ctx.state`, in order. Returns
    `(exit_code, last_detail)`. Writes `ctx.state` to `ctx.state_path` after
    EVERY step, so a process killed mid-pipeline leaves a state file that
    names exactly what finished.

    The one place a remote step is skipped without `--push`: recorded
    `skipped`, which `step_done` does not count, so the same step runs on a
    later `--push` run over this state file."""
    out = out if out is not None else sys.stdout
    ctx.state.setdefault("version", ctx.version)
    if ctx.state.get("version") != ctx.version:
        detail = ("the state file at %s already tracks a release for %s, not "
                  "%s - use --state to start a fresh one, or finish that "
                  "release first" % (ctx.state_path, ctx.state.get("version"),
                                     ctx.version))
        out.write(detail + "\n")
        return 2, detail
    skipped = []
    for name in STEPS:
        if step_done(ctx.state, name):
            out.write("== %-16s skipped (already done)\n" % (name,))
            continue
        if _skip_remote(name, ctx):
            mark(ctx.state, name, "skipped", "no --push given; nothing run")
            save_state(ctx.state_path, ctx.state)
            out.write("== %-16s skipped (no --push given)\n" % (name,))
            skipped.append(name)
            continue
        out.write("-> %s\n" % (name,))
        func = STEP_FUNCS[name]
        try:
            ok, detail = func(ctx)
        except Exception as exc:                                  # noqa: BLE001
            ok, detail = False, "%s: %s" % (type(exc).__name__, exc)
        mark(ctx.state, name, "done" if ok else "failed", detail)
        save_state(ctx.state_path, ctx.state)
        if not ok:
            out.write("\nRELEASE STOPPED at %r:\n  %s\n\n" % (name, detail))
            out.write("Resume with:\n  %s\n" % (resume_command(ctx),))
            return 1, detail
        out.write("   ok: %s\n" % (detail,))
    if skipped:
        detail = ("release v%s prepared locally and nothing was published: "
                  "%s skipped (no --push given)" % (ctx.version,
                                                    ", ".join(skipped)))
        out.write("\n%s.\nPublish with:\n  %s --push\n"
                  % (detail, resume_command(ctx)))
        return 0, detail
    out.write("\nRELEASE v%s COMPLETE.\n" % (ctx.version,))
    return 0, "complete"


# --- command line ----------------------------------------------------------------
def parse_run_argv(argv):
    """`{"push", "version", "state"}` or None on a bad argument list."""
    push = False
    version = None
    state = None
    i = 0
    while i < len(argv):
        word = argv[i]
        if word == "--push":
            push = True
        elif word == "--version":
            i += 1
            if i >= len(argv):
                return None
            version = argv[i]
        elif word == "--state":
            i += 1
            if i >= len(argv):
                return None
            state = argv[i]
        else:
            return None
        i += 1
    return {"push": push, "version": version, "state": state}


def cmd_run(argv, repo=None, runner=None, out=None):
    repo = repo or REPO
    parsed = parse_run_argv(argv)
    if parsed is None:
        sys.stderr.write(USAGE)
        return 2
    state_path = parsed["state"] or default_state_path(repo)
    state = load_state(state_path)
    if not parsed["state"]:
        state, line = set_aside_finished(state_path, state, parsed["version"])
        if line:
            (out if out is not None else sys.stdout).write(line + "\n")
    version = parsed["version"] or state.get("version")
    if not version:
        sys.stderr.write("release.py: --version is required for a first "
                         "run (none is recorded at %s)\n" % (state_path,))
        return 2
    ctx = Context(repo, version, parsed["push"], runner=runner, state=state,
                 state_path=state_path)
    code, _detail = run_pipeline(ctx, out=out)
    return 0 if code == 0 else 1


def cmd_ci(argv, repo=None, runner=None, out=None):
    repo = repo or REPO
    out = out if out is not None else sys.stdout
    if len(argv) != 1:
        sys.stderr.write(USAGE)
        return 2
    ref = argv[0]
    ctx = Context(repo, version=None, push=True, runner=runner)
    ok, detail = dispatch_ci(ctx, ref)
    if ok:
        out.write(detail + "\n")
        ok, detail = wait_ci(ctx, ref)
    out.write(detail + "\n")
    return 0 if ok else 1


def cmd_permitted(argv, out=None):
    """Print `ok: ...` or `refused: ...` for `release_verdict` and exit 0 or 1.

    What `tools/verify.sh --release` runs for its open-bug step, so that step
    is the guard's own answer - bypass included - and not a count of its own.
    `--repo DIR` asks another tree's plan; the default is this repository."""
    out = out if out is not None else sys.stdout
    repo = REPO
    if len(argv) == 2 and argv[0] == "--repo":
        repo = argv[1]
    elif argv:
        sys.stderr.write(USAGE)
        return 2
    allowed, text = release_verdict(repo)
    out.write("%s: %s\n" % ("ok" if allowed else "refused", text))
    return 0 if allowed else 1


def cmd_changelog_check(argv, repo=None, out=None):
    """Print one line per problem with `changelog.d/` and exit 1, or exit 0
    printing nothing wrong: a fragment the release would refuse (no kind, an
    unknown kind, empty, a heading of its own). With `--version X.Y.Z`, also
    the release's own question - that `## [X.Y.Z]` ends with what the
    fragments assemble to, and that none is left beside it once it exists.
    What `tools/verify.sh` runs, in its lint slice without a version and in
    its release slice with one."""
    out = out if out is not None else sys.stdout
    repo = repo or REPO
    version = None
    rest = list(argv)
    while rest:
        if len(rest) >= 2 and rest[0] == "--repo":
            repo = rest[1]
        elif len(rest) >= 2 and rest[0] == "--version":
            version = rest[1]
        else:
            sys.stderr.write(USAGE)
            return 2
        rest = rest[2:]
    findings = fragment_findings(repo)
    if version:
        findings += (assembled_findings(repo, version)
                     or unconsumed_findings(repo, version))
    for line in findings:
        out.write(line + "\n")
    if not findings:
        out.write("changelog.d: %d fragment(s), none the release would "
                  "refuse\n" % (len(read_fragments(repo)[0]),))
    return 1 if findings else 0


def route_subcommand(argv):
    """`(subcommand, rest)` - `run` is implicit, so `release.py --push` reads
    exactly as `release.py run --push` does. Both forms run the same `cmd_run`,
    which asks `release_permitted` the same question regardless of which
    spelling a reader typed."""
    if argv and argv[0] in ("run", "ci", "permitted", "changelog-check"):
        return argv[0], argv[1:]
    return "run", argv


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if "--selftest" in argv:
        return _selftest()
    sub, rest = route_subcommand(argv)
    if sub == "ci":
        return cmd_ci(rest)
    if sub == "permitted":
        return cmd_permitted(rest)
    if sub == "changelog-check":
        return cmd_changelog_check(rest)
    return cmd_run(rest)


# --- selftest ---------------------------------------------------------------
_PROBE_TEXTS = frozenset(" ".join(p) for p in (NODE_PROBE, PLAYWRIGHT_PROBE))


class FakeRunner(object):
    """A scripted `runner`: `responses` is `[(predicate, (rc, out)), ...]`,
    checked in order against the command rendered as one string, so a case
    can fail exactly one step by matching a substring of it. A result may be
    a callable taking that string, for an answer that depends on what ran
    before it (`_faithful_responses`). Records every call so a case can
    assert what did, or did not, run."""

    def __init__(self, responses=None, default=(0, ""), call_limit=200):
        self.calls = []
        self.call_limit = call_limit
        self.responses = list(responses or [])
        self.default = default

    def __call__(self, args, cwd=None):
        text = args if isinstance(args, str) else " ".join(str(a) for a in args)
        self.calls.append(text)
        if len(self.calls) > self.call_limit:
            # A loop that polls (`wait_ci`) ends here instead of at its
            # timeout, and the recorded list stays small enough to print.
            return 1, "fake runner: more than %d calls" % (self.call_limit,)
        for predicate, result in self.responses:
            if predicate(text):
                return result(text) if callable(result) else result
        if text in _PROBE_TEXTS:
            # A runner that scripts nothing about the machine's tools has
            # node and playwright, as the checkout being released does.
            return 0, ""
        return self.default


def _new_world():
    """What a faithful fake remembers across runners - one release attempt
    and its resume share it, because the repository and the remote outlive
    the process that touched them."""
    return {"head": "0ldhead0", "committed": False, "tagged": False,
            "pushedSha": None}


def _faithful_responses(world, version="9.9.9"):
    """The answers git, `verify.sh` and `gh` actually give, as the steps reach
    them, so a case cannot pass on an order or a ref the real tools refuse.

    - `git push origin HEAD:refs/heads/ci/v...` creates NO local branch, so
      `git rev-parse ci/v...` fails exactly as it does in a real clone after
      that push; only `origin/ci/v...` resolves, and only once pushed.
    - `verify.sh --release` ends by asking whether HEAD carries the pages the
      followers re-rendered, so it is red until a commit has been recorded.
    - `gh run list` reports a green run for the commit that was pushed."""
    sha = "c0mm1tted"
    tag = "v%s" % (version,)
    branch = "ci/v%s" % (version,)

    def commit(_text):
        world["committed"] = True
        world["head"] = sha
        return 0, "[main %s] release: %s" % (sha, tag)

    def tag_it(_text):
        world["tagged"] = True
        return 0, ""

    def rev_parse_tag(_text):
        if world["tagged"]:
            return 0, "7a9000\n"
        return 128, "fatal: ambiguous argument '%s': unknown revision" % (tag,)

    def rev_parse_remote(_text):
        if world["pushedSha"]:
            return 0, world["pushedSha"] + "\n"
        return 128, "fatal: ambiguous argument 'origin/%s'" % (branch,)

    def push_ci(_text):
        world["pushedSha"] = world["head"]
        return 0, ""

    def verify(_text):
        if world["committed"]:
            return 0, "verify: every gate green"
        return 1, ("FAIL HEAD carries the published pages: a re-rendered "
                   "page is uncommitted")

    def run_list(_text):
        if not world["pushedSha"]:
            return 0, "[]"
        return 0, json.dumps([{"headSha": world["pushedSha"],
                               "status": "completed", "conclusion": "success",
                               "databaseId": 7}])

    return [
        (lambda c: c == "git rev-parse %s" % (tag,), rev_parse_tag),
        (lambda c: c.startswith("git rev-parse ci/"),
         (128, "fatal: ambiguous argument '%s': unknown revision" % (branch,))),
        (lambda c: c.startswith("git rev-parse origin/ci/"), rev_parse_remote),
        (lambda c: c == "git rev-parse HEAD",
         lambda _t: (0, world["head"] + "\n")),
        (lambda c: c.startswith("git commit"), commit),
        (lambda c: c.startswith("git tag -a"), tag_it),
        (lambda c: c.startswith("git push origin HEAD:refs/heads/ci/"),
         push_ci),
        (lambda c: c == "sh tools/verify.sh --release", verify),
        (lambda c: c.startswith("gh run list"), run_list),
    ]


def _call_list(runner):
    """Every case that prints a fake runner's call list prints it clipped."""
    return excerpt(repr(runner.calls))


_TIER_CLAUSE = ("the release dispatch passes -f tier=release, and a dispatch "
                "with no input runs the per-run tier")


def _workflow_tier_input(text):
    """`{"default", "options"}` of the `tier` input under `workflow_dispatch:`,
    or None when the workflow declares no such input. Read by indentation, the
    way GitHub nests it: `workflow_dispatch:` > `inputs:` > `tier:` > its keys,
    with `options:` as a block list one level under its key."""
    lines = text.splitlines()
    path = ("workflow_dispatch", "inputs", "tier")
    depth = []                       # indents of the path keys matched so far
    found = None
    keys = {}
    options = []
    in_options = None
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if found is not None:
            if indent <= found:
                break
            if in_options is not None and indent > in_options \
                    and stripped.startswith("- "):
                options.append(stripped[2:].strip().strip("'\""))
                continue
            in_options = None
            key, _sep, value = stripped.partition(":")
            if key == "options" and not value.strip():
                in_options = indent
            else:
                keys[key] = value.strip().strip("'\"")
            continue
        while depth and indent <= depth[-1]:
            depth.pop()
        if len(depth) < len(path) and stripped == path[len(depth)] + ":":
            depth.append(indent)
            if len(depth) == len(path):
                found = indent
    if found is None:
        return None
    return {"default": keys.get("default"), "options": options}


def _read_text(path):
    """A case's whole-file read, closed by a `with` rather than left to the
    collector."""
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def _write_text(path, text):
    """A case's whole-file write, closed - and so flushed - before the next
    reader of the file runs."""
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _fixture_repo(bugs=None, meta=None, phases=None):
    """A scratch tree carrying just what the steps under test read: the plan
    (for `preflight`), `plugin.json` (for `bump-version`), `CHANGELOG.md` and
    the README. `meta` is merged into the plan's `meta` and `phases` replaces
    its phase list, for a case that needs a held phase. Never touches the
    real repository and is removed by the caller."""
    root = tempfile.mkdtemp(prefix="release-fixture-")
    os.makedirs(os.path.join(root, "docs", "audit"))
    os.makedirs(os.path.join(root, os.path.dirname(PLUGIN_JSON_REL)),
               exist_ok=True)
    os.makedirs(os.path.join(root, os.path.dirname(README_REL)), exist_ok=True)
    with io.open(os.path.join(root, "docs", "audit", "audit-plan.json"),
                "w", encoding="utf-8") as fh:
        json.dump({"meta": dict({"version": 2}, **(meta or {})),
                   "phases": phases or [], "bugs": bugs or []}, fh)
    with io.open(os.path.join(root, PLUGIN_JSON_REL), "w",
                encoding="utf-8") as fh:
        json.dump({"name": "audit", "version": "1.0.0"}, fh)
    with io.open(os.path.join(root, CHANGELOG_REL), "w",
                encoding="utf-8") as fh:
        fh.write("# Changelog\n\n## [Unreleased]\n\n- a change\n")
    with io.open(os.path.join(root, README_REL), "w", encoding="utf-8") as fh:
        fh.write("curl -fsSL https://.../claude-plugins/v1.0.0/x.sh\n")
    return root


def _seed_state(path, version, skipped):
    """Write a state file for `version` with every step `done` except those
    in `skipped`, recorded `skipped` as a run without --push leaves them;
    returns the text written, for a byte-for-byte comparison later."""
    state = {"steps": {}, "version": version, "oldVersion": "3.4.0"}
    for name in STEPS:
        mark(state, name, "skipped" if name in skipped else "done",
             "fixture: %s" % (version,))
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    _write_text(path, json.dumps(state, indent=2))
    return _read_text(path)


def _cases(check):
    from _suite import remove_tree          # tools/_suite.py says why here

    # --- a pinned example is repinned and staged with no edit to this file -----
    tmp = _fixture_repo()
    try:
        folder = os.path.join(tmp, "docs", "examples")
        os.makedirs(folder)
        pinned = {"zz-new-pipeline.yml": "run: git clone --branch v1.0.0 u s\n",
                  "zz-other.yaml": "run: curl https://x/claude-plugins/v1.0.0/a\n"}
        unpinned = {"zz-plain.yml": "# --branch v1.0.0\nrun: echo hi\n"}
        for name, body in dict(pinned, **unpinned).items():
            with io.open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        runner = FakeRunner(default=(0, ""))
        ctx = Context(tmp, "9.9.9", push=False, runner=runner,
                     state={"steps": {}, "version": "9.9.9"},
                     state_path=os.path.join(tmp, "state.json"))
        ok_f, detail_f = step_followers(ctx)
        ok_c, detail_c = step_commit(ctx)
        texts = {n: _read_text(os.path.join(folder, n))
                 for n in list(pinned) + list(unpinned)}
        adds = [c for c in runner.calls if c.startswith("git add")]
        staged = adds[0].split(" ") if adds else []
        check("rl16 a pinned example dropped under docs/examples/ is repinned "
              "to the release tag by the followers step and staged by the "
              "commit step, with no edit to release.py; an unpinned one is "
              "neither: %r / %r / %r" % (detail_f, texts, adds),
              ok_f and ok_c and len(adds) == 1
              and all("v9.9.9" in texts[n] and "v1.0.0" not in texts[n]
                      for n in pinned)
              and texts["zz-plain.yml"] == unpinned["zz-plain.yml"]
              and all("docs/examples/%s" % n in staged for n in pinned)
              and "docs/examples/zz-plain.yml" not in staged
              and "zz-new-pipeline.yml" in detail_f)
    finally:
        remove_tree(tmp)

    # --- preflight refuses before any file is written -------------------------
    tmp = _fixture_repo(bugs=[{"id": "BUG-1", "status": "open",
                              "severity": "high", "title": "a real one"}])
    try:
        runner = FakeRunner(default=(1, "no such tag"))
        ctx = Context(tmp, "9.9.9", push=False, runner=runner,
                     state_path=os.path.join(tmp, "state.json"))
        code, detail = run_pipeline(ctx, out=io.StringIO())
        with io.open(os.path.join(tmp, PLUGIN_JSON_REL), encoding="utf-8") as fh:
            version_after = json.load(fh).get("version")
        check("rl1 with an open bug in the plan, the preflight refuses "
              "before any file is written: %r" % (detail,),
              code == 1 and "BUG-1" in detail and version_after == "1.0.0")
        check("rl1b ...and only the tag-freshness check ran - bump-version "
              "was never reached, so no write happened to miss",
              step_done(ctx.state, "preflight") is False
              and "bump-version" not in ctx.state.get("steps", {}))
    finally:
        remove_tree(tmp)

    # --- preflight asks whether the screenshot step can run -------------------
    def _probe_case(label, answers):
        tmp = _fixture_repo()
        try:
            names = (PLUGIN_JSON_REL, CHANGELOG_REL)
            before = [_read_text(os.path.join(tmp, rel)) for rel in names]
            runner = FakeRunner(answers, default=(1, "no such tag"))
            ctx = Context(tmp, "9.9.9", push=False, runner=runner,
                          state_path=os.path.join(tmp, "state.json"))
            code, detail = run_pipeline(ctx, out=io.StringIO())
            after = [_read_text(os.path.join(tmp, rel)) for rel in names]
            return {"label": label, "code": code, "detail": detail,
                    "ctx": ctx, "calls": runner.calls, "tmp": tmp,
                    "unchanged": before == after}
        finally:
            remove_tree(tmp)

    no_playwright = _probe_case("pw", [(
        lambda c: c == " ".join(PLAYWRIGHT_PROBE),
        (1, "Error: Cannot find module 'playwright'"))])
    check("rl43 with playwright unresolvable the preflight refuses, naming "
          "playwright, the directory it was asked in and `npm ci`, and no "
          "later step ran: %r" % (no_playwright["detail"],),
          no_playwright["code"] == 1
          and "playwright" in no_playwright["detail"]
          and no_playwright["tmp"] in no_playwright["detail"]
          and "npm ci" in no_playwright["detail"]
          and "bump-version" not in no_playwright["ctx"].state["steps"]
          and not any("capture-screenshots" in c
                      for c in no_playwright["calls"]))
    check("rl43b ...and plugin.json and CHANGELOG.md are unchanged",
          no_playwright["unchanged"])

    no_node = _probe_case("node", [(
        lambda c: c == " ".join(NODE_PROBE),
        (1, "could not run ['node', '--version']: [Errno 2] No such file "
            "or directory: 'node'")),
        (lambda c: c == " ".join(PLAYWRIGHT_PROBE),
         (1, "could not run ['node']: no such file"))])
    check("rl44 with node absent the refusal names node and not playwright, "
          "and the playwright probe is never asked: %r"
          % (no_node["detail"],),
          no_node["code"] == 1 and "node is not available" in no_node["detail"]
          and "playwright" not in no_node["detail"]
          and "npm ci" in no_node["detail"]
          and not any(c == " ".join(PLAYWRIGHT_PROBE)
                      for c in no_node["calls"])
          and no_node["unchanged"])

    both = _fixture_repo()
    try:
        ctx = Context(both, "9.9.9", push=False,
                      runner=FakeRunner(default=(1, "no such tag")),
                      state_path=os.path.join(both, "state.json"))
        verdict = release_verdict(both)[1]
        ok, note = step_preflight(ctx)
        check("rl45 with node and playwright both present the preflight "
              "passes, its note keeps the verdict and the tag sentence, and "
              "says the screenshot dependency resolved: %r" % (note,),
              ok and note.startswith("%s; tag v9.9.9 is free; " % (verdict,))
              and "screenshot dependency resolved" in note)
    finally:
        remove_tree(both)

    # --- without --push, no publishing command is ever issued ------------------
    tmp = _fixture_repo()
    try:
        world = _new_world()
        state_path = os.path.join(tmp, "state.json")
        runner = FakeRunner(_faithful_responses(world))
        ctx = Context(tmp, "9.9.9", push=False, runner=runner,
                     state_path=state_path)
        printed = io.StringIO()
        code, _detail = run_pipeline(ctx, out=printed)
        publishing = [c for c in runner.calls
                     if ("git push" in c or "gh release create" in c
                         or "gh workflow run" in c)]
        check("rl2 a full run with no --push reaches the end green and "
              "issues no push, no `gh workflow run` and no `gh release "
              "create`: %s" % (_call_list(runner),),
              code == 0 and not publishing)
        statuses = [(ctx.state["steps"].get(name) or {}).get("status")
                    for name in REMOTE_STEPS]
        check("rl2b ...and every remote step is recorded `skipped`, never "
              "`done` - a `done` would let a later --push run skip it and "
              "publish nothing: %r" % (statuses,),
              statuses == ["skipped"] * len(REMOTE_STEPS))
        check("rl2d ...and the run does not claim a COMPLETE release, saying "
              "instead that nothing was published: %r"
              % (excerpt(printed.getvalue()[-300:]),),
              "COMPLETE" not in printed.getvalue()
              and "nothing was published" in printed.getvalue())

        runner2 = FakeRunner(_faithful_responses(world))
        ctx2 = Context(tmp, "9.9.9", push=True, runner=runner2,
                      state=load_state(state_path), state_path=state_path,
                      poll_interval=0, ci_timeout=2)
        printed2 = io.StringIO()
        code2, detail2 = run_pipeline(ctx2, out=printed2)
        published = [c for c in runner2.calls
                     if c.startswith("git push origin")
                     or c.startswith("gh release create")]
        check("rl2c the same state file run again WITH --push publishes - "
              "the ci branch, main, the tag and the GitHub Release are all "
              "pushed - and only then prints COMPLETE: %r / %s"
              % (detail2, _call_list(runner2)),
              code2 == 0 and "COMPLETE" in printed2.getvalue()
              and [c.split(" ")[3] if c.startswith("git push") else "release"
                   for c in published]
              == ["HEAD:refs/heads/ci/v9.9.9", "main", "v9.9.9", "release"]
              and all(step_done(ctx2.state, name) for name in REMOTE_STEPS))
        check("rl2e ...and the local steps that already ran are not run a "
              "second time by that --push run: %s" % (_call_list(runner2),),
              not any(c.startswith("git commit") or c.startswith("git tag -a")
                      or "verify.sh" in c for c in runner2.calls))
    finally:
        remove_tree(tmp)

    # --- the order and the refs a REAL run meets --------------------------------
    tmp = _fixture_repo()
    try:
        world = _new_world()
        runner = FakeRunner(_faithful_responses(world))
        ctx = Context(tmp, "9.9.9", push=True, runner=runner,
                     state_path=os.path.join(tmp, "state.json"),
                     poll_interval=0, ci_timeout=2)
        code, detail = run_pipeline(ctx, out=io.StringIO())
        commit_at = [i for i, c in enumerate(runner.calls)
                     if c.startswith("git commit")]
        verify_at = [i for i, c in enumerate(runner.calls)
                     if c == "sh tools/verify.sh --release"]
        check("rl12 `verify.sh --release` runs once, AFTER the release "
              "commit - its HEAD-carries-the-pages arm is red before one, so "
              "a full --push run over a faithful fake goes green: %r / %s"
              % (detail, _call_list(runner)),
              code == 0 and len(commit_at) == 1 and len(verify_at) == 1
              and commit_at[0] < verify_at[0])
        check("rl13 wait-ci never asks git for the bare `ci/v...` name the "
              "push does not create, and waits on the commit that was "
              "pushed: %r / %s" % (ctx.state.get("ciSha"), _call_list(runner)),
              not any(c.startswith("git rev-parse ci/") for c in runner.calls)
              and ctx.state.get("ciSha") == "c0mm1tted"
              and "c0mm1tted" in (ctx.state["steps"].get("wait-ci")
                                  or {}).get("detail", ""))
        released = [c for c in runner.calls if c.startswith("gh workflow run")]
        check("rt1 %s (the release pipeline's dispatch: %r)"
              % (_TIER_CLAUSE, released),
              released == ["gh workflow run ci.yml --ref ci/v9.9.9 "
                           "-f tier=release"])
    finally:
        remove_tree(tmp)

    # --- a phase's CI dispatch passes no input, and the workflow reads that ----
    # as the per-run tier: the drive's cadence and `release.py ci` both dispatch
    # with `--ref` alone, so the default IS what every non-release run gets.
    phase_runner = FakeRunner(_faithful_responses(_new_world()))
    cmd_ci(["ci/p999"], repo=REPO, runner=phase_runner, out=io.StringIO())
    phase_dispatch = [c for c in phase_runner.calls
                      if c.startswith("gh workflow run")]
    with io.open(os.path.join(REPO, ".github", "workflows", "ci.yml"),
                 encoding="utf-8") as fh:
        workflow = fh.read()
    tier_input = _workflow_tier_input(workflow)
    check("rt2 %s (a phase dispatch %r; the workflow's tier input %r)"
          % (_TIER_CLAUSE, phase_dispatch, tier_input),
          phase_dispatch == ["gh workflow run ci.yml --ref ci/p999"]
          and tier_input == {"default": "per-run",
                             "options": ["per-run", "release"]})
    # The second direction: a workflow defaulting to the release tier, or with
    # no tier input at all, must not read as one that runs the per-run tier.
    as_release = _workflow_tier_input(
        workflow.replace("default: per-run", "default: release"))
    no_input = _workflow_tier_input("on:\n  workflow_dispatch:\njobs:\n")
    check("rt3 %s (a workflow defaulting to release reads %r, one with no "
          "tier input reads %r)" % (_TIER_CLAUSE, as_release, no_input),
          (as_release or {}).get("default") == "release" and no_input is None)

    # --- a red at the CI step stops there, and resume starts there -------------
    tmp = _fixture_repo()
    try:
        state_path = os.path.join(tmp, "state.json")
        world = _new_world()
        red_run = (lambda c: c.startswith("gh run list"),
                   lambda _t: (0, json.dumps([{
                       "headSha": world["pushedSha"], "status": "completed",
                       "conclusion": "failure", "databaseId": 1}])))
        runner = FakeRunner([red_run] + _faithful_responses(world))
        ctx = Context(tmp, "9.9.9", push=True, runner=runner,
                     state_path=state_path, poll_interval=0, ci_timeout=2)
        code, detail = run_pipeline(ctx, out=io.StringIO())
        check("rl3 a fake run that goes red at the CI step stops there, "
              "naming the step and the conclusion: %r" % (detail,),
              code == 1 and "FAILED" in detail
              and step_done(ctx.state, "wait-ci") is False)
        check("rl3b ...and the steps before it - preflight through "
              "push-ci-branch - are recorded done, so a resume does not "
              "redo the bump",
              all(step_done(ctx.state, name) for name in
                  ("preflight", "bump-version", "finalize-changelog",
                   "followers", "verify-release", "commit",
                   "push-ci-branch")))
        check("rl3c the resume command this run prints names the version "
              "and the state file, with --push carried through",
              resume_command(ctx) == (
                  "python3 tools/release.py run --version 9.9.9 --state %s "
                  "--push" % (state_path,)))

        with io.open(os.path.join(tmp, PLUGIN_JSON_REL), encoding="utf-8") as fh:
            version_after_red = json.load(fh).get("version")
        check("rl3d bump-version actually ran on the first attempt (it is "
              "the earlier step, not the failing one): %r" % (version_after_red,),
              version_after_red == "9.9.9")

        # Resume: the CI run now succeeds.
        bumps_before_resume = len(
            [c for c in runner.calls if c.startswith("git tag")])
        resumed_state = load_state(state_path)
        runner2 = FakeRunner(_faithful_responses(world))
        ctx2 = Context(tmp, "9.9.9", push=True, runner=runner2,
                      state=resumed_state, state_path=state_path,
                      poll_interval=0, ci_timeout=2)
        code2, detail2 = run_pipeline(ctx2, out=io.StringIO())
        check("rl4 resuming starts at the CI step and finishes green: %r"
              % (detail2,), code2 == 0)
        check("rl4b ...and the earlier steps did not run again on resume - "
              "no second push of the ci branch and no second `examples/"
              "report.sh` (both already recorded done): %s"
              % (_call_list(runner2),),
              bumps_before_resume == 0
              and not any(c.startswith("git push origin HEAD:refs/heads/")
                         for c in runner2.calls)
              and not any("report.sh" in c for c in runner2.calls))
        check("rl4c ...and `gh workflow run` was not issued a second time - "
              "the already-pushed branch is not re-dispatched on resume",
              not any("gh workflow run" in c for c in runner2.calls))
    finally:
        remove_tree(tmp)

    # --- a stop at EVERY step resumes there, and only there ---------------------
    # One row per step: how to make that step (and only it) red on the first
    # run, and how to repair the fixture before the resume. The second run's
    # runner carries no fault, so what it calls is what the resume re-ran.
    signature = {
        "preflight": "git rev-parse v9.9.9",
        "followers": "capture-screenshots.mjs",
        "commit": "git commit",
        "verify-release": "sh tools/verify.sh --release",
        "push-ci-branch": "git push origin HEAD:refs/heads/",
        "wait-ci": "gh run list",
        "tag": "git tag -a",
        "push-main-tag": "git push origin main",
        "gh-release": "gh release create",
        "check-published": "check-release-published.py",
    }

    def _failing(needle, result):
        return [(lambda c: needle in c, result)]

    def _write(root, rel, text):
        with io.open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
            fh.write(text)

    good_changelog = "# Changelog\n\n## [Unreleased]\n\n- a change\n"
    good_plugin = json.dumps({"name": "audit", "version": "1.0.0"})
    rows = {
        "preflight": {"faults": _failing("git rev-parse v9.9.9",
                                         (0, "an existing tag\n"))},
        "bump-version": {
            # Nothing a fake can answer makes bump-version red while letting
            # preflight (which reads the same file) through, so this row
            # starts with preflight already recorded and an unparseable file.
            "seed": ("preflight",),
            "break": lambda root: _write(root, PLUGIN_JSON_REL, "{not json"),
            "repair": lambda root: _write(root, PLUGIN_JSON_REL, good_plugin)},
        "finalize-changelog": {
            "break": lambda root: _write(root, CHANGELOG_REL, "# Changelog\n"),
            "repair": lambda root: _write(root, CHANGELOG_REL, good_changelog)},
        "followers": {"faults": _failing("capture-screenshots.mjs",
                                         (1, "no browser"))},
        "commit": {"faults": _failing("git commit", (1, "hook refused"))},
        "verify-release": {"faults": _failing("tools/verify.sh",
                                              (1, "a gate is red"))},
        "push-ci-branch": {"faults": _failing("git push origin HEAD:",
                                              (1, "rejected"))},
        "wait-ci": {"faults": None},
        "tag": {"faults": _failing("git tag -a", (1, "tag refused"))},
        "push-main-tag": {"faults": _failing("git push origin main",
                                             (1, "rejected"))},
        "gh-release": {"faults": _failing("gh release create",
                                          (1, "HTTP 502"))},
        "check-published": {"faults": _failing("check-release-published.py",
                                               (1, "Latest names v1.0.0"))},
    }
    check("rl15 the resume table has exactly one row per step, in STEPS "
          "order: %r" % (sorted(set(STEPS) ^ set(rows)),),
          sorted(rows) == sorted(STEPS))
    for index, name in enumerate(STEPS):
        row = rows.get(name) or {}
        earlier = STEPS[:index]
        tmp = _fixture_repo()
        try:
            world = _new_world()
            state_path = os.path.join(tmp, "state.json")
            state = {"steps": {}, "version": "9.9.9"}
            for seeded in row.get("seed", ()):
                mark(state, seeded, "done", "fixture: pre-seeded done")
                state["oldVersion"] = "1.0.0"
            if row.get("break"):
                row["break"](tmp)
            faults = row.get("faults") or []
            if name == "wait-ci":
                faults = [(lambda c: c.startswith("gh run list"),
                           lambda _t: (0, json.dumps([{
                               "headSha": world["pushedSha"],
                               "status": "completed", "conclusion": "failure",
                               "databaseId": 3}])))]
            runner = FakeRunner(faults + _faithful_responses(world))
            ctx = Context(tmp, "9.9.9", push=True, runner=runner, state=state,
                         state_path=state_path, poll_interval=0, ci_timeout=2)
            code1, detail1 = run_pipeline(ctx, out=io.StringIO())
            first_ok = (code1 == 1
                        and (ctx.state["steps"].get(name) or {}).get("status")
                        == "failed"
                        and all(step_done(ctx.state, e) for e in earlier))
            if row.get("repair"):
                row["repair"](tmp)
            runner2 = FakeRunner(_faithful_responses(world))
            ctx2 = Context(tmp, "9.9.9", push=True, runner=runner2,
                          state=load_state(state_path), state_path=state_path,
                          poll_interval=0, ci_timeout=2)
            printed2 = io.StringIO()
            code2, detail2 = run_pipeline(ctx2, out=printed2)
            text2 = printed2.getvalue()
            reran = [e for e in earlier
                     if "== %-16s skipped (already done)" % (e,) not in text2
                     or (e in signature
                         and any(signature[e] in c for c in runner2.calls))]
            own = signature.get(name)
            check("rl14 %s: a first run red at %s stops there with every "
                  "earlier step done, and the resume re-runs %s and no "
                  "earlier step, then finishes: first %r / resume %r / "
                  "re-ran %r / %s"
                  % (name, name, name, excerpt(detail1, 160),
                     excerpt(detail2, 160), reran, _call_list(runner2)),
                  first_ok and code2 == 0 and not reran
                  and ("-> %s\n" % (name,)) in text2
                  and (own is None or any(own in c for c in runner2.calls)))
        finally:
            remove_tree(tmp)

    # --- release_permitted: asked again before every remote step, not only -----
    # at preflight, because a bug can be filed in the gap a CI wait leaves open.
    _pre_remote = ("preflight", "bump-version", "finalize-changelog",
                  "followers", "verify-release", "commit")

    tmp = _fixture_repo()
    try:
        state_path = os.path.join(tmp, "state.json")
        state = {"steps": {}, "version": "9.9.9", "oldVersion": "1.0.0"}
        for name in _pre_remote:
            mark(state, name, "done", "fixture: pre-seeded done")
        plan_path = os.path.join(tmp, "docs", "audit", "audit-plan.json")
        with io.open(plan_path, encoding="utf-8") as fh:
            plan = json.load(fh)
        plan["bugs"] = [{"id": "BUG-9", "status": "open", "severity": "high",
                         "title": "filed mid-release"}]
        with io.open(plan_path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        runner = FakeRunner(default=(0, ""))
        ctx = Context(tmp, "9.9.9", push=True, runner=runner, state=state,
                     state_path=state_path, poll_interval=0, ci_timeout=2)
        code, detail = run_pipeline(ctx, out=io.StringIO())
        check("rl8 a bug filed in the plan after preflight ran stops the run "
              "at the next remote step, naming the bug, with no push issued: "
              "%r / %s" % (detail, _call_list(runner)),
              code == 1 and "BUG-9" in detail
              and step_done(ctx.state, "push-ci-branch") is False
              and not runner.calls)
    finally:
        remove_tree(tmp)

    # A run that never appears: the fake ends the poll, not the 60s timeout,
    # and the failure text built from its call list stays short.
    runner = FakeRunner(default=(0, "[]"), call_limit=50)
    tmp = _fixture_repo()
    try:
        ctx = Context(tmp, "9.9.9", push=False, runner=runner,
                     poll_interval=0, ci_timeout=60)
        began = time.time()
        ok, detail = wait_ci(ctx, "audit/some-branch")
        waited = time.time() - began
    finally:
        remove_tree(tmp)
    message = "%r / %s" % (detail, excerpt(repr(runner.calls)))
    check("rl8b wait_ci over a fake that never shows a run returns once the "
          "fake's call limit ends the poll, not at its 60s timeout, and the "
          "message naming the call list is bounded (a few KB at most): "
          "%.2fs, %d calls, %d chars"
          % (waited, len(runner.calls), len(message)),
          ok is False and waited < 10 and len(runner.calls) == 51
          and len(message) < 2048 and "[... " in message)

    tmp = _fixture_repo(bugs=[{"id": "BUG-2", "status": "open",
                              "severity": "high", "title": "still open"}])
    try:
        session_id = "release-selftest-session"
        prior = os.environ.get("CLAUDE_CODE_SESSION_ID")
        os.environ["CLAUDE_CODE_SESSION_ID"] = session_id
        try:
            ctx = Context(tmp, "9.9.9", push=False,
                         runner=FakeRunner(default=(1, "no such tag")),
                         state_path=os.path.join(tmp, "state.json"))
            bypass_dir = os.path.join(tmp, ".claude", "state")
            os.makedirs(bypass_dir, exist_ok=True)
            bypass_path = os.path.join(
                bypass_dir, "release-bypass-%s.json" % (session_id,))
            with io.open(bypass_path, "w", encoding="utf-8") as fh:
                json.dump({"armedAtEpoch": time.time(), "ttlSeconds": 3600}, fh)
            allowed, refusal = release_permitted(ctx)
            check("rl9 an armed, unexpired bypass slot for the running "
                  "session lets a plan with an open bug through: %r"
                  % (refusal,), allowed is True and refusal is None)

            with io.open(bypass_path, "w", encoding="utf-8") as fh:
                json.dump({"armedAtEpoch": time.time() - 7200,
                          "ttlSeconds": 3600}, fh)
            allowed2, refusal2 = release_permitted(ctx)
            check("rl10 an expired bypass slot does not let the same bug "
                  "through: %r" % (refusal2,),
                  allowed2 is False and "BUG-2" in (refusal2 or ""))
        finally:
            if prior is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = prior
    finally:
        remove_tree(tmp)

    tmp = _fixture_repo(bugs=[{"id": "BUG-3", "status": "open",
                              "severity": "high", "title": "no session"}])
    try:
        prior = os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        try:
            ctx = Context(tmp, "9.9.9", push=False,
                         runner=FakeRunner(default=(1, "no such tag")),
                         state_path=os.path.join(tmp, "state.json"))
            allowed, refusal = release_permitted(ctx)
            check("rl11 a bug in the plan with no session id set at all is "
                  "refused - no bypass slot can be looked up for a session "
                  "that does not exist: %r" % (refusal,),
                  allowed is False and "BUG-3" in (refusal or ""))
        finally:
            if prior is not None:
                os.environ["CLAUDE_CODE_SESSION_ID"] = prior
    finally:
        remove_tree(tmp)

    # --- `permitted`: the ONE question `verify.sh --release` asks about open bugs
    # and held phases. Each case below is the same plan read under a different
    # bypass slot, so the only thing that separates a green from a red is the
    # slot - which is what a reader that re-asked the question its own way
    # (counting open bugs and knowing no slot) would get wrong.
    mine, other = "permitted-selftest-mine", "permitted-selftest-other"
    bug = {"id": "BUG-4", "status": "open", "severity": "high",
           "title": "left open on purpose"}
    held_meta = {"fullGate": ["full"], "buildCommands": {"full": "echo full"}}
    held_phases = [{"id": "P7", "title": "p", "status": "done",
                    "mergedAt": "2026-01-01T00:00:00Z",
                    "mergedHead": "a" * 40, "tasks": []}]

    def arm_slot(repo, session, age=0):
        state_dir = os.path.join(repo, ".claude", "state")
        if not os.path.isdir(state_dir):
            os.makedirs(state_dir)
        with io.open(os.path.join(state_dir,
                                 "release-bypass-%s.json" % (session,)),
                    "w", encoding="utf-8") as fh:
            json.dump({"armedAtEpoch": time.time() - age,
                      "ttlSeconds": 3600}, fh)

    def ask(repo, session):
        prior = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if session is None:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        else:
            os.environ["CLAUDE_CODE_SESSION_ID"] = session
        try:
            printed = io.StringIO()
            code = cmd_permitted(["--repo", repo], out=printed)
            return code, printed.getvalue()
        finally:
            if prior is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = prior

    for half, name_of, build in (
            ("open bug", "BUG-4", lambda: _fixture_repo(bugs=[bug])),
            ("held phase", "P7", lambda: _fixture_repo(meta=held_meta,
                                                       phases=held_phases))):
        tag = "rl17" if half == "open bug" else "rl18"
        tmp = build()
        try:
            code, said = ask(tmp, mine)
            check("%s a plan carrying %s and no bypass slot at all is "
                  "refused (exit 1) and the line names it: %r"
                  % (tag, ("an open bug" if half == "open bug"
                           else "a held phase"), said),
                  code == 1 and name_of in said
                  and said.startswith("refused: "))
            arm_slot(tmp, mine)
            code, said = ask(tmp, mine)
            check("%sb ...an unexpired slot armed for THIS session releases "
                  "it (exit 0) and the line names what it releases over: %r"
                  % (tag, said),
                  code == 0 and name_of in said and "#release-with-bugs" in said
                  and said.startswith("ok: "))
            arm_slot(tmp, mine, age=7200)
            code, said = ask(tmp, mine)
            check("%sc ...an EXPIRED slot for this session refuses again: %r"
                  % (tag, said), code == 1 and name_of in said)
            arm_slot(tmp, mine, age=7200)
            arm_slot(tmp, other)
            code, said = ask(tmp, mine)
            check("%sd ...a live slot armed for ANOTHER session does not "
                  "release this one: %r" % (tag, said),
                  code == 1 and name_of in said)
            code, said = ask(tmp, None)
            check("%se ...and with no session id at all no slot can be looked "
                  "up, so it refuses: %r" % (tag, said),
                  code == 1 and name_of in said)
        finally:
            remove_tree(tmp)

    # ALLOW, the mutation this is here for: `permitted` refusing every plan.
    tmp = _fixture_repo()
    try:
        code, said = ask(tmp, mine)
        check("rl17f a plan with no open bug and no held phase is permitted "
              "with no slot at all, and says it is: %r" % (said,),
              code == 0 and said.startswith("ok: ") and "no open bug" in said)
    finally:
        remove_tree(tmp)

    # THE COMMAND LINE, through `main` and as a process: the exit status is
    # what `verify.sh` reads, so a function that returned the right number
    # but was never routed from argv would pass every case above.
    tmp = _fixture_repo(bugs=[bug])
    try:
        arm_slot(tmp, mine)
        env = dict(os.environ)
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        script = os.path.join(_HERE, "release.py")
        got = []
        for session in (None, other, mine):
            child_env = dict(env)
            if session is not None:
                child_env["CLAUDE_CODE_SESSION_ID"] = session
            proc = subprocess.run([sys.executable, script, "permitted",
                                  "--repo", tmp], env=child_env,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
            got.append(proc.returncode)
        check("rl19 `release.py permitted --repo DIR` run as a process exits "
              "1 with no session, 1 for another session's slot and 0 for the "
              "armed one: %r" % (got,), got == [1, 1, 0])
        check("rl19b `permitted` with an unknown argument is a usage error "
              "(exit 2), not a pass",
              main(["permitted", "--wat"]) == 2)
    finally:
        remove_tree(tmp)

    # THE SH STEP ITSELF: the function `verify.sh --release` runs, cut out of
    # the file and run under `sh` over a scratch tree holding a copy of this
    # script and of the guard, so it asks that tree's plan and never this
    # repository's. POSIX only: it needs `sh` and a symlink to scripts/.
    with io.open(os.path.join(REPO, "tools", "verify.sh"),
                encoding="utf-8") as fh:
        verify_text = fh.read()
    step = re.search(r"^no_open_bugs\(\) \{\n.*?^\}\n", verify_text,
                    re.S | re.M)
    body = step.group(0) if step else ""
    check("rl20 verify.sh's open-bug step asks `release.py permitted` and no "
          "longer runs its own `--fail-on open-bugs` reader: %r"
          % (body[:160],),
          "release.py permitted" in body
          and "--fail-on open-bugs" not in verify_text
          and "audit-status.py" not in body)
    if os.name == "posix":
        tmp = _fixture_repo(bugs=[bug])
        links = [os.path.join(tmp, "plugins", "audit", name)
                 for name in ("scripts", "hooks")]
        try:
            for rel in (os.path.join("tools", "release.py"),
                        os.path.join(".claude", "hooks", "guard-release.py")):
                os.makedirs(os.path.join(tmp, os.path.dirname(rel)),
                           exist_ok=True)
                shutil.copy(os.path.join(REPO, rel), os.path.join(tmp, rel))
            for link in links:
                os.symlink(os.path.join(REPO, "plugins", "audit",
                                       os.path.basename(link)), link)
            arm_slot(tmp, other)
            codes = []
            for session in (mine, other):
                child_env = dict(env)
                child_env["CLAUDE_CODE_SESSION_ID"] = session
                proc = subprocess.run(["sh", "-c", body + "\nno_open_bugs\n"],
                                     cwd=tmp, env=child_env,
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT)
                codes.append((proc.returncode,
                              b"BUG-4" in proc.stdout))
            check("rl20b the cut-out step run under `sh` over a plan with an "
                  "open bug is red and names it for a session with no slot, "
                  "and green for the session whose slot is armed: %r"
                  % (codes,), codes == [(1, True), (0, True)])
        finally:
            for link in links:
                if os.path.islink(link):
                    os.unlink(link)
            remove_tree(tmp)

    # A PLAN THAT CANNOT BE READ is the refusal the guard gives, not a pass: a
    # pushed tag is never moved, so an unread list refuses rather than guesses.
    # The refusal names the list as UNKNOWN (the guard's own sentence), which a
    # branch that let an unreadable plan through, or answered in its own words,
    # would not say.
    for how, damage in (
            ("is not JSON", lambda plan: _write_text(plan, u"{not json")),
            ("is missing", os.remove)):
        tmp = _fixture_repo()
        try:
            damage(os.path.join(tmp, "docs", "audit", "audit-plan.json"))
            code, said = ask(tmp, mine)
            check("rl21 a plan that %s is refused (exit 1) and the line says "
                  "which list is UNKNOWN: %r" % (how, said),
                  code == 1 and said.startswith("refused: ")
                  and "open bug is UNKNOWN" in said
                  and "merged phase is UNKNOWN" in said)
            # THE SECOND DIRECTION: the refusal is conditional. The guard's
            # `tree_verdict` lets an armed `#release-with-bugs` slot release
            # over an unread list exactly as over a read one - its gr72e pins
            # that pairing; gr18 asserts only the refusal with no slot - so a
            # verdict refusing here regardless would be a second rule.
            arm_slot(tmp, mine)
            code, said = ask(tmp, mine)
            check("rl21b ...a plan that %s and an armed slot for this session "
                  "releases over it, naming what was unread: %r"
                  % (how, said),
                  code == 0 and said.startswith("ok: ")
                  and "UNKNOWN" in said)
        finally:
            remove_tree(tmp)

    # --- a PASSING step says what it released over -----------------------------
    # `verify.sh --release` prints the armed slot's release-over line beneath
    # its row, but the pipeline captures that output and a pass kept none of
    # it; and preflight's note read "no open bug" while a slot released over
    # one. Each run below is the pipeline in process, under a session whose
    # slot is armed or not, so the step notes are what the state file records.
    def pipeline_notes(repo, session, seeded=(), world=None):
        prior = os.environ.get("CLAUDE_CODE_SESSION_ID")
        os.environ["CLAUDE_CODE_SESSION_ID"] = session
        try:
            state = {"steps": {}, "version": "9.9.9", "oldVersion": "1.0.0"}
            for name in seeded:
                mark(state, name, "done", "fixture: pre-seeded done")
            runner = FakeRunner(_faithful_responses(world or _new_world()))
            ctx = Context(repo, "9.9.9", push=False, runner=runner,
                         state=state,
                         state_path=os.path.join(repo, "state.json"))
            code, detail = run_pipeline(ctx, out=io.StringIO())
            notes = dict((name, (entry or {}).get("detail") or "")
                         for name, entry in ctx.state["steps"].items())
            return code, detail, notes
        finally:
            if prior is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = prior

    tmp = _fixture_repo(bugs=[bug])
    try:
        arm_slot(tmp, mine)
        code, detail, notes = pipeline_notes(tmp, mine)
        check("rl24 over an open bug with a slot armed for this session, the "
              "verify-release step's recorded note names the bug it released "
              "over: %r / %r" % (detail, notes.get("verify-release")),
              code == 0
              and notes.get("verify-release", "").count("BUG-4") == 1
              and "#release-with-bugs" in notes.get("verify-release", ""))
        check("rl24b ...and preflight's note names it too, never claiming "
              "the plan holds no open bug: %r" % (notes.get("preflight"),),
              notes.get("preflight", "").count("BUG-4") == 1
              and "no open bug" not in notes.get("preflight", ""))
    finally:
        remove_tree(tmp)

    # THE OTHER DIRECTION: a note that always named a release-over would read
    # a bug into a clean plan. Over a plan holding nothing, both notes say so.
    tmp = _fixture_repo()
    try:
        code, detail, notes = pipeline_notes(tmp, mine)
        check("rl24c over a plan holding nothing, both notes say nothing "
              "holds the release and neither names a bypass: %r"
              % ([notes.get("preflight"), notes.get("verify-release")],),
              code == 0
              and all("no open bug and no held phase" in notes.get(n, "")
                      and "#release-with-bugs" not in notes.get(n, "")
                      for n in ("preflight", "verify-release")))
    finally:
        remove_tree(tmp)

    # A verify run that passed is not the verdict NOW: a slot that expired, or
    # a bug filed, after `verify.sh` asked must stop the step rather than let
    # its pass stand as an answer the reader no longer gives.
    tmp = _fixture_repo(bugs=[bug])
    try:
        world = _new_world()
        world["committed"] = True
        code, detail, notes = pipeline_notes(
            tmp, other, world=world,
            seeded=("preflight", "bump-version", "finalize-changelog",
                    "followers", "commit"))
        check("rl24d a verify run that passed, over a plan the verdict now "
              "refuses, fails the verify-release step naming the bug: %r"
              % (detail,),
              code == 1 and "BUG-4" in detail
              and notes.get("verify-release") == detail)
    finally:
        remove_tree(tmp)

    # ONE DECISION, NOT TWO: `release_verdict` takes the guard's own function
    # and restates none of its control flow. A pin on the source because the
    # failure is a second copy that agrees today - what it reads is what it may
    # not call.
    import ast
    with io.open(os.path.join(_HERE, "release.py"), encoding="utf-8") as fh:
        own_tree = ast.parse(fh.read())
    verdict_fn = [n for n in own_tree.body
                  if isinstance(n, ast.FunctionDef)
                  and n.name == "release_verdict"]
    named = set()
    for node in ast.walk(verdict_fn[0] if verdict_fn else ast.Module(body=[])):
        if isinstance(node, ast.Attribute):
            named.add(node.attr)
        elif isinstance(node, ast.Name):
            named.add(node.id)
    check("rl22 release_verdict asks the guard's tree_verdict and does not "
          "read the lists, the slot or the refusal itself: %r"
          % (sorted(named & {"tree_verdict", "read_bugs", "read_held_phases",
                             "bypass_armed", "refusal"}),),
          bool(verdict_fn) and "tree_verdict" in named
          and not named & {"read_bugs", "read_held_phases", "bypass_armed",
                           "refusal"})

    # EVERY FILE THIS SCRIPT OPENS IS CLOSED BY A `with`, its cases included:
    # an `open(...).read()` leaves the handle to the collector, which closes
    # it at once only on an interpreter that counts references.
    with_opened = set(id(item.context_expr) for node in ast.walk(own_tree)
                      if isinstance(node, (ast.With,))
                      for item in node.items)
    opens = [node for node in ast.walk(own_tree)
             if isinstance(node, ast.Call)
             and ((isinstance(node.func, ast.Name) and node.func.id == "open")
                  or (isinstance(node.func, ast.Attribute)
                      and node.func.attr == "open"
                      and isinstance(node.func.value, ast.Name)
                      and node.func.value.id == "io"))]
    unclosed = sorted(node.lineno for node in opens
                      if id(node) not in with_opened)
    # An empty walk would pass `not unclosed` having read nothing, so the
    # opens it did find are part of the verdict.
    check("rl25 every file release.py opens is opened as a `with` item, so "
          "no handle is left to the collector: lines %r of %d opens read"
          % (unclosed, len(opens)),
          bool(opens) and not unclosed)

    # THE STEP'S ANSWER IS PRINTED EVEN WHEN IT PASSES. `run` keeps a passing
    # step's log, so an armed bypass releasing over an open bug said only `ok`.
    # The functions are cut out of verify.sh and run under `sh` over a plan
    # with an open bug and a slot armed for the running session.
    if os.name == "posix":
        def cut_out(name):
            found = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name),
                              verify_text, re.S | re.M)
            return found.group(0) if found else ""

        tmp = _fixture_repo(bugs=[bug])
        links = [os.path.join(tmp, "plugins", "audit", name)
                 for name in ("scripts", "hooks")]
        try:
            for rel in (os.path.join("tools", "release.py"),
                        os.path.join(".claude", "hooks", "guard-release.py")):
                os.makedirs(os.path.join(tmp, os.path.dirname(rel)),
                           exist_ok=True)
                shutil.copy(os.path.join(REPO, rel), os.path.join(tmp, rel))
            for link in links:
                os.symlink(os.path.join(REPO, "plugins", "audit",
                                       os.path.basename(link)), link)
            arm_slot(tmp, mine)
            os.makedirs(os.path.join(tmp, "wd"))
            funcs = "\n".join(cut_out(n) for n in (
                "record", "show_failure", "run", "run_noted", "no_open_bugs"))
            outcomes = []
            for flags in ("LIST=0 LOUD=0", "LIST=1 LOUD=0"):
                child_env = dict(env)
                child_env["CLAUDE_CODE_SESSION_ID"] = mine
                script = ("%s RESULTS= FAILED=0 WORKDIR=wd\n%s\n"
                          "run_noted 'the plan row' no_open_bugs\n"
                          "echo \"failed=$FAILED\"\n" % (flags, funcs))
                proc = subprocess.run(["sh", "-c", script], cwd=tmp,
                                     env=child_env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT)
                outcomes.append((proc.returncode,
                                 proc.stdout.decode("utf-8", "replace")))
            quiet, listed = outcomes
            check("rl23 a PASSING open-bug step prints what the armed bypass "
                  "releases over, beneath its `ok` row: %r" % (quiet,),
                  quiet[0] == 0 and "failed=0" in quiet[1]
                  and re.search(r"the plan row\s+ok\n", quiet[1])
                  and quiet[1].count("BUG-4") == 1
                  and "#release-with-bugs" in quiet[1])
            # THE OTHER DIRECTION: --list runs nothing, so it prints no verdict.
            check("rl23b ...and under --list the step runs nothing and prints "
                  "no verdict: %r" % (listed,),
                  listed[0] == 0 and "BUG-4" not in listed[1]
                  and "the plan row" in listed[1])
        finally:
            for link in links:
                if os.path.islink(link):
                    os.unlink(link)
            remove_tree(tmp)

    # --- the `ci` step runs alone ------------------------------------------------
    calls = []

    def ci_runner(args, cwd=None):
        text = args if isinstance(args, str) else " ".join(str(a) for a in args)
        calls.append(text)
        if "gh workflow run" in text:
            return 0, "ok"
        if text.startswith("git rev-parse"):
            return 0, "cafef00d\n"
        if "gh run list" in text:
            return 0, json.dumps([{"headSha": "cafef00d", "status": "completed",
                                   "conclusion": "success", "databaseId": 9}])
        return 0, ""

    ctx = Context(REPO, version=None, push=True, runner=ci_runner,
                 poll_interval=0, ci_timeout=2)
    ok, detail = dispatch_ci(ctx, "audit/some-branch")
    ok2, detail2 = ok and wait_ci(ctx, "audit/some-branch")
    check("rl5 `ci <ref>` dispatches ci.yml on the ref and waits for THAT "
          "commit's run, succeeding on a success conclusion: %r / %r"
          % (detail, detail2), ok and ok2 and "succeeded" in detail2)
    check("rl5b a cancelled run is reported as cancelled, never as failed",
          "CANCELLED" in (wait_ci(
              Context(REPO, None, True,
                     runner=lambda a, cwd=None: (
                         (0, json.dumps([{"headSha": "cafef00d",
                                         "status": "completed",
                                         "conclusion": "cancelled",
                                         "databaseId": 10}]))
                         if (a if isinstance(a, str) else " ".join(a)).find(
                             "gh run list") >= 0
                         else (0, "cafef00d\n")),
                     poll_interval=0, ci_timeout=2),
              "audit/some-branch")[1]))

    # --- a finished run of another version is history, not a run to resume -----
    tmp = _fixture_repo()
    try:
        old_path = os.path.join(tmp, DEFAULT_STATE_REL)
        old_text = _seed_state(old_path, "3.5.0", ())
        kept = os.path.join(os.path.dirname(old_path), "release-run-3.5.0.json")
        runner = FakeRunner(_faithful_responses(_new_world(), "3.7.0"))
        printed = io.StringIO()
        code = cmd_run(["--version", "3.7.0"], repo=tmp, runner=runner,
                       out=printed)
        with io.open(os.path.join(tmp, PLUGIN_JSON_REL), encoding="utf-8") as fh:
            version_after = json.load(fh).get("version")
        history = [line for line in printed.getvalue().splitlines()
                   if "3.5.0" in line]
        check("rl26 a completed 3.5.0 run at the default state path and "
              "`run --version 3.7.0` with no --state start a fresh 3.7.0 run "
              "- bump-version reaches plugin.json - and say so in exactly one "
              "line naming the finished 3.5.0 run: %r / %r / %s"
              % (code, history, excerpt(printed.getvalue())),
              code == 0 and version_after == "3.7.0" and len(history) == 1
              and "finished" in history[0])
        check("rl26b ...and the finished 3.5.0 record is kept byte for byte "
              "beside it as release-run-3.5.0.json, while the default path "
              "now tracks 3.7.0 - so a resume typed with no --version still "
              "finds this run: %r" % (load_state(old_path).get("version"),),
              os.path.isfile(kept) and _read_text(kept) == old_text
              and load_state(old_path).get("version") == "3.7.0")
    finally:
        remove_tree(tmp)

    # The second direction: a guard that set aside EVERY other-version file
    # would pass rl26. A 3.5.0 prepared without --push (remote steps
    # `skipped`) is a release still in flight and must keep the refusal.
    tmp = _fixture_repo()
    try:
        old_path = os.path.join(tmp, DEFAULT_STATE_REL)
        old_text = _seed_state(old_path, "3.5.0", REMOTE_STEPS)
        runner = FakeRunner(_faithful_responses(_new_world(), "3.7.0"))
        printed = io.StringIO()
        code = cmd_run(["--version", "3.7.0"], repo=tmp, runner=runner,
                       out=printed)
        with io.open(os.path.join(tmp, PLUGIN_JSON_REL), encoding="utf-8") as fh:
            version_after = json.load(fh).get("version")
        check("rl26c a 3.5.0 run prepared but never published (remote steps "
              "skipped) at the default path still refuses `run --version "
              "3.7.0`: nothing bumped, nothing run, the file untouched and "
              "nothing set aside: %r / %s"
              % (code, excerpt(printed.getvalue())),
              code == 1 and version_after == "1.0.0" and runner.calls == []
              and _read_text(old_path) == old_text
              and os.listdir(os.path.dirname(old_path)) == ["release-run.json"]
              and "already tracks a release for 3.5.0" in printed.getvalue())
    finally:
        remove_tree(tmp)

    # A history file already holding the name is never overwritten: the
    # finished record stays at the default path, a line says why, and the
    # version refusal stands.
    tmp = _fixture_repo()
    try:
        old_path = os.path.join(tmp, DEFAULT_STATE_REL)
        old_text = _seed_state(old_path, "3.5.0", ())
        kept = os.path.join(os.path.dirname(old_path), "release-run-3.5.0.json")
        _write_text(kept, "an older history file\n")
        printed = io.StringIO()
        code = cmd_run(["--version", "3.7.0"], repo=tmp,
                       runner=FakeRunner(default=(0, "")), out=printed)
        check("rl26d with release-run-3.5.0.json already present, the "
              "finished 3.5.0 run is not moved over it: both files unchanged, "
              "a line names the file in the way, and the run refuses: %r / %s"
              % (code, excerpt(printed.getvalue())),
              code == 1 and _read_text(old_path) == old_text
              and _read_text(kept) == "an older history file\n"
              and "was not set aside: %s already exists" % (kept,)
              in printed.getvalue())
    finally:
        remove_tree(tmp)

    # --- parsing --------------------------------------------------------------
    check("rl6 `run` needs --version on a first invocation",
          parse_run_argv(["--push"]) == {"push": True, "version": None,
                                        "state": None}
          and parse_run_argv(["--version", "1.2.3"])
          == {"push": False, "version": "1.2.3", "state": None})
    check("rl6b an unknown argument refuses rather than being ignored",
          parse_run_argv(["--wat"]) is None
          and parse_run_argv(["--version"]) is None)
    check("rl7 the bare form `release.py --push` routes exactly as "
          "`release.py run --push` does - a reader typing the short form "
          "must still answer to `release_permitted`: %r"
          % ([route_subcommand(["--push"]), route_subcommand(["run", "--push"]),
             route_subcommand(["ci", "audit/x"])],),
          route_subcommand(["--push"]) == ("run", ["--push"])
          and route_subcommand(["run", "--push"]) == ("run", ["--push"])
          and route_subcommand(["ci", "audit/x"]) == ("ci", ["audit/x"]))


def _fragment_fixture(files, changelog=None):
    """A `_fixture_repo` whose `changelog.d/` holds `files` ({name: text}) and
    whose CHANGELOG.md is `changelog` when given."""
    root = _fixture_repo()
    if changelog is not None:
        _write_text(os.path.join(root, CHANGELOG_REL), changelog)
    if files:
        os.makedirs(os.path.join(root, FRAGMENTS_REL))
    for name, text in files.items():
        _write_text(os.path.join(root, FRAGMENTS_REL, name), text)
    return root


_FRAGMENT_OLD = ("# Changelog\n\n## [Unreleased]\n\n### Changed - old\n"
                 "- kept as written\n\n## [1.0.0]\n\n- an old release\n")
# Names chosen so the order is only right if kind order and a NUMERIC task
# order both hold: a plain sort puts P9.10 before P9.2 and `added` before
# `breaking`.
_FRAGMENT_SET = {"P9.10.added.md": "- ten\n", "P9.2.added.md": "- two\n",
                 "P9.3.fixed.md": "- three, fixed\n",
                 "P9.1.breaking.md": "- one, breaking\n"}
_FRAGMENT_NEW = ("# Changelog\n\n## [9.9.9]\n\n### Changed - old\n"
                 "- kept as written\n\n### Breaking\n- one, breaking\n\n"
                 "### Added\n- two\n- ten\n\n### Fixed\n- three, fixed\n"
                 "\n## [1.0.0]\n\n- an old release\n")


def _fragment_ctx(root, runner=None):
    return Context(root, "9.9.9", push=False, runner=runner or FakeRunner(),
                   state={"steps": {}, "version": "9.9.9"},
                   state_path=os.path.join(root, "state.json"))


def _fragment_cases(check):
    from _suite import remove_tree          # tools/_suite.py says why here

    # --- the assembled section is the Unreleased text plus the fragments -------
    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        ok, detail = step_finalize_changelog(_fragment_ctx(tmp))
        got = _read_text(os.path.join(tmp, CHANGELOG_REL))
        check("rl27 finalize writes the Unreleased text exactly as it stood, "
              "then the fragments grouped by kind in the stated kind order "
              "and, inside a kind, by task id read as numbers (P9.2 before "
              "P9.10): %r / %r" % (detail, got), ok and got == _FRAGMENT_NEW)
        ok2, _detail2 = step_finalize_changelog(_fragment_ctx(tmp))
        check("rl27b a resumed finalize over an already assembled, untouched "
              "section writes nothing more: the text is the same bytes",
              ok2 and _read_text(os.path.join(tmp, CHANGELOG_REL))
              == _FRAGMENT_NEW)
    finally:
        remove_tree(tmp)

    tmp = _fragment_fixture({}, _FRAGMENT_OLD)
    try:
        ok, _detail = step_finalize_changelog(_fragment_ctx(tmp))
        check("rl27c with no fragment the release is what it was before "
              "fragments existed: the heading is renamed and no other byte "
              "moves", ok and _read_text(os.path.join(tmp, CHANGELOG_REL))
              == _FRAGMENT_OLD.replace("[Unreleased]", "[9.9.9]"))
    finally:
        remove_tree(tmp)

    # --- a fragment the release cannot place is refused, not skipped ----------
    for case_id, name, words in (
            ("rl28", "P9.1.wat.md", ("unknown kind", "wat", "added")),
            ("rl28b", "P9.1.md", ("is not a fragment", "P9.1.md")),
            ("rl28c", "README.md", ("is not a fragment", "README.md"))):
        tmp = _fragment_fixture({name: "- a line\n"}, _FRAGMENT_OLD)
        try:
            findings = fragment_findings(tmp)
            ok, detail = step_finalize_changelog(_fragment_ctx(tmp))
            check("%s %s is a finding that names the file and why, the lint "
                  "reports it and finalize refuses without touching "
                  "CHANGELOG.md: %r / %r" % (case_id, name, findings, detail),
                  len(findings) == 1 and name in findings[0]
                  and all(w in findings[0] for w in words)
                  and not ok and name in detail
                  and _read_text(os.path.join(tmp, CHANGELOG_REL))
                  == _FRAGMENT_OLD)
        finally:
            remove_tree(tmp)

    tmp = _fragment_fixture({"P9.1.added.md": "\n  \n",
                             "P9.2.added.md": "### Added\n- own heading\n"},
                            _FRAGMENT_OLD)
    try:
        findings = fragment_findings(tmp)
        check("rl28d an empty fragment and one that writes a heading of its "
              "own are findings: %r" % (findings,),
              len(findings) == 2 and "empty" in findings[0]
              and "heading" in findings[1])
    finally:
        remove_tree(tmp)

    # The other direction: a lint that always reports passes the cases above.
    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        check("rl28e every well-formed fragment, and a changelog.d that does "
              "not exist, are clean: %r" % (fragment_findings(tmp),),
              fragment_findings(tmp) == []
              and fragment_findings(tmp + "-absent") == [])
    finally:
        remove_tree(tmp)

    # --- a hand-edited assembled section is refused ----------------------------
    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        runner = FakeRunner()
        ctx = _fragment_ctx(tmp, runner)
        step_finalize_changelog(ctx)
        path = os.path.join(tmp, CHANGELOG_REL)
        clean = assembled_findings(tmp, "9.9.9")
        _write_text(path, _read_text(path).replace("- two\n", "- 2\n"))
        edited = assembled_findings(tmp, "9.9.9")
        ok_f, detail_f = step_finalize_changelog(_fragment_ctx(tmp))
        ok_c, detail_c = step_commit(ctx)
        adds = [c for c in runner.calls if c.startswith("git add")]
        check("rl29 an assembled section edited after finalize differs from "
              "what the release would write: the check names it, a resumed "
              "finalize and the commit step refuse, and nothing is staged: "
              "%r / %r / %r" % (edited, detail_f, detail_c),
              clean == [] and len(edited) == 1 and "9.9.9" in edited[0]
              and not ok_f and not ok_c and adds == []
              and os.path.isfile(os.path.join(tmp, FRAGMENTS_REL,
                                              "P9.2.added.md")))
    finally:
        remove_tree(tmp)

    # --- the commit consumes the fragments it assembled ------------------------
    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        runner = FakeRunner()
        ctx = _fragment_ctx(tmp, runner)
        step_finalize_changelog(ctx)
        ok, detail = step_commit(ctx)
        removed = [c for c in runner.calls if c.startswith("git rm")]
        left = os.listdir(os.path.join(tmp, FRAGMENTS_REL)) \
            if os.path.isdir(os.path.join(tmp, FRAGMENTS_REL)) else []
        check("rl30 the commit step deletes every fragment it assembled and "
              "stages the deletions, so the next release does not write them "
              "again: %r / %r / %r" % (detail, removed, left),
              ok and left == [] and len(removed) == 1
              and all(n in removed[0] for n in _FRAGMENT_SET)
              and any(c.startswith("git add") for c in runner.calls))
        leftover = _fragment_fixture({"P9.1.added.md": "- x\n"},
                                     _FRAGMENT_NEW)
        try:
            findings = assembled_findings(leftover, "9.9.9")
            check("rl30b a release section that still has fragments beside "
                  "it is a finding: they would be written a second time: %r"
                  % (findings,), len(findings) == 1
                  and "P9.1.added.md" in findings[0])
        finally:
            remove_tree(leftover)
    finally:
        remove_tree(tmp)

    # --- a `git rm` that fails leaves the fragments for the resumed step -------
    # A REAL scratch repository: the held index lock is what makes git refuse,
    # and a scripted runner would only assert what the scripter assumed.
    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        ctx = _fragment_ctx(tmp)
        step_finalize_changelog(ctx)
        ident = ["git", "-c", "user.name=fixture", "-c", "user.email=f@x.invalid"]
        setup = [["git", "init", "-q"], ["git", "add", "-A"],
                 ident + ["commit", "-q", "-m", "fixture"]]
        failed = [argv for argv in setup if default_runner(argv, cwd=tmp)[0]]

        def tracked():
            return sorted(default_runner(
                ["git", "ls-files", FRAGMENTS_REL], cwd=tmp)[1].split())

        def on_disk():
            folder = os.path.join(tmp, FRAGMENTS_REL)
            return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

        def only_rm_is_real(argv, cwd=None):
            # `add` and `commit` would need the example artifacts a real
            # release has; the step under test is the deletion.
            if argv[:2] in (["git", "add"], ["git", "commit"]):
                return 0, ""
            return default_runner(argv, cwd=cwd)

        lock = os.path.join(tmp, ".git", "index.lock")
        _write_text(lock, "")
        ctx = _fragment_ctx(tmp, only_rm_is_real)
        ok_held, detail_held = step_commit(ctx)
        held = (tracked(), on_disk())
        os.remove(lock)
        ok_again, detail_again = step_commit(ctx)
        check("rl30c a `git rm` that fails (a held index lock, in a real "
              "repository) fails the step and leaves every fragment on disk "
              "and tracked, so the resumed step still sees them and removes "
              "them from both: %r / %r / %r / %r / %r"
              % (failed, detail_held, held, detail_again,
                 (tracked(), on_disk())),
              failed == [] and not ok_held and "git rm" in detail_held
              and held == (sorted("%s/%s" % (FRAGMENTS_REL, n)
                                  for n in _FRAGMENT_SET),
                           sorted(_FRAGMENT_SET))
              and ok_again and tracked() == [] and on_disk() == [])
    finally:
        remove_tree(tmp)

    # --- a fragment withdrawn after finalize still ships, so it is refused ------
    # Both directions of the ends-with check pass it: nothing left at all, and a
    # whole LEADING kind group gone (the section still ends with the rest).
    for case_id, files, gone in (
            ("rl34", {"P9.1.added.md": "- one\n", "P9.2.fixed.md": "- two\n"},
             ["P9.1.added.md", "P9.2.fixed.md"]),
            ("rl34b", _FRAGMENT_SET, ["P9.1.breaking.md"])):
        tmp = _fragment_fixture(files, _FRAGMENT_OLD)
        try:
            runner = FakeRunner()
            ctx = _fragment_ctx(tmp, runner)
            step_finalize_changelog(ctx)
            for name in gone:
                os.remove(os.path.join(tmp, FRAGMENTS_REL, name))
            ok, detail = step_commit(ctx)
            check("%s the commit step refuses over %s withdrawn after "
                  "finalize, naming each, and runs nothing: %r"
                  % (case_id, ", ".join(gone), detail),
                  not ok and all(n in detail for n in gone)
                  and detail.count("withdrawn since") == len(gone)
                  and runner.calls == [])
        finally:
            remove_tree(tmp)

    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        ctx = _fragment_ctx(tmp)
        step_finalize_changelog(ctx)
        path = os.path.join(tmp, CHANGELOG_REL)
        os.remove(os.path.join(tmp, FRAGMENTS_REL, "P9.1.breaking.md"))
        _write_text(path, _read_text(path).replace(
            "### Breaking\n- one, breaking\n\n", ""))
        ctx.runner = FakeRunner()
        ok, detail = step_commit(ctx)
        check("rl34c a fragment taken out together with its entry is a "
              "withdrawal the release accepts: %r" % (detail,), ok)
    finally:
        remove_tree(tmp)

    tmp = _fragment_fixture(_FRAGMENT_SET, _FRAGMENT_OLD)
    try:
        refuse_commit = FakeRunner(
            [(lambda c: c.startswith("git commit"), (1, "hook refused"))])
        ctx = _fragment_ctx(tmp, refuse_commit)
        step_finalize_changelog(ctx)
        ok_first, detail_first = step_commit(ctx)
        ctx.runner = FakeRunner()
        ok_again, detail_again = step_commit(ctx)
        check("rl34d a resume after `git commit` failed does not read the "
              "step's own deletions as a withdrawal: %r / %r"
              % (detail_first, detail_again),
              not ok_first and "git commit" in detail_first and ok_again)
    finally:
        remove_tree(tmp)

    # --- an entry that cannot be read is a refusal, never a traceback -----------
    tmp = _fragment_fixture({"P9.2.added.md": "- two\n"}, _FRAGMENT_OLD)
    try:
        os.makedirs(os.path.join(tmp, FRAGMENTS_REL, "P1.fixed.md"))
        with io.open(os.path.join(tmp, FRAGMENTS_REL, "P3.fixed.md"),
                     "wb") as fh:
            fh.write(b"- caf\xe9\n")
        try:
            findings = fragment_findings(tmp)
        except (OSError, UnicodeDecodeError) as exc:
            findings = ["raised %s" % (type(exc).__name__,)]
        check("rl35 a directory named like a fragment and a file that is not "
              "UTF-8 are each refused by name: %r" % (findings,),
              len(findings) == 2
              and "P1.fixed.md is a directory" in findings[0]
              and "P3.fixed.md cannot be read" in findings[1])
    finally:
        remove_tree(tmp)

    # --- a released section is not blamed on an edit ----------------------------
    tmp = _fragment_fixture({"P9.1.added.md": "- later\n"}, _FRAGMENT_OLD)
    try:
        ident = ["git", "-c", "user.name=fixture", "-c", "user.email=f@x.invalid"]
        setup = [["git", "init", "-q"], ["git", "add", "-A"],
                 ident + ["commit", "-q", "-m", "fixture"]]
        failed = [argv for argv in setup if default_runner(argv, cwd=tmp)[0]]
        untagged = assembled_findings(tmp, "1.0.0")
        failed += [argv for argv in [["git", "tag", "v1.0.0"]]
                   if default_runner(argv, cwd=tmp)[0]]
        tagged = assembled_findings(tmp, "1.0.0")
        check("rl36 fragments beside an already tagged section are reported "
              "as that, not as an edit after finalize, and an untagged one "
              "keeps the edit sentence: %r / %r / %r"
              % (failed, untagged, tagged),
              failed == [] and len(untagged) == 1 and len(tagged) == 1
              and "edited after finalize" in untagged[0]
              and "already released" in tagged[0]
              and "P9.1.added.md" in tagged[0]
              and "edited" not in tagged[0])
    finally:
        remove_tree(tmp)

    # --- the kinds are the words the changelog already uses --------------------
    heads = set(re.findall(r"^### ([A-Za-z]+)", _read_text(
        os.path.join(REPO, CHANGELOG_REL)), re.M))
    check("rl31 every kind a fragment may name is a section word this "
          "repository's CHANGELOG.md already opens a section with, so a kind "
          "is never invented here: missing %r"
          % (sorted(k for k in KINDS if k.capitalize() not in heads),),
          all(k.capitalize() in heads for k in KINDS))

    # --- the command the lint slice runs ---------------------------------------
    for case_id, files, version, want in (
            ("rl32", {"P9.1.wat.md": "- x\n"}, None, 1),
            ("rl32b", _FRAGMENT_SET, None, 0),
            ("rl32c", _FRAGMENT_SET, "9.9.9", 1)):
        tmp = _fragment_fixture(files, _FRAGMENT_NEW if version
                                else _FRAGMENT_OLD)
        try:
            out = io.StringIO()
            argv = ["--repo", tmp] + (["--version", version] if version else [])
            code = cmd_changelog_check(argv, out=out)
            check("%s `release.py changelog-check %s` exits %d: %r"
                  % (case_id, " ".join(argv[2:]), want, out.getvalue()),
                  code == want and (want == 0 or out.getvalue().strip()))
        finally:
            remove_tree(tmp)
    check("rl32d an argument the command does not know is a usage error, "
          "never ignored", cmd_changelog_check(["--wat"], out=io.StringIO())
          == 2)
    out = io.StringIO()
    check("rl32e this repository's own changelog.d passes the lint: %r"
          % (out.getvalue(),), cmd_changelog_check([], out=out) == 0)

    # --- what the fragments buy: the wave builder, on plan-shaped tasks --------
    import _wave
    one = {"id": "P1.1", "files": ["plugins/audit/scripts/governance/_wave.py",
                                   "changelog.d/P1.1.added.md"]}
    two = {"id": "P1.2", "files": ["plugins/audit/scripts/governance/_locks.py",
                                   "changelog.d/P1.2.fixed.md"]}
    old_one = {"id": "P1.1", "files": ["plugins/audit/scripts/governance/_wave.py",
                                       "CHANGELOG.md"]}
    old_two = {"id": "P1.2", "files": ["plugins/audit/scripts/governance/_locks.py",
                                       "CHANGELOG.md"]}
    fragmented = _wave.select([one, two], 4)
    shared = _wave.select([old_one, old_two], 4)
    check("rl33 two tasks on different modules that each write a fragment of "
          "their own are one wave, and the same two declaring CHANGELOG.md "
          "are two - the second deferred on the first: %r / %r"
          % (fragmented, shared),
          fragmented == {"wave": ["P1.1", "P1.2"], "deferred": []}
          and shared == {"wave": ["P1.1"], "deferred": [
              {"id": "P1.2", "reason": "overlap", "with": "P1.1"}]})


# --- the Release body ---------------------------------------------------------
_ORIGIN_URL = "git@github.com:acme/widgets.git\n"


def _long_section(version="9.9.9"):
    """A `## [version]` section of two kinds, six two-line entries each, so a
    cut at any length lands inside a kind, on a kind boundary or at its end."""
    parts = ["## [%s]\n\n" % (version,)]
    for kind in ("Fixed", "Added"):
        parts.append("### %s\n" % (kind,))
        parts.extend("- **%s %d.** %s\n  and a second line of it\n"
                     % (kind, n, "x" * 70) for n in range(1, 7))
        parts.append("\n")
    return "".join(parts).strip() + "\n"


def _with_limit(limit, fn):
    """`fn()` with the one named limit set to `limit`: both steps read the
    module's constant when they run, so setting it is what a small fixture
    needs and what shows neither step carries a figure of its own."""
    prior = RELEASE_BODY_LIMIT
    globals()["RELEASE_BODY_LIMIT"] = limit
    try:
        return fn()
    finally:
        globals()["RELEASE_BODY_LIMIT"] = prior


def _release_runner(sent):
    """A runner answering origin's URL and recording, at the moment `gh
    release create` runs, the notes file it was handed - the file is deleted
    straight after."""
    def create(text):
        sent.append(_read_text(text.split("--notes-file ")[1]))
        return 0, ""
    return FakeRunner([
        (lambda c: c.startswith("git remote get-url origin"),
         (0, _ORIGIN_URL)),
        (lambda c: c.startswith("gh release create"), create)],
        default=(1, "no such tag"))


def _with_published_check(root):
    """`root` with this checkout's `tools/check-release-published.py` copied
    in: `origin_slug` reads it from the tree it is given."""
    import shutil
    os.makedirs(os.path.join(root, "tools"), exist_ok=True)
    shutil.copy(os.path.join(REPO, "tools", "check-release-published.py"),
                os.path.join(root, "tools"))
    return root


def _release_cases(check):
    from _suite import remove_tree          # tools/_suite.py says why here

    section = _long_section()
    total = len(re.findall(r"^- ", section, re.M))
    problems = []
    for limit in range(len(section) - 1, 200, -23):
        got = release_body(section, "9.9.9", limit, "acme/widgets")
        body = got["body"]
        prefix = body[:body.rindex("\n\n")] if "\n\n" in body else body
        closing = body.splitlines()[-1]
        kept = len(re.findall(r"^- ", prefix, re.M))
        link = ("https://github.com/acme/widgets/blob/v9.9.9/CHANGELOG.md")
        if body == section:           # no room for even one entry: the whole
            if limit >= 300:          # section comes back, for the caller to
                problems.append((limit, "no entry fits"))  # refuse
            continue
        if not (len(body) <= limit and section.startswith(prefix)
                and re.match(r"\n+(?:- |#)", section[len(prefix):])
                and not prefix.splitlines()[-1].startswith("#")
                and closing.endswith(link + ")")
                and closing.startswith("%d " % (total - kept,))
                and got["kept"] == kept and got["left"] == total - kept):
            problems.append((limit, body[-120:]))
    check("rl40 a section over the limit is cut, at every length tried, to a "
          "body within the limit that is the section's own text up to a whole "
          "entry (never a heading with no entry under it), then one line "
          "counting the entries left out and linking CHANGELOG.md at the tag: "
          "%r" % (problems[:2],), not problems)

    tmp = _with_published_check(
        _fragment_fixture({}, "# Changelog\n\n" + section))
    try:
        sent = []
        runner = _release_runner(sent)
        ctx = _fragment_ctx(tmp, runner)
        ok, detail = _with_limit(900, lambda: step_gh_release(ctx))
        check("rl40b step_gh_release over the limit sends a notes file within "
              "it that ends on the CHANGELOG.md link at v9.9.9, with owner "
              "and repository read from origin's URL: %r / %r"
              % (detail, [s[-160:] for s in sent]),
              ok and len(sent) == 1 and 0 < len(sent[0]) <= 900
              and sent[0].endswith(
                  "](https://github.com/acme/widgets/blob/v9.9.9/CHANGELOG.md"
                  ")\n")
              and "left out" in sent[0] and "left out" in detail)
        sent2 = []
        ctx2 = _fragment_ctx(tmp, FakeRunner(
            [(lambda c: c.startswith("gh release create"),
              lambda t: (sent2.append(t) or (0, "")))],
            default=(1, "fatal: no remote")))
        ok2, detail2 = _with_limit(900, lambda: step_gh_release(ctx2))
        check("rl40c a cut that needs a link origin cannot give is refused "
              "before `gh release create` runs, not after the tag is out: "
              "%r" % (detail2,), not ok2 and not sent2
              and "origin" in detail2)
        plan3, refusal3 = release_body_plan(ctx, section, 100)
        check("rl40d a limit no entry and closing line fit under is refused "
              "by name, not published over the limit: %r" % (refusal3,),
              plan3 is None and "cannot be brought under" in refusal3)
    finally:
        remove_tree(tmp)

    # A 600-character first line is the shape a CHANGELOG entry really has; the
    # sentence quotes a bounded prefix of it, and a short line stays whole.
    long_line = "- **Wide.** " + "w" * 588
    wide = describe_body_plan({"body": "", "kept": 2, "left": 3,
                               "last": long_line})
    short = describe_body_plan({"body": "", "kept": 2, "left": 3,
                                "last": "- short entry"})
    check("rl40e a plan whose last kept entry is a 600-character bullet "
          "describes the cut in a bounded sentence ending its quote in an "
          "ellipsis, and a short entry is quoted whole: %r / %r"
          % (wide, short),
          len(long_line) == 600 and len(wide) < 200
          and "'%s..." % long_line[:QUOTE_LIMIT] in wide
          and long_line[:QUOTE_LIMIT + 1] not in wide
          and "%d left out" % 3 in wide
          and "'- short entry'" in short and "..." not in short)

    tmp = _fixture_repo()
    try:
        os.makedirs(os.path.join(tmp, "tools"))
        _write_text(os.path.join(tmp, "tools", "check-release-published.py"),
                    "def repo_slug(git):\n    return ('stub/from-ctx-repo', 0)\n")
        ctx = _fragment_ctx(tmp, FakeRunner(
            [(lambda c: "get-url" in c, (0, _ORIGIN_URL))]))
        got = origin_slug(ctx)
        check("rl40f origin_slug loads the published check from ctx.repo, not "
              "from this module's own checkout: %r" % (got,),
              got == "stub/from-ctx-repo")
    finally:
        remove_tree(tmp)

    # THE OTHER DIRECTION: a cut that always happened (or a link that always
    # came) would pass the case above; a section within the limit is sent as
    # the very bytes changelog_section returns, with no link and no question
    # asked of origin.
    tmp = _fragment_fixture({}, "# Changelog\n\n" + section)
    try:
        sent = []
        runner = _release_runner(sent)
        ok, detail = step_gh_release(_fragment_ctx(tmp, runner))
        check("rl41 a section within the limit is published byte for byte as "
              "changelog_section returns it, with no link and no look at "
              "origin: %r" % (detail,),
              ok and sent == [changelog_section(tmp, "9.9.9")]
              and "blob/v" not in sent[0]
              and not [c for c in runner.calls if "remote get-url" in c])
        exact = release_body(section, "9.9.9", len(section), "acme/widgets")
        under = release_body(section, "9.9.9", len(section) - 1,
                             "acme/widgets")
        check("rl41b a limit equal to the section's length keeps it whole and "
              "one character less cuts it", exact["body"] == section
              and exact["left"] == 0 and under["left"] > 0)
    finally:
        remove_tree(tmp)

    # --- preflight says so before the bump, from the assembled text ---------
    old = "# Changelog\n\n## [Unreleased]\n\n### Changed\n- an old entry\n"
    files = {"P9.%d.fixed.md" % n: "- fragment %d %s\n" % (n, "y" * 60)
             for n in range(1, 8)}
    tmp = _with_published_check(_fragment_fixture(files, old))
    try:
        before = dict((rel, _read_text(os.path.join(tmp, rel)))
                      for rel in (CHANGELOG_REL, PLUGIN_JSON_REL))
        names = sorted(os.listdir(os.path.join(tmp, FRAGMENTS_REL)))
        runner = FakeRunner([(lambda c: c.startswith(
            "git remote get-url origin"), (0, _ORIGIN_URL))],
            default=(1, "no such tag"))
        fits = _with_limit(5000, lambda: step_preflight(
            _fragment_ctx(tmp, runner)))
        cut = _with_limit(300, lambda: step_preflight(
            _fragment_ctx(tmp, runner)))
        after = dict((rel, _read_text(os.path.join(tmp, rel)))
                     for rel in (CHANGELOG_REL, PLUGIN_JSON_REL))
        check("rl42 preflight over Unreleased text plus fragments longer than "
              "the limit says the body will be cut and after which entry, "
              "and over a limit it fits says it is the whole section: %r / %r"
              % (cut, fits),
              cut[0] and "will be cut" in cut[1] and "left out" in cut[1]
              and fits[0] and "whole section" in fits[1]
              and "will be cut" not in fits[1])
        check("rl42b ...and writes nothing: CHANGELOG.md, plugin.json and the "
              "fragment folder are as they were",
              before == after
              and names == sorted(os.listdir(
                  os.path.join(tmp, FRAGMENTS_REL))))
        # The Unreleased text alone fits where the assembled text does not,
        # so a preflight that measured the text without the fragments would
        # call this whole.
        alone = pending_section(tmp, "9.9.9")
        check("rl42c ...measured over the text finalize-changelog will "
              "write: the section it measured is the one the real finalize "
              "produces", alone is not None and len(alone) > 300
              and len(old) < 300 and (
                  step_finalize_changelog(_fragment_ctx(tmp))[0]
                  and changelog_section(tmp, "9.9.9") == alone))
    finally:
        remove_tree(tmp)


def _cases_all(check):
    _cases(check)
    _fragment_cases(check)
    _release_cases(check)


def _selftest():
    from _suite import run           # the house runner; tools/_suite.py says why here
    return run(_cases_all)


if __name__ == "__main__":
    raise SystemExit(main())
