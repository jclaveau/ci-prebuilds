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
outside the moving gate — a build of a major that is not the primary one, the only
writer such a majors-only pin will ever have again — and that the primary major is
read from each node stage's ARG default rather than coming out empty, which would
mark every cell off-primary.

The `pin` step's script is read out of the workflow and RUN, so the rows test the
composition itself and not a copy of it. The gate on the majors-only pin's tag is a
literal assertion: GitHub resolves those expressions, so there is nothing to execute.
"""
import os
import pathlib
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


def step_lines(job, step_id):
    """A job's `- id: <step_id>` step, from its id line to the next step of that job."""
    lines = TP.splitlines()
    job_at = lines.index(f"  {job}:")
    # The id with or without a `name:` above it, so naming the step is not a refusal.
    ids = [i for i, line in enumerate(lines)
           if line.strip() in (f"- id: {step_id}", f"id: {step_id}") and i > job_at]
    if len(ids) != 1:
        refuse(f"{WF.name} holds {len(ids)} `id: {step_id}` steps in `{job}`, wanted 1")
    start = next(i for i in range(ids[0], job_at, -1)
                 if lines[i].startswith("      - "))
    # Any non-blank line shallower than the step's keys ends it: the next step, or a
    # comment between two steps — which `run:`'s block scalar cannot contain.
    end = next((i for i in range(start + 1, len(lines))
                if lines[i] and not lines[i].startswith(" " * 8)), len(lines))
    return lines[start:end]


STEP = step_lines("promote", "pin")
PRIMARY_STEP = step_lines("github-context", "primary_node")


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
PRIMARY_SCRIPT = step_script(PRIMARY_STEP, "github-context's `primary_node` step")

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
}
# The rows below supply these themselves, so without these checks the whole `env:`
# block could go and they would all still pass — while every cell published
# `<image>:` and every alpine cell shipped the ubuntu minors.
PIN_ENV = step_env(STEP, "promote's `pin` step")
for name, expression in WANT_ENV.items():
    check(f"env {name}", PIN_ENV.get(name), expression)

UBUNTU = {"OS": "ubuntu26.04", "NODE": "node26.14", "PNPM": "pnpm12.18", "PW": "pw1.62"}
ALPINE = {"OS": "alpine3.24", "NODE": "node26.13", "PNPM": "pnpm12.18", "PW": "pw1.62"}
# The minors Planner's dead pin was built from, 2026-11-05.
FROZEN = {"OS": "ubuntu26.04", "NODE": "node24.22", "PNPM": "pnpm12.16", "PW": "pw1.54"}
# The primary major the rows run under, a fixture like the minors above: UBUNTU and
# ALPINE are then primary builds and FROZEN is off-primary. The real one is read per
# arm at runtime, from the ARG default of that arm's node stage (rows below).
PRIMARY = "node26"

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
]

# Whether the cell publishes its majors-only pin outside the moving gate, per (versions,
# the primary major at that time, image, flavor, off_primary_major). True in exactly one
# case: the built major is not the primary one, so this on-demand build is the only
# writer that major's majors-only pin will ever have again.
OFF_PRIMARY_ROWS = [
    (UBUNTU, PRIMARY, "dood-pnpm-gyp", "", "false"),
    (ALPINE, PRIMARY, "dind-playwright-gyp", "-sudoer", "false"),
    # An image with no node in its tag has no majors-only pin to move, primary major or
    # not.
    (UBUNTU, PRIMARY, "gha-tools", "", "false"),
    (FROZEN, PRIMARY, "dood-node", "", "true"),
    # Planner's stranded pin: node 24 built while node 26 is primary. Its majors-only pin
    # exists from the next on-demand build of node 24 onward, and that build moves it.
    (FROZEN, PRIMARY, "dood-pnpm-gyp", "", "true"),
    (FROZEN, PRIMARY, "dind-pnpm-gyp", "-sudoer", "true"),
    # The same minors back when node 24 WAS primary: an on-demand build of an older
    # minor of the primary major leaves its majors-only pin to the moving gate, so the tag
    # cannot be dragged backwards onto that older minor.
    (FROZEN, "node24", "dood-pnpm-gyp", "", "false"),
]


def pin_outputs(versions, image, flavor, primary_node_major, label):
    """Run the step's script on one cell; its GITHUB_OUTPUT as a dict, or None."""
    global failures, checks
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "github_output"
        out.touch()
        env = dict(os.environ, IMAGE_VARIANT=image, FLAVOR_SUFFIX=flavor,
                   PRIMARY_NODE_MAJOR=primary_node_major,
                   GITHUB_OUTPUT=str(out), **versions)
        run = subprocess.run(["bash", "-c", SCRIPT], env=env,
                             capture_output=True, text=True)
        if run.returncode != 0:
            # Two, so the tally's denominator does not move with the failure, and
            # both streams, because this workflow reports with `::error::` on stdout.
            failures += 2
            checks += 2
            print(f"FAIL {label}: pin script exited {run.returncode}\n"
                  f"  {(run.stderr + run.stdout).strip()}")
            return None
        got = {}
        for line in out.read_text().splitlines():
            name, separator, value = line.partition("=")
            if not separator:
                refuse(f"the `pin` step wrote {line!r} to GITHUB_OUTPUT,"
                       " which is not `name=value`")
            got[name] = value
    return got


def cell_label(versions, image, flavor):
    return f"{versions['OS']} {versions['NODE']} {image}{flavor or ' (hardened)'}"


for versions, image, flavor, want_tag, want_major in ROWS:
    label = cell_label(versions, image, flavor)
    got = pin_outputs(versions, image, flavor, PRIMARY, label)
    if got is not None:
        check(f"{label} tag", got.get("tag"), want_tag)
        check(f"{label} majors_pin_tag", got.get("majors_pin_tag"), want_major)

for versions, primary, image, flavor, want_off in OFF_PRIMARY_ROWS:
    label = f"{cell_label(versions, image, flavor)} under primary {primary}"
    got = pin_outputs(versions, image, flavor, primary, label)
    if got is not None:
        check(f"{label} off_primary_major", got.get("off_primary_major"), want_off)

# The step refuses rather than defaulting when the primary major never arrived: an
# empty value reads as off-primary, so every on-demand build would move a majors-only pin.
with tempfile.TemporaryDirectory() as tmp:
    out = pathlib.Path(tmp) / "github_output"
    out.touch()
    empty = subprocess.run(
        ["bash", "-c", SCRIPT], capture_output=True, text=True,
        env=dict(os.environ, IMAGE_VARIANT="dood-pnpm-gyp", FLAVOR_SUFFIX="",
                 PRIMARY_NODE_MAJOR="", GITHUB_OUTPUT=str(out), **UBUNTU))
check("empty PRIMARY_NODE_MAJOR refused", empty.returncode, 1)
check("empty PRIMARY_NODE_MAJOR names itself", (
    "::error::the primary node major is empty, so promote cannot tell an"
    " off-primary build from a primary one") in empty.stderr, True)


# What the primary major is READ from: the ARG default of each node stage, which is
# what a build passing no `node_version` installs. Without these rows the reader could
# return nothing and every on-demand build would look off-primary and move a majors-only
# pin.
def arg_node_major(dockerfile):
    for line in (ROOT / dockerfile).read_text().splitlines():
        if line.startswith("ARG NODE_VERSION="):
            return "node" + line.split("=", 1)[1].split(".")[0]
    refuse(f"{dockerfile} declares no `ARG NODE_VERSION=`, so this row has no want")


with tempfile.TemporaryDirectory() as tmp:
    out = pathlib.Path(tmp) / "github_output"
    out.touch()
    read = subprocess.run(["bash", "-c", PRIMARY_SCRIPT], cwd=ROOT,
                          capture_output=True, text=True,
                          env=dict(os.environ, GITHUB_OUTPUT=str(out)))
    check("primary_node step exits 0", (read.returncode, read.stderr.strip()), (0, ""))
    read_out = dict(line.partition("=")[::2] for line in out.read_text().splitlines())
check("primary_node_major read from node/Dockerfile",
      read_out.get("primary_node_major"), arg_node_major("node/Dockerfile"))
check("alpine_primary_node_major read from node/Dockerfile.alpine",
      read_out.get("alpine_primary_node_major"),
      arg_node_major("node/Dockerfile.alpine"))
# A Dockerfile with no ARG default stops the run: the alternative is an empty output
# that reads as off-primary on every cell.
with tempfile.TemporaryDirectory() as tmp:
    (pathlib.Path(tmp) / "node").mkdir()
    (pathlib.Path(tmp) / "node/Dockerfile").write_text("FROM ubuntu:26.04\n")
    (pathlib.Path(tmp) / "node/Dockerfile.alpine").write_text("FROM alpine:3.24\n")
    blind = subprocess.run(["bash", "-c", PRIMARY_SCRIPT], cwd=tmp,
                           capture_output=True, text=True,
                           env=dict(os.environ, GITHUB_OUTPUT="/dev/null"))
check("ARG-less node/Dockerfile refused", blind.returncode, 1)
check("ARG-less node/Dockerfile names itself", (
    "::error::node/Dockerfile declares no ARG NODE_VERSION=<version> default,"
    " so the primary node major cannot be read") in blind.stderr, True)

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
MAJORS_PIN_GATE = "steps.pin.outputs.off_primary_major == 'true' || " + MOVING_GATE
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

print(f"{checks - failures}/{checks} checks passed")
sys.exit(1 if failures else 0)
