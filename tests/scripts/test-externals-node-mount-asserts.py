#!/usr/bin/env python3
"""Unit test for the mount asserts on the externals node dir.

`grep -q " $RUNNER_EXTERNALS_NODE_DIR " /proc/self/mounts` matches nothing when
the variable is empty, so a step that lost the node layer's ENV died claiming
the image's VOLUME never reached the job -- blaming the mount for a missing
variable. Every one of those asserts must name the variable first.

Reads the workflow as text: the literals are the contract, and the scripts run
on a runner, so there is nothing to execute here.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
LINES = (ROOT / ".github/workflows/test-and-publish.yml").read_text().splitlines()

GUARD = '[ -n "${RUNNER_EXTERNALS_NODE_DIR:-}" ]'
MOUNT = 'grep -q " $RUNNER_EXTERNALS_NODE_DIR " /proc/self/mounts'

failures = 0
checks = 0


def check(label, got, want):
    global failures, checks
    checks += 1
    if got != want:
        print(f"FAIL: {label} — got {got!r}, wanted {want!r}", file=sys.stderr)
        failures += 1


mount_lines = [n for n, line in enumerate(LINES) if MOUNT in line]

# The node layer declares the VOLUME; each consumer layer reads its own mounts,
# since a layer that writes into that path loses it with every other check green.
check("the node layer and its three consumers assert the mount", len(mount_lines), 4)

for number in mount_lines:
    preceding = "\n".join(LINES[max(0, number - 4):number])
    check(f"the assert on line {number + 1} names the variable before using it",
          GUARD in preceding, True)

print(f"externals node mount asserts: {checks - failures}/{checks} checks passed")
sys.exit(1 if failures else 0)
