#!/usr/bin/env python3
"""Unit test for the majors-only twin `promote` pushes beside the version pin.

A minor-pinned tag is composed from the minors `versions` resolves, so the day a
minor moves the old string is never written again: `ubuntu-dood-pnpm-gyp:ubuntu
26.04-node24.22-pnpm12.16-gyp` is a 2026-11-05 build, and the docker.sock gid
floor of 2026-11-21 never reached it. The twin (`ubuntu26.04-node24-pnpm12-gyp`)
is the tag a consumer who must hold node 24 can keep repinning to, so these rows
pin what it is composed of: node and pnpm cut to their major, playwright left
exact (the checkout's `@playwright/test` must equal the shipped browsers), no
twin at all for an image whose tag carries no node, and the `-sudoer` suffix on
both or neither.

The `pin` step's script is read out of the workflow and RUN, so the rows test the
composition itself and not a copy of it. The gate on the twin's tag is a literal
assertion: GitHub resolves those expressions, so there is nothing to execute.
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


def pin_step_lines():
    """`promote`'s `- id: pin` step, from its id line to the next step of that job."""
    lines = TP.splitlines()
    promote_at = lines.index("  promote:")
    # `id: pin` with or without a `name:` above it, so naming the step is not a refusal.
    ids = [i for i, line in enumerate(lines)
           if line.strip() in ("- id: pin", "id: pin") and i > promote_at]
    if len(ids) != 1:
        refuse(f"{WF.name} holds {len(ids)} `id: pin` steps in `promote`, wanted 1")
    start = next(i for i in range(ids[0], promote_at, -1)
                 if lines[i].startswith("      - "))
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith("      - ")), len(lines))
    return lines[start:end]


STEP = pin_step_lines()


def pin_step_env():
    """`NAME: <expression>` of the step's `env:` block — what the script reads."""
    if "        env:" not in STEP:
        refuse("promote's `pin` step has no `env:` block, so its script reads nothing")
    block = {}
    for line in STEP[STEP.index("        env:") + 1:]:
        if not line.startswith(" " * 10):
            break
        name, _, expression = line.strip().partition(": ")
        block[name] = expression
    return block


def pin_step_script():
    """The `run:` body of the step, dedented."""
    runs = [i for i, line in enumerate(STEP) if line.strip().startswith("run:")]
    if len(runs) != 1:
        refuse(f"promote's `pin` step holds {len(runs)} `run:` keys, wanted 1")
    header = STEP[runs[0]].strip()
    if header not in ("run: |", "run: |-"):
        refuse(f"promote's `pin` step writes {header!r}, which this reader cannot dedent")
    return "\n".join(line[10:] for line in STEP[runs[0] + 1:])


SCRIPT = pin_step_script()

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
    "IMAGE": "${{ matrix.image }}",
    "FLAVOR": "${{ matrix.flavor }}",
}
# The rows below supply these themselves, so without these checks the whole `env:`
# block could go and they would all still pass — while every cell published
# `<image>:` and every alpine cell shipped the ubuntu minors.
PIN_ENV = pin_step_env()
for name, expression in WANT_ENV.items():
    check(f"env {name}", PIN_ENV.get(name), expression)

UBUNTU = {"OS": "ubuntu26.04", "NODE": "node26.14", "PNPM": "pnpm12.18", "PW": "pw1.62"}
ALPINE = {"OS": "alpine3.24", "NODE": "node26.13", "PNPM": "pnpm12.18", "PW": "pw1.62"}
# The minors Planner's dead pin was built from, 2026-11-05.
FROZEN = {"OS": "ubuntu26.04", "NODE": "node24.22", "PNPM": "pnpm12.16", "PW": "pw1.54"}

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

for versions, image, flavor, want_tag, want_major in ROWS:
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "github_output"
        out.touch()
        env = dict(os.environ, IMAGE=image, FLAVOR=flavor,
                   GITHUB_OUTPUT=str(out), **versions)
        run = subprocess.run(["bash", "-c", SCRIPT], env=env,
                             capture_output=True, text=True)
        label = (f"{versions['OS']} {versions['NODE']} {image}"
                 f"{flavor or ' (hardened)'}")
        if run.returncode != 0:
            # Two, so the tally's denominator does not move with the failure, and
            # both streams, because this workflow reports with `::error::` on stdout.
            failures += 2
            checks += 2
            print(f"FAIL {label}: pin script exited {run.returncode}\n"
                  f"  {(run.stderr + run.stdout).strip()}")
            continue
        got = {}
        for line in out.read_text().splitlines():
            name, separator, value = line.partition("=")
            if not separator:
                refuse(f"the `pin` step wrote {line!r} to GITHUB_OUTPUT,"
                       " which is not `name=value`")
            got[name] = value
    check(f"{label} tag", got.get("tag"), want_tag)
    check(f"{label} major_tag", got.get("major_tag"), want_major)

# The twin MOVES, so it is gated like `:latest`: an on-demand build of an off-primary
# pin must not drag the major's tag back onto an older minor. The `major_tag != ''`
# half is defensive only — `docker/metadata-action@v6` discards a raw tag whose value
# is empty (`setVersion` returns early on `val.length == 0`) rather than publishing
# `<image>:`, so an ungated empty twin would be silently dropped, not a failed push.
MOVING_GATE = (
    "github.event_name == 'push' || github.event_name == 'schedule' "
    "|| (github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main') "
    "|| (github.event_name == 'workflow_call' && inputs.publish_latest)")
check("twin tag line", (
    "            type=raw,value=${{ steps.pin.outputs.major_tag }},enable=${{ "
    "steps.pin.outputs.major_tag != '' && (" + MOVING_GATE + ") }}\n") in TP, True)
check("`:latest` gated the same", (
    "            type=raw,value=latest,enable=${{ " + MOVING_GATE + " }}\n") in TP, True)

# `imagetools create` pushes every tag `meta` wrote, so the twin only ships while
# nothing filters the list between the two steps.
promote = TP[TP.index("      - name: Promote tested digest to consumer tags"):]
promote = promote[:promote.index("      - name: Write tag fragment")]
check("promote pushes meta's whole tag list", (
    """jq -cr '.tags | map("-t " + .) | join(" ")' <<< "$DOCKER_METADATA_OUTPUT_JSON\""""
) in promote, True)

print(f"{checks - failures}/{checks} checks passed")
sys.exit(1 if failures else 0)
