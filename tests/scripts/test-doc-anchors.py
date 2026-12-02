#!/usr/bin/env python3
"""Row: every same-file `](#anchor)` link in a tracked .md names a heading of that file.

A link that scrolls nowhere is invisible in a diff and silent on GitHub. node/README.md
carried two: one left behind when "Warming the runner's Node for the first JS action"
became "... when it outruns the image", and one written against a heading that never
existed (`#one-entry-point-ci-prebuilds` for `## One entry point`).

Same-file links only. The cross-file half (`../pnpm/README.md#anchor`) has six breaks of
its own across four READMEs, each needing a replacement anchor someone has to choose, so
it waits for that pass instead of holding this row red.
"""
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

failures = 0
checks = 0


def check(label, got, want):
    global failures, checks
    checks += 1
    if got != want:
        print(f"FAIL: {label} — got {got!r}, wanted {want!r}", file=sys.stderr)
        failures += 1


def heading_anchor(heading_text):
    """GitHub's slug: lowercased, punctuation dropped, then every space a hyphen.

    One hyphen per space, never a collapsed run: a heading whose dropped punctuation
    leaves two spaces (`node layer — ...`) anchors with two hyphens on GitHub.
    """
    without_punctuation = re.sub(r"[^\w\s-]", "", heading_text.strip().lower())
    return re.sub(r"\s", "-", without_punctuation.strip())


def tracked_markdown_files():
    listing = subprocess.run(
        ["git", "ls-files", "*.md"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    )
    return listing.stdout.split()


def broken_same_file_links():
    broken = []
    for markdown_file in tracked_markdown_files():
        text = (REPO_ROOT / markdown_file).read_text()
        anchors = {
            heading_anchor(heading.group(1))
            for heading in re.finditer(r"^#{1,6}\s+(.*)$", text, re.M)
        }
        for link in re.finditer(r"\]\(#([a-zA-Z0-9_-]+)\)", text):
            if link.group(1) not in anchors:
                line = text[: link.start()].count("\n") + 1
                broken.append(f"{markdown_file}:{line} #{link.group(1)}")
    return broken


# The slug rule the links are measured against, pinned on the headings this repo writes.
check("backticks and a slash drop out", heading_anchor("Keeping `actions/setup-node`"),
      "keeping-actionssetup-node")
check("an apostrophe drops out", heading_anchor("Alpine: the runner's node"),
      "alpine-the-runners-node")
check("case and spaces", heading_anchor("One Entry Point"), "one-entry-point")
check("a braced tag keeps its hyphens",
      heading_anchor("node layer — `{ubuntu,alpine}-{dood,dind}-node`"),
      "node-layer--ubuntualpine-dooddind-node")

check("every same-file anchor link names a heading of its file",
      broken_same_file_links(), [])

if failures:
    print(f"{failures} of {checks} row(s) failed", file=sys.stderr)
    sys.exit(1)
print(f"all {checks} rows passed")
