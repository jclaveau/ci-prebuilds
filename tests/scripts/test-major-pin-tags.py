#!/usr/bin/env python3
"""Unit test for the majors-only pin `promote` pushes beside the version pin.

A minor-pinned tag is composed from the minors `versions` resolves, so the day a
minor moves the old string is never written again: `ubuntu-dood-pnpm-gyp:ubuntu
26.04-node24.22-pnpm12.16-gyp` is a 2026-11-05 build, and the docker.sock gid
floor of 2026-11-21 never reached it. The majors-only pin
(`ubuntu26.04-node24-pnpm12-gyp`) is the tag a consumer who must hold node 24 can
keep repinning to, so these rows pin what it is composed of: node and pnpm cut to
their major, playwright left exact (the checkout's `@playwright/test` must equal the
shipped browsers), no majors-only pin at all for an image whose tag carries no node,
and the `-sudoer` suffix on both or neither. They also pin WHEN it is published
outside the moving gate — a build whose tag carries a node major, a pnpm major or an OS
version that is not the primary one, which no main release will ever write again — that
the primary resolutions are read from the ARG default of the stage that installs each
rather than coming out empty, which would mark every cell off-primary, and that such a
build only moves its majors-only pin FORWARD: the package's published tags are read, and
a request for older minors than the tag already holds leaves it where it is.

The `pin` step's script is read out of the workflow and RUN, so the rows test the
composition itself and not a copy of it. The gate on the majors-only pin's tag is a
literal assertion: GitHub resolves those expressions, so there is nothing to execute.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows/test-and-publish.yml"
TP = WF.read_text()

failures = 0
checks = 0


def check(label, got, want):
    global failures, checks
    checks += 1
    if got != want:
        failures += 1
        print(f"FAIL {label}\n  got:  {got!r}\n  want: {want!r}")


def refuse(reason):
    """A reader that cannot find what it reads says so, and never reports rows."""
    print(f"REFUSED: {reason}", file=sys.stderr)
    sys.exit(2)


def job_lines(job):
    """One job of the workflow, from its key to the next key of that depth."""
    lines = TP.splitlines()
    key = f"  {job}:"
    if key not in lines:
        refuse(f"{WF.name} declares no `{job}` job, so nothing of it can be read")
    start = lines.index(key)
    # A job's own lines are indented past it, so the first shallower non-blank line ends
    # it. Without this bound the readers below reach into every LATER job: moving a step
    # to another job would leave them green while `needs` resolved nothing.
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].startswith(" " * 4)), len(lines))
    return lines[start:end]


def job_outputs(job):
    """`NAME: <expression>` of the job's `outputs:` block — what `needs` resolves."""
    lines = job_lines(job)
    if "    outputs:" not in lines:
        refuse(f"`{job}` declares no `outputs:` block, so `needs` reads nothing from it")
    block = {}
    for line in lines[lines.index("    outputs:") + 1:]:
        if not line.startswith(" " * 6):
            break
        if line.strip().startswith("#"):
            continue
        name, _, expression = line.strip().partition(": ")
        block[name] = expression.strip()
    return block


def step_lines(job, step_id=None, step_name=None):
    """A job's `- id: <step_id>` or `- name: <step_name>` step, from that line to the
    next step of that job. A step with no output of its own has no id to read it by."""
    lines = job_lines(job)
    # The id with or without a `name:` above it, so naming the step is not a refusal.
    wanted = (f"- name: {step_name}",) if step_id is None else (
        f"- id: {step_id}", f"id: {step_id}")
    ids = [i for i, line in enumerate(lines) if line.strip() in wanted]
    if len(ids) != 1:
        refuse(f"{WF.name} holds {len(ids)} {wanted[0]!r} steps in `{job}`, wanted 1")
    start = next(i for i in range(ids[0], -1, -1)
                 if lines[i].startswith("      - "))
    # Any line shallower than the step's keys ends it: the next step, or a comment
    # between two steps. Whitespace-only lines do not — a `run:` block scalar may hold
    # one, and ending there would run a truncated script and blame the step for it.
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].startswith(" " * 8)), len(lines))
    return lines[start:end]


STEP = step_lines("promote", "pin")
PRIMARY_STEP = step_lines("github-context", "primary_versions")


def step_env(step, label):
    """`NAME: <expression>` of the step's `env:` block — what the script reads."""
    if "        env:" not in step:
        refuse(f"{label} has no `env:` block, so its script reads nothing")
    block = {}
    for line in step[step.index("        env:") + 1:]:
        if not line.startswith(" " * 10):
            break
        name, _, expression = line.strip().partition(": ")
        block[name] = expression
    return block


def github_output(path, label):
    """`name=value` lines a step wrote. A junk line is refused rather than kept as a
    key, because an absorbed one leaves the real output missing and the row passes."""
    written = {}
    for line in path.read_text().splitlines():
        name, separator, value = line.partition("=")
        if not separator:
            refuse(f"the `{label}` step wrote {line!r} to GITHUB_OUTPUT,"
                   " which is not `name=value`")
        written[name] = value
    return written


def step_script(step, label):
    """The `run:` body of the step, dedented."""
    runs = [i for i, line in enumerate(step) if line.strip().startswith("run:")]
    if len(runs) != 1:
        refuse(f"{label} holds {len(runs)} `run:` keys, wanted 1")
    header = step[runs[0]].strip()
    if header not in ("run: |", "run: |-"):
        refuse(f"{label} writes {header!r}, which this reader cannot dedent")
    return "\n".join(line[10:] for line in step[runs[0] + 1:])


SCRIPT = step_script(STEP, "promote's `pin` step")
PRIMARY_SCRIPT = step_script(PRIMARY_STEP,
                             "github-context's `primary_versions` step")

# A `${{ }}` expression in the script would be a literal here and silently void
# every row below, so the step keeps its matrix inputs in `env:`.
check("pin script has no workflow expression", "${{" in SCRIPT, False)


def alpine_or_ubuntu(output):
    """The ternary a version var takes: the `alpine_*` output on an alpine cell."""
    return ("${{ matrix.os == 'alpine' && needs.versions.outputs.alpine_" + output
            + " || needs.versions.outputs." + output + " }}")


WANT_ENV = {
    "OS": alpine_or_ubuntu("os"),
    "NODE": alpine_or_ubuntu("node"),
    "PNPM": alpine_or_ubuntu("pnpm"),
    "PW": alpine_or_ubuntu("pw"),
    "IMAGE_VARIANT": "${{ matrix.image }}",
    "FLAVOR_SUFFIX": "${{ matrix.flavor }}",
    "PRIMARY_NODE_MAJOR": (
        "${{ matrix.os == 'alpine'"
        " && needs.github-context.outputs.alpine_primary_node_major"
        " || needs.github-context.outputs.primary_node_major }}"),
    # pnpm installs from one stage for both arms, so it has one output and no ternary.
    "PRIMARY_PNPM_MAJOR": "${{ needs.github-context.outputs.primary_pnpm_major }}",
    "PRIMARY_OS": (
        "${{ matrix.os == 'alpine'"
        " && needs.github-context.outputs.alpine_primary_os"
        " || needs.github-context.outputs.primary_os }}"),
    # The package whose published tags say whether this build's minors are the newest
    # the majors-only pin has carried, and the credentials that read them.
    "PACKAGE": "jclaveau/${{ matrix.os }}-${{ matrix.image }}${{ matrix.flavor }}",
    "REGISTRY_USER": "${{ github.actor }}",
    "REGISTRY_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
}
# The rows below supply these themselves, so without these checks the whole `env:`
# block could go and they would all still pass — while every cell published
# `<image>:` and every alpine cell shipped the ubuntu minors.
PIN_ENV = step_env(STEP, "promote's `pin` step")
for name, expression in WANT_ENV.items():
    check(f"env {name}", PIN_ENV.get(name), expression)

# The producer half of that chain. Without these, deleting `github-context`'s
# `outputs:` lines leaves every row below green while `needs.github-context.outputs.
# primary_node_major` resolves to '' on every cell — which `pin` refuses, so each
# promote cell exits 1.
CONTEXT_OUTPUTS = job_outputs("github-context")
for output in ("primary_node_major", "alpine_primary_node_major", "primary_pnpm_major",
               "primary_os", "alpine_primary_os"):
    check(f"github-context wires {output}", CONTEXT_OUTPUTS.get(output),
          "${{ steps.primary_versions.outputs." + output + " }}")

UBUNTU = {"OS": "ubuntu26.04", "NODE": "node26.14", "PNPM": "pnpm12.18", "PW": "pw1.62"}
ALPINE = {"OS": "alpine3.24", "NODE": "node26.13", "PNPM": "pnpm12.18", "PW": "pw1.62"}
# The minors Planner's dead pin was built from, 2026-11-05.
FROZEN = {"OS": "ubuntu26.04", "NODE": "node24.22", "PNPM": "pnpm12.16", "PW": "pw1.54"}
# The primary resolutions the rows run under, fixtures like the minors above: UBUNTU and
# ALPINE are then primary builds, FROZEN and OLD_OS are off-primary. The real ones are
# read at runtime, from the ARG default of the stage that installs each (rows below).
PRIMARY = {"PRIMARY_NODE_MAJOR": "node26", "PRIMARY_PNPM_MAJOR": "pnpm12",
           "PRIMARY_OS": "ubuntu26.04"}
ALPINE_PRIMARY = dict(PRIMARY, PRIMARY_OS="alpine3.24")
# An on-demand build of the previous Ubuntu LTS: primary node and pnpm, off-primary OS.
OLD_OS = {"OS": "ubuntu24.04", "NODE": "node26.14", "PNPM": "pnpm12.18", "PW": "pw1.62"}


def cell_primary(versions):
    return ALPINE_PRIMARY if versions["OS"].startswith("alpine") else PRIMARY


ROWS = [
    (UBUNTU, "gha-tools", "", "ubuntu26.04", ""),
    (UBUNTU, "dood", "", "ubuntu26.04", ""),
    (UBUNTU, "dind", "-sudoer", "ubuntu26.04-sudoer", ""),
    (UBUNTU, "dood-node", "", "ubuntu26.04-node26.14", "ubuntu26.04-node26"),
    (UBUNTU, "dind-node", "-sudoer",
     "ubuntu26.04-node26.14-sudoer", "ubuntu26.04-node26-sudoer"),
    (UBUNTU, "dood-pnpm", "",
     "ubuntu26.04-node26.14-pnpm12.18", "ubuntu26.04-node26-pnpm12"),
    (UBUNTU, "dood-pnpm-gyp", "",
     "ubuntu26.04-node26.14-pnpm12.18-gyp", "ubuntu26.04-node26-pnpm12-gyp"),
    (UBUNTU, "dind-pnpm-gyp", "-sudoer",
     "ubuntu26.04-node26.14-pnpm12.18-gyp-sudoer",
     "ubuntu26.04-node26-pnpm12-gyp-sudoer"),
    (UBUNTU, "dood-playwright", "",
     "ubuntu26.04-node26.14-pnpm12.18-pw1.62",
     "ubuntu26.04-node26-pnpm12-pw1.62"),
    (ALPINE, "dind-playwright-gyp", "-sudoer",
     "alpine3.24-node26.13-pnpm12.18-pw1.62-gyp-sudoer",
     "alpine3.24-node26-pnpm12-pw1.62-gyp-sudoer"),
    (FROZEN, "dood-pnpm-gyp", "",
     "ubuntu26.04-node24.22-pnpm12.16-gyp", "ubuntu26.04-node24-pnpm12-gyp"),
    (OLD_OS, "dood-pnpm-gyp", "",
     "ubuntu24.04-node26.14-pnpm12.18-gyp", "ubuntu24.04-node26-pnpm12-gyp"),
]

# Whether the cell writes its majors-only pin outside the moving gate, per (versions,
# the primary resolutions at that time, image, flavor, moves_majors_pin). True when a
# segment the TAG carries is not the primary one, so no main release will ever write that
# majors-only pin and only on-demand builds of those majors move the tag. These rows
# publish nothing yet, so off-primary and moving coincide; GUARD_ROWS split them.
OFF_PRIMARY_ROWS = [
    (UBUNTU, PRIMARY, "dood-pnpm-gyp", "", "false"),
    (ALPINE, ALPINE_PRIMARY, "dind-playwright-gyp", "-sudoer", "false"),
    # An image with no node in its tag has no majors-only pin to move, primary or not.
    (FROZEN, PRIMARY, "gha-tools", "", "false"),
    (OLD_OS, PRIMARY, "gha-tools", "", "false"),
    (FROZEN, PRIMARY, "dood-node", "", "true"),
    # Planner's stranded pin: node 24 built while node 26 is primary. Its majors-only pin
    # exists from the next on-demand build of node 24 onward, and that build moves it.
    (FROZEN, PRIMARY, "dood-pnpm-gyp", "", "true"),
    (FROZEN, PRIMARY, "dind-pnpm-gyp", "-sudoer", "true"),
    # The same minors back when node 24 WAS primary: an on-demand build of an older
    # minor of the primary major leaves its majors-only pin to the moving gate, so the tag
    # cannot be dragged backwards onto that older minor.
    (FROZEN, dict(PRIMARY, PRIMARY_NODE_MAJOR="node24"), "dood-pnpm-gyp", "", "false"),
    # The pnpm major and the OS version compose the same tag, so an off-primary one of
    # either publishes its own majors-only pin for the same reason the node major does.
    (UBUNTU, dict(PRIMARY, PRIMARY_PNPM_MAJOR="pnpm11"), "dood-pnpm-gyp", "", "true"),
    (OLD_OS, PRIMARY, "dood-pnpm-gyp", "", "true"),
    (ALPINE, PRIMARY, "dind-playwright-gyp", "-sudoer", "true"),
    # `dood-node` carries no pnpm, so its majors-only pin is the string a main release
    # writes whatever pnpm the build installed: an off-primary pnpm major cannot move it.
    (UBUNTU, dict(PRIMARY, PRIMARY_PNPM_MAJOR="pnpm11"), "dood-node", "", "false"),
]

# An off-primary build moves its majors-only pin FORWARD only, so what it may do depends
# on the tags the package already holds: (published tags, moves_majors_pin). The cell is
# FROZEN `dood-pnpm-gyp`, whose majors-only pin is `ubuntu26.04-node24-pnpm12-gyp` and
# whose own minors are node 24.22 / pnpm 12.16.
GUARD_ROWS = [
    # Nothing published yet: the first on-demand build of node 24 creates the pin.
    ((), "true"),
    # A newer node minor holds the pin, so this older request leaves it where it is.
    (("ubuntu26.04-node24.25-pnpm12.16-gyp",), "false"),
    # A newer pnpm minor under the same two majors holds it just as much.
    (("ubuntu26.04-node24.22-pnpm12.17-gyp",), "false"),
    # These very minors, rebuilt: the tag may be rewritten onto the new digest.
    (("ubuntu26.04-node24.22-pnpm12.16-gyp",), "true"),
    # Only older minors, so this build is the newest the pin has carried.
    (("ubuntu26.04-node24.19-pnpm12.16-gyp", "ubuntu26.04-node24.22-pnpm12.15-gyp"),
     "true"),
    # Two minors of the same pin: the guard reads the NEWEST one it holds, 24.25, not
    # whichever the listing happens to name first.
    (("ubuntu26.04-node24.19-pnpm12.16-gyp", "ubuntu26.04-node24.25-pnpm12.16-gyp"),
     "false"),
    # A newer node minor carrying an OLDER pnpm one: the pin holds pnpm 12.17, which this
    # build would take back to 12.16, so it stays where it is.
    (("ubuntu26.04-node24.19-pnpm12.17-gyp",), "false"),
    # Newer minors of ANOTHER majors-only pin — another node major, another OS version,
    # the moving tags — say nothing about this one.
    (("ubuntu26.04-node26.14-pnpm12.18-gyp", "ubuntu24.04-node24.25-pnpm12.16-gyp",
      "ubuntu26.04-node24-pnpm12-gyp", "latest", "main-9ba47b9"), "true"),
]

# The same, for the `-sudoer` flavor: its tags carry the suffix, and the hardened tags of
# a newer minor live in another package altogether, so they cannot hold its pin.
SUDOER_GUARD_ROWS = [
    (("ubuntu26.04-node24.25-pnpm12.16-gyp-sudoer",), "false"),
    (("ubuntu26.04-node24.25-pnpm12.16-gyp",), "true"),
]

# A `curl` whose first URL match decides what it answers, so the rows above drive the
# step's tag listing without a network call. `STUB_CURL_FAIL` makes it exit like curl
# does on an HTTP error (22), which is the only way the step can see a failed listing.
# It answers in PAGES like GHCR does: with `STUB_TAGS_JSON_2` set it sends page 1 with a
# `Link: rel="next"` header into the file `-D` names, and the `last=` URL of that header
# gets page 2; with `STUB_TAGS_ENDLESS` set every page carries the header, so a step that
# pages without a bound never stops. A relative URL exits 22: the step is the one that
# has to turn the header's `/v2/…` into the absolute one curl can fetch.
STUB_CURL = """#!/bin/sh
if [ -n "${STUB_CURL_FAIL:-}" ]; then
  exit 22
fi
headers=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "-D" ]; then
    headers="$arg"
  fi
  prev="$arg"
done
write_headers() {
  [ -n "$headers" ] || return 0
  if [ -n "$1" ]; then
    printf 'HTTP/2 200\r\nlink: </v2/%s/tags/list?last=LAST&n=1000>; rel="next"\r\n\r\n' \
      "$PACKAGE" > "$headers"
  else
    printf 'HTTP/2 200\r\n\r\n' > "$headers"
  fi
}
for arg in "$@"; do
  case "$arg" in
    *ghcr.io/token*) printf '{"token":"stub-token"}'; exit 0;;
    /v2/*) printf 'stub curl: relative URL %s\n' "$arg" >&2; exit 22;;
    *last=LAST*)
      if [ -n "${STUB_CURL_FAIL_SECOND_PAGE:-}" ]; then
        exit 22
      fi
      write_headers "${STUB_TAGS_ENDLESS:-}"
      cat "${STUB_TAGS_JSON_2:-$STUB_TAGS_JSON}"
      exit 0;;
    */tags/list*)
      write_headers "${STUB_TAGS_ENDLESS:-}${STUB_TAGS_JSON_2:+page2}"
      cat "$STUB_TAGS_JSON"
      exit 0;;
  esac
done
exit 22
"""


def pin_run(versions, image, flavor, primary, published=(), curl_fails=False,
            published_page2=None, endless=False, first_page_body=None,
            second_page_body=None, curl_fails_on_second_page=False):
    """Run the step's script on one cell, with `curl` stubbed to answer `published`.

    Under `bash -e`, which is the shell GHA runs a `run:` body with (`bash -e {0}`, no
    `shell:` key anywhere in the workflow): a command that fails mid-script aborts the
    step there, and a row that read the outputs of a plain `bash -c` run would pass on a
    script CI never finishes."""
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "github_output"
        out.touch()
        tags_json = pathlib.Path(tmp) / "tags.json"
        tags_json.write_text(json.dumps({"tags": list(published)})
                             if first_page_body is None else first_page_body)
        curl = pathlib.Path(tmp) / "curl"
        curl.write_text(STUB_CURL)
        curl.chmod(0o755)
        os_name = "alpine" if versions["OS"].startswith("alpine") else "ubuntu"
        env = dict(os.environ, IMAGE_VARIANT=image, FLAVOR_SUFFIX=flavor,
                   GITHUB_OUTPUT=str(out), PATH=f"{tmp}:{os.environ['PATH']}",
                   PACKAGE=f"jclaveau/{os_name}-{image}{flavor}",
                   REGISTRY_USER="stub-actor", REGISTRY_TOKEN="stub-token",
                   STUB_TAGS_JSON=str(tags_json), **primary, **versions)
        if curl_fails:
            env["STUB_CURL_FAIL"] = "1"
        if published_page2 is not None or second_page_body is not None:
            page2 = pathlib.Path(tmp) / "tags-page-2.json"
            page2.write_text(json.dumps({"tags": list(published_page2 or ())})
                             if second_page_body is None else second_page_body)
            env["STUB_TAGS_JSON_2"] = str(page2)
        if curl_fails_on_second_page:
            env["STUB_CURL_FAIL_SECOND_PAGE"] = "1"
        if endless:
            env["STUB_TAGS_ENDLESS"] = "1"
        run = subprocess.run(["bash", "-e", "-c", SCRIPT], env=env,
                             capture_output=True, text=True)
        written = None if run.returncode else github_output(out, "pin")
    return run, written


def pin_outputs(versions, image, flavor, primary, label, row_checks, published=(),
                curl_fails=False):
    """`pin_run`'s GITHUB_OUTPUT as a dict, or None once the exit is charged."""
    global failures, checks
    run, written = pin_run(versions, image, flavor, primary, published, curl_fails)
    if written is None:
        # The caller's own count, so the tally's denominator does not move with
        # the failure, and both streams, because this workflow reports with
        # `::error::` on stdout.
        failures += row_checks
        checks += row_checks
        print(f"FAIL {label}: pin script exited {run.returncode}\n"
              f"  {(run.stderr + run.stdout).strip()}")
    return written


def cell_label(versions, image, flavor):
    return f"{versions['OS']} {versions['NODE']} {image}{flavor or ' (hardened)'}"


for versions, image, flavor, want_tag, want_major in ROWS:
    label = cell_label(versions, image, flavor)
    got = pin_outputs(versions, image, flavor, cell_primary(versions), label, 2)
    if got is not None:
        check(f"{label} tag", got.get("tag"), want_tag)
        check(f"{label} majors_pin_tag", got.get("majors_pin_tag"), want_major)

for versions, primary, image, flavor, want_moves_pin in OFF_PRIMARY_ROWS:
    label = (f"{cell_label(versions, image, flavor)} under primary"
             f" {primary['PRIMARY_OS']} {primary['PRIMARY_NODE_MAJOR']}"
             f" {primary['PRIMARY_PNPM_MAJOR']}")
    got = pin_outputs(versions, image, flavor, primary, label, 1)
    if got is not None:
        check(f"{label} moves_majors_pin", got.get("moves_majors_pin"),
              want_moves_pin)

for published, want_moves_pin in GUARD_ROWS:
    label = f"node24.22/pnpm12.16 against {published or '()'}"
    got = pin_outputs(FROZEN, "dood-pnpm-gyp", "", PRIMARY, label, 1, published)
    if got is not None:
        check(f"{label} moves_majors_pin", got.get("moves_majors_pin"),
              want_moves_pin)

for published, want_moves_pin in SUDOER_GUARD_ROWS:
    label = f"node24.22/pnpm12.16 -sudoer against {published}"
    got = pin_outputs(FROZEN, "dind-pnpm-gyp", "-sudoer", PRIMARY, label, 1, published)
    if got is not None:
        check(f"{label} moves_majors_pin", got.get("moves_majors_pin"),
              want_moves_pin)

# A build that cannot read the published tags cannot tell a forward move from a backward
# one, so it keeps its version pin and says why it left the moving tag alone.
unread_run, unread = pin_run(FROZEN, "dood-pnpm-gyp", "", PRIMARY, curl_fails=True)
check("unreadable tag listing exits 0",
      (unread_run.returncode, unread_run.stderr), (0, ""))
check("unreadable tag listing does not move the pin",
      unread and unread.get("moves_majors_pin"), "false")
check("unreadable tag listing names the package and the tag", unread_run.stdout,
      "::warning::the published tags of jclaveau/ubuntu-dood-pnpm-gyp could not be read,"
      " so this build does not move ubuntu26.04-node24-pnpm12-gyp\n")

# A full page is NOT that case any more: 1000 tags is what GHCR puts on a page whatever
# `n` asks, so a full page with no `Link: rel="next"` is the whole listing, and a bail-out
# on its count would freeze every pin of the 20 packages that hold one.
full_page_run, full_page = pin_run(
    FROZEN, "dood-pnpm-gyp", "", PRIMARY,
    published=[f"sha-{i:06d}" for i in range(1000)])
check("full tag page exits 0",
      (full_page_run.returncode, full_page_run.stderr), (0, ""))
check("full tag page moves the pin",
      full_page and full_page.get("moves_majors_pin"), "true")
check("full tag page warns about nothing", full_page_run.stdout, "")

# The tags that decide the move live on page 2 in the real packages: 1323 of
# `ubuntu-dood-pnpm-gyp`'s 1439 tags are `sha-<sha>` ones, and every node24 version pin
# sits past the first page. A read that stops at page 1 sees none of them, reads the pin
# as unpublished, and moves it backwards onto an older minor without a word.
paged_run, paged = pin_run(
    FROZEN, "dood-pnpm-gyp", "", PRIMARY,
    published=[f"sha-{i:06d}" for i in range(1000)],
    published_page2=["ubuntu26.04-node24.25-pnpm12.16-gyp"])
check("page 2 exits 0", (paged_run.returncode, paged_run.stderr), (0, ""))
check("a newer minor on page 2 holds the pin",
      paged and paged.get("moves_majors_pin"), "false")
check("a newer minor on page 2 is named", paged_run.stdout,
      "::notice::ubuntu26.04-node24-pnpm12-gyp holds the node/pnpm minors 24.25.12.16,"
      " newer than this build's 24.22.12.16, so it stays on them\n")

# The same read, page 2 holding only older minors: paging answers the question, it does
# not freeze the pin.
older_page2_run, older_page2 = pin_run(
    FROZEN, "dood-pnpm-gyp", "", PRIMARY,
    published=[f"sha-{i:06d}" for i in range(1000)],
    published_page2=["ubuntu26.04-node24.19-pnpm12.16-gyp"])
check("older minors on page 2 exit 0",
      (older_page2_run.returncode, older_page2_run.stderr), (0, ""))
check("older minors on page 2 move the pin",
      older_page2 and older_page2.get("moves_majors_pin"), "true")
check("older minors on page 2 warn about nothing", older_page2_run.stdout, "")

# A page the registry answers 200 with a body `jq` cannot parse — an edge error page, a
# truncated response — is the unreadable case as much as a failed request is. Deciding on
# the pages that did parse reads the pin as unpublished and walks it backwards, which is
# the move paging was added to stop. jq's own parse error is the step log's stderr here,
# so this row charges the exit status alone.
bad_body_run, bad_body = pin_run(
    FROZEN, "dood-pnpm-gyp", "", PRIMARY,
    published=["ubuntu26.04-node24.19-pnpm12.16-gyp"],
    second_page_body="<html><body>502 Bad Gateway</body></html>")
check("an unparseable page exits 0", bad_body_run.returncode, 0)
check("an unparseable page does not move the pin",
      bad_body and bad_body.get("moves_majors_pin"), "false")
check("an unparseable page names the package and the tag", bad_body_run.stdout,
      "::warning::the published tags of jclaveau/ubuntu-dood-pnpm-gyp could not be read,"
      " so this build does not move ubuntu26.04-node24-pnpm12-gyp\n")

# A registry token lives minutes and 20 pages is 20 requests, so the listing can fail
# once paging has started. `published_page2` is what makes page 1 link a second one; the
# request for it is what fails.
page2_fails_run, page2_fails = pin_run(
    FROZEN, "dood-pnpm-gyp", "", PRIMARY,
    published=["ubuntu26.04-node24.19-pnpm12.16-gyp"],
    published_page2=[], curl_fails_on_second_page=True)
check("a failed page 2 exits 0",
      (page2_fails_run.returncode, page2_fails_run.stderr), (0, ""))
check("a failed page 2 does not move the pin",
      page2_fails and page2_fails.get("moves_majors_pin"), "false")
check("a failed page 2 names the package and the tag", page2_fails_run.stdout,
      "::warning::the published tags of jclaveau/ubuntu-dood-pnpm-gyp could not be read,"
      " so this build does not move ubuntu26.04-node24-pnpm12-gyp\n")

# GHCR answers a package that holds no tags `{"tags":null}`, and an empty listing is read,
# not unreadable: nothing holds the pin, so this build takes it.
no_tags_run, no_tags = pin_run(FROZEN, "dood-pnpm-gyp", "", PRIMARY,
                               first_page_body='{"tags":null}')
check("a null tag list exits 0",
      (no_tags_run.returncode, no_tags_run.stderr), (0, ""))
check("a null tag list moves the pin",
      no_tags and no_tags.get("moves_majors_pin"), "true")
check("a null tag list warns about nothing", no_tags_run.stdout, "")

# A listing that never ends is the unreadable case: the step stops at its page bound and
# says so, rather than deciding on the pages it did read.
endless_run, endless = pin_run(FROZEN, "dood-pnpm-gyp", "", PRIMARY,
                               published=["ubuntu26.04-node24.19-pnpm12.16-gyp"],
                               endless=True)
check("an endless listing exits 0",
      (endless_run.returncode, endless_run.stderr), (0, ""))
check("an endless listing does not move the pin",
      endless and endless.get("moves_majors_pin"), "false")
check("an endless listing names the page bound", endless_run.stdout,
      "::warning::the published tags of jclaveau/ubuntu-dood-pnpm-gyp run past 20 pages"
      " of 1000, so this build does not move ubuntu26.04-node24-pnpm12-gyp\n")

# node and pnpm are compared as two fields, not as one `sort -V` key: `24.22.12.15` sorts
# above `24.19.12.16`, so a single key would let this build's newer node minor carry its
# OLDER pnpm minor onto the tag.
BACKWARD_PNPM = dict(FROZEN, PNPM="pnpm12.15")
fields_run, fields = pin_run(BACKWARD_PNPM, "dood-pnpm-gyp", "", PRIMARY,
                             published=["ubuntu26.04-node24.19-pnpm12.16-gyp"])
check("a newer node minor with an older pnpm one exits 0",
      (fields_run.returncode, fields_run.stderr), (0, ""))
check("a newer node minor does not carry an older pnpm one onto the pin",
      fields and fields.get("moves_majors_pin"), "false")
check("the pnpm minor that holds the pin is named", fields_run.stdout,
      "::notice::ubuntu26.04-node24-pnpm12-gyp holds the node/pnpm minors 24.19.12.16,"
      " newer than this build's 24.22.12.15, so it stays on them\n")

# The step refuses rather than defaulting when a primary resolution never arrived: an
# empty value reads as off-primary, so every on-demand build would move a majors-only pin.
for empty, what in (("PRIMARY_NODE_MAJOR", "node major"),
                    ("PRIMARY_PNPM_MAJOR", "pnpm major"),
                    ("PRIMARY_OS", "OS version")):
    empty_run, _ = pin_run(UBUNTU, "dood-pnpm-gyp", "", dict(PRIMARY, **{empty: ""}))
    check(f"empty {empty} refused", empty_run.returncode, 1)
    check(f"empty {empty} names itself", empty_run.stderr,
          f"::error::the primary {what} is empty, so promote cannot tell an"
          " off-primary build from a primary one\n")


# What the primary resolutions are READ from: the ARG default of the stage that installs
# each, which is what a build passing no version input installs. Without these rows the
# reader could return nothing and every on-demand build would look off-primary and move a
# majors-only pin.
def arg_default(dockerfile, arg, prefix, cut):
    # `newline=""` and a split on "\n" so a CRLF line ends in the `\r` the step's
    # `$`-anchored sed also refuses, instead of being translated away here.
    for line in (ROOT / dockerfile).read_text(newline="").split("\n"):
        default = re.fullmatch(f"ARG {arg}=([0-9][0-9.]*)", line)
        if default:
            version = default.group(1)
            return prefix + (version.split(".")[0] if cut == "major" else version)
    refuse(f"{dockerfile} declares no `ARG {arg}=<version>` default,"
           " so this row has no want")


with tempfile.TemporaryDirectory() as tmp:
    out = pathlib.Path(tmp) / "github_output"
    out.touch()
    primary_versions_run = subprocess.run(
        ["bash", "-e", "-c", PRIMARY_SCRIPT], cwd=ROOT, capture_output=True, text=True,
        env=dict(os.environ, GITHUB_OUTPUT=str(out)))
    check("primary_versions step exits 0",
          (primary_versions_run.returncode, primary_versions_run.stderr.strip()), (0, ""))
    primary_versions = github_output(out, "primary_versions")
for output, dockerfile, arg, prefix, cut in (
        ("primary_node_major", "node/Dockerfile", "NODE_VERSION", "node", "major"),
        ("alpine_primary_node_major", "node/Dockerfile.alpine", "NODE_VERSION", "node",
         "major"),
        ("primary_pnpm_major", "pnpm/Dockerfile", "PNPM_VERSION", "pnpm", "major"),
        ("primary_os", "ubuntu-gha-tools/Dockerfile", "OS_VERSION", "ubuntu", "full"),
        ("alpine_primary_os", "alpine-gha-tools/Dockerfile", "OS_VERSION", "alpine",
         "full")):
    check(f"{output} read from {dockerfile}", primary_versions.get(output),
          arg_default(dockerfile, arg, prefix, cut))
# A Dockerfile with no ARG default stops the run: the alternative is an empty output
# that reads as off-primary on every cell.
ARGLESS = {
    "node/Dockerfile": ("ARG NODE_VERSION=<version>", "node major"),
    "pnpm/Dockerfile": ("ARG PNPM_VERSION=<version>", "pnpm major"),
    "ubuntu-gha-tools/Dockerfile": ("ARG OS_VERSION=<version>", "OS version"),
}
for argless, (declaration, what) in ARGLESS.items():
    with tempfile.TemporaryDirectory() as tmp:
        for dockerfile, text in (
                ("node/Dockerfile", "ARG NODE_VERSION=26.13.0\n"),
                ("node/Dockerfile.alpine", "ARG NODE_VERSION=26.13.0\n"),
                ("pnpm/Dockerfile", "ARG PNPM_VERSION=12.18.0\n"),
                ("ubuntu-gha-tools/Dockerfile", "ARG OS_VERSION=26.04\n"),
                ("alpine-gha-tools/Dockerfile", "ARG OS_VERSION=3.24\n")):
            path = pathlib.Path(tmp) / dockerfile
            path.parent.mkdir(exist_ok=True)
            path.write_text("" if dockerfile == argless else text)
        argless_run = subprocess.run(
            ["bash", "-e", "-c", PRIMARY_SCRIPT], cwd=tmp, capture_output=True, text=True,
            env=dict(os.environ, GITHUB_OUTPUT="/dev/null"))
    check(f"ARG-less {argless} refused", argless_run.returncode, 1)
    check(f"ARG-less {argless} names itself", argless_run.stderr,
          f"::error::{argless} declares no {declaration} default,"
          f" so the primary {what} cannot be read\n")

# The majors-only pin MOVES, so the primary major's is gated like `:latest`: an on-demand
# build of an older primary-major minor must not drag that tag back onto it. Off-primary,
# the gate opens on any event, because no main release will ever write that major's
# majors-only pin again. The `majors_pin_tag != ''` half is defensive only —
# `docker/metadata-action@v6` discards a raw tag whose value is empty (`setVersion`
# returns early on `val.length == 0`) rather than publishing `<image>:`, so an ungated
# empty majors-only pin would be silently dropped, not a failed push.
MOVING_GATE = (
    "github.event_name == 'push' || github.event_name == 'schedule' "
    "|| (github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main') "
    "|| (github.event_name == 'workflow_call' && inputs.publish_latest)")
MAJORS_PIN_GATE = "steps.pin.outputs.moves_majors_pin == 'true' || " + MOVING_GATE
check("majors-only pin tag line", (
    "            type=raw,value=${{ steps.pin.outputs.majors_pin_tag }},enable=${{ "
    "steps.pin.outputs.majors_pin_tag != '' && ("
    + MAJORS_PIN_GATE + ") }}\n") in TP, True)
check("`:latest` gated the same", (
    "            type=raw,value=latest,enable=${{ " + MOVING_GATE + " }}\n") in TP, True)

# `imagetools create` pushes every tag `meta` wrote, so the majors-only pin only ships
# while nothing filters the list between the two steps.
promote = TP[TP.index("      - name: Promote tested digest to consumer tags"):]
promote = promote[:promote.index("      - name: Write tag fragment")]
check("promote pushes meta's whole tag list", (
    """jq -cr '.tags | map("-t " + .) | join(" ")' <<< "$DOCKER_METADATA_OUTPUT_JSON\""""
) in promote, True)

# The fragment `aggregate-tags` collects is what `on-demand-build.yml` prints under
# "Build complete. Published:", so an off-primary build lists its majors-only pin there
# too: that is the tag README tells a consumer holding a major to repin to, and the
# requester has no other place to learn it now exists for them.
FRAGMENT_STEP = step_lines("promote", step_name="Write tag fragment")
FRAGMENT_SCRIPT = step_script(FRAGMENT_STEP, "promote's tag fragment step")
check("fragment script has no workflow expression", "${{" in FRAGMENT_SCRIPT, False)
FRAGMENT_ENV = step_env(FRAGMENT_STEP, "promote's tag fragment step")
for name, expression in (
        ("IMAGE",
         "jclaveau/${{ matrix.os }}-${{ matrix.image }}${{ matrix.flavor }}"),
        ("TAG", "${{ steps.pin.outputs.tag }}"),
        ("MAJORS_PIN_TAG", "${{ steps.pin.outputs.majors_pin_tag }}"),
        ("MOVES_MAJORS_PIN", "${{ steps.pin.outputs.moves_majors_pin }}"),
        ("FRAGMENT",
         "/tmp/tag/tag-${{ matrix.os }}-${{ matrix.image }}"
         "${{ matrix.flavor || '-hardened' }}.txt")):
    check(f"fragment env {name}", FRAGMENT_ENV.get(name), expression)

FRAGMENT_ROWS = [
    # A main release: the majors-only pin is pushed by the moving gate, not by this cell,
    # and the requester of an on-demand build of the primary resolution must not read it
    # as a tag this build published.
    ("ubuntu26.04-node26.14-pnpm12.18-gyp", "ubuntu26.04-node26-pnpm12-gyp", "false",
     "jclaveau/ubuntu-dood-pnpm-gyp:ubuntu26.04-node26.14-pnpm12.18-gyp\n"),
    ("ubuntu26.04-node24.22-pnpm12.16-gyp", "ubuntu26.04-node24-pnpm12-gyp", "true",
     "jclaveau/ubuntu-dood-pnpm-gyp:ubuntu26.04-node24.22-pnpm12.16-gyp\n"
     "jclaveau/ubuntu-dood-pnpm-gyp:ubuntu26.04-node24-pnpm12-gyp\n"),
    # An image with no node in its tag has no majors-only pin, so there is one line to
    # write whatever the gate says.
    ("ubuntu26.04", "", "false", "jclaveau/ubuntu-gha-tools:ubuntu26.04\n"),
]
for tag, majors_pin_tag, moves_majors_pin, want_fragment in FRAGMENT_ROWS:
    image = "jclaveau/ubuntu-gha-tools" if majors_pin_tag == "" \
        else "jclaveau/ubuntu-dood-pnpm-gyp"
    with tempfile.TemporaryDirectory() as tmp:
        fragment = pathlib.Path(tmp) / "tag-ubuntu-dood-pnpm-gyp-hardened.txt"
        fragment_run = subprocess.run(
            ["bash", "-e", "-c", FRAGMENT_SCRIPT], capture_output=True, text=True,
            env=dict(os.environ, IMAGE=image, TAG=tag, MAJORS_PIN_TAG=majors_pin_tag,
                     MOVES_MAJORS_PIN=moves_majors_pin, FRAGMENT=str(fragment)))
        label = f"fragment of {tag} moving {moves_majors_pin}"
        check(f"{label} exits 0",
              (fragment_run.returncode, fragment_run.stderr), (0, ""))
        check(label, fragment.read_text() if fragment.exists() else None, want_fragment)

print(f"{checks - failures}/{checks} checks passed")
sys.exit(1 if failures else 0)
