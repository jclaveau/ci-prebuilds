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


def pin_script():
    """The `run:` body of promote's `- id: pin` step, dedented."""
    lines = TP.splitlines()
    start = lines.index("      - id: pin")
    run = next(i for i in range(start, len(lines)) if lines[i] == "        run: |")
    body = []
    for line in lines[run + 1:]:
        if line.strip() and not line.startswith(" " * 10):
            break
        body.append(line[10:])
    return "\n".join(body)


SCRIPT = pin_script()

# A `${{ }}` expression in the script would be a literal here and silently void
# every row below, so the step keeps its matrix inputs in `env:`.
check("pin script has no workflow expression", "${{" in SCRIPT, False)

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
        if run.returncode != 0:
            failures += 1
            checks += 1
            print(f"FAIL {image}{flavor}: pin script exited {run.returncode}\n"
                  f"  {run.stderr.strip()}")
            continue
        got = dict(line.split("=", 1) for line in out.read_text().splitlines())
    label = f"{versions['OS']} {image}{flavor or ' (hardened)'}"
    check(f"{label} tag", got.get("tag"), want_tag)
    check(f"{label} major_tag", got.get("major_tag"), want_major)

# An empty value would publish `<image>:` and fail the push, and the twin MOVES,
# so it is gated like `:latest`: an on-demand build of an off-primary pin must not
# drag the major's tag back onto an older minor.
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
