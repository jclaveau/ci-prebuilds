#!/usr/bin/env python3
"""Unit test for the two tags a build pushes: the run-scoped one and `edge`.

Exists because both have shipped one run's image under another's name. On a
`sha-<sha>` build tag, the push run a merge fires and an on-demand build of the
same head write the same intermediate tags, so each reads and promotes the
other's images: run 46777722096 built node 24.22.1 and published it under
`alpine3.24-node26.13-pnpm12.18-gyp`. And `edge` is the retag source for a
layer a LATER run finds unchanged, so a version-pinned build that moves it
hands the default tags a pinned image.

Reads the workflow files as text -- the literals are the contract, and GitHub
resolves the expressions, so there is nothing to execute here.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
TP = (ROOT / ".github/workflows/test-and-publish.yml").read_text()
LAYER = (ROOT / ".github/actions/build-layer/action.yml").read_text()

failures = 0
checks = 0


def check(label, got, want):
    global failures, checks
    checks += 1
    if got != want:
        print(f"FAIL: {label} — got {got!r}, wanted {want!r}", file=sys.stderr)
        failures += 1


# ------------------------------------------------------- the run-scoped build tag

# One declaration, so a second output cannot hand half the chain another tag.
build_tags = re.findall(r"^      build_tag: (.+)$", TP, re.M)
check("test-and-publish declares one build_tag", len(build_tags), 1)
check("the build tag carries the run id, not the sha alone",
      build_tags and build_tags[0].strip(),
      "sha-${{ github.sha }}-r${{ github.run_id }}")

# A second literal would be a tag two runs of one sha share again, whatever the
# output above says.
check("no other job composes a tag from the sha alone",
      re.findall(r"sha-\$\{\{ github\.sha \}\}(?!-r)", TP), [])

# Every build job must take the tag from the one output, so a new call site
# cannot reintroduce its own.
call_sites = re.findall(r"^          build_tag: (.+)$", TP, re.M)
check("every build-layer call site reads the github-context output",
      sorted(set(call_sites)), ["${{ needs.github-context.outputs.build_tag }}"])
check("the call sites are the whole build chain", len(call_sites), 15)

# --------------------------------------------------------------- the `edge` tag

edge = re.search(r"^          type=raw,value=edge(.*)$", LAYER, re.M)
check("build-layer pushes an edge tag", bool(edge), True)
check("the edge tag is gated off the on-demand events",
      edge and edge.group(1),
      ",enable=${{ github.event_name != 'issues'"
      " && github.event_name != 'issue_comment' }}")

# The run-scoped tag is the one thing every build must push, gate or no gate.
check("the run-scoped tag is pushed unconditionally",
      "type=raw,value=${{ inputs.build_tag }}\n" in LAYER, True)

print(f"image tag isolation: {checks - failures}/{checks} checks passed")
sys.exit(1 if failures else 0)
