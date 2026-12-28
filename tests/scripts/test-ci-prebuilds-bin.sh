#!/usr/bin/env bash
# Rows for node/ci-prebuilds.sh: what it execs, what it refuses and with which whole
# message, and that its command list covers every tool a Dockerfile puts on PATH.
#
# The commands are shims on a scratch PATH, so a row asserts the argv the dispatcher
# forwarded without any real tool running. The list row reads the Dockerfiles instead:
# a tool added to an image without a line here would otherwise be refused at runtime.
#
# The runtime half — the dispatcher really shipping in the image — is `test-node-usage`
# in .github/workflows/test-and-publish.yml.

set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
DISPATCHER="$ROOT/node/ci-prebuilds.sh"
[[ -f "$DISPATCHER" ]] || { echo "FAIL: $DISPATCHER not found" >&2; exit 1; }

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/bin"
cp "$DISPATCHER" "$WORK/bin/ci-prebuilds"
chmod 755 "$WORK/bin/ci-prebuilds"
for shimmed_command in fasten-js-actions record-image-tool; do
  printf '#!/bin/sh\necho "%s ran: $*"\n' "$shimmed_command" > "$WORK/bin/$shimmed_command"
  chmod 755 "$WORK/bin/$shimmed_command"
done
# Only the scratch dir and coreutils: a command this box happens to have must not count as
# one the image ships.
export PATH="$WORK/bin:/usr/bin:/bin"

failures=0
check() {
  local label=$1 expected=$2 got=$3
  if [[ "$got" == "$expected" ]]; then
    echo "ok   $label"
  else
    echo "FAIL $label"
    echo "       expected: $expected"
    echo "       got:      $got"
    failures=$((failures + 1))
  fi
}

SHIPPED="fasten-js-actions, record-image-tool"

# --- it execs the flat name, argv and all ----------------------------------------------
check "exec: forwards the command's own arguments" \
  "fasten-js-actions ran: /__e 24" \
  "$(ci-prebuilds fasten-js-actions /__e 24)"
check "exec: no arguments to forward" \
  "record-image-tool ran: " \
  "$(ci-prebuilds record-image-tool)"
check "exec: the command's exit code is the step's" \
  "7" \
  "$(printf '#!/bin/sh\nexit 7\n' > "$WORK/bin/record-image-tool"; \
     ci-prebuilds record-image-tool >/dev/null 2>&1; echo $?)"
printf '#!/bin/sh\necho "record-image-tool ran: $*"\n' > "$WORK/bin/record-image-tool"

# --- the guard a consumer writes -------------------------------------------------------
# A step's script runs under `sh -e`: absent is silent because the job may run on another
# image or on the host VM, present is loud because then the tool is the job's own concern.
# The line is READ from the READMEs, so these rows run what a consumer pastes and the two
# copies of it cannot drift apart.
readme_guard_line() {
  local file=$1 matches
  matches=$(grep -c -- "- run: '! command -v" "$file")
  [[ "$matches" == 1 ]] || {
    echo "FAIL: $file holds $matches guard lines, expected 1" >&2
    exit 1
  }
  grep -h -- "- run: '! command -v" "$file"
}
GUARD_LINE=$(readme_guard_line "$ROOT/README.md")
check "guard: the top-level and node READMEs print the same line" \
  "$GUARD_LINE" \
  "$(readme_guard_line "$ROOT/node/README.md")"
GUARD=${GUARD_LINE#*- run: \'}
GUARD=${GUARD%\'}

check "guard: exits 0 where no ci-prebuilds image is under the job" \
  "0" \
  "$(PATH=/usr/bin:/bin sh -e -c "$GUARD" >/dev/null 2>&1; echo $?)"
check "guard: runs the command on a ci-prebuilds image" \
  "fasten-js-actions ran: " \
  "$(sh -e -c "$GUARD")"

# An ubuntu image ships the dispatcher and NOT the tool (node/Dockerfile against
# node/Dockerfile.alpine), and the dispatcher refuses a tool it does not carry with exit 2.
# A guard naming the dispatcher therefore reds every ubuntu job, which is the one shape a
# PATH holding both tools cannot show.
mkdir -p "$WORK/ubuntu-bin"
cp "$DISPATCHER" "$WORK/ubuntu-bin/ci-prebuilds"
chmod 755 "$WORK/ubuntu-bin/ci-prebuilds"
check "guard: exits 0 on an image shipping the dispatcher without the tool" \
  "0" \
  "$(PATH="$WORK/ubuntu-bin:/usr/bin:/bin" sh -e -c "$GUARD" >/dev/null 2>&1; echo $?)"
check "guard: says nothing on an image shipping the dispatcher without the tool" \
  "" \
  "$(PATH="$WORK/ubuntu-bin:/usr/bin:/bin" sh -e -c "$GUARD" 2>&1 || true)"

# --- refusals, each by its whole message -----------------------------------------------
check "no command: refused by the whole message" \
  "ci-prebuilds: needs a command. This image ships: $SHIPPED" \
  "$(ci-prebuilds 2>&1 >/dev/null || true)"
check "no command: exit 2" \
  "2" \
  "$(ci-prebuilds >/dev/null 2>&1; echo $?)"
check "unknown command: refused by the whole message" \
  "ci-prebuilds: unknown command \"fasten-prepare\". This image ships: $SHIPPED" \
  "$(ci-prebuilds fasten-prepare 2>&1 >/dev/null || true)"
check "unknown command: exit 2" \
  "2" \
  "$(ci-prebuilds fasten-prepare >/dev/null 2>&1; echo $?)"
# What a tag pinned before a command exists, or an alpine-only tool on ubuntu, hits: loud,
# because the job named a command this repo has and asked an image that does not carry it.
check "a command of another flavor: refused by the whole message" \
  "ci-prebuilds: start-dockerd is not in this image, which ships: $SHIPPED" \
  "$(ci-prebuilds start-dockerd 2>&1 >/dev/null || true)"
check "a command of another flavor: exit 2" \
  "2" \
  "$(ci-prebuilds start-dockerd >/dev/null 2>&1; echo $?)"
check "commands takes no arguments: refused by the whole message" \
  "ci-prebuilds: commands takes no arguments, got: fasten-js-actions" \
  "$(ci-prebuilds commands fasten-js-actions 2>&1 >/dev/null || true)"
check "commands takes no arguments: exit 2" \
  "2" \
  "$(ci-prebuilds commands fasten-js-actions >/dev/null 2>&1; echo $?)"

# --- what this image ships -------------------------------------------------------------
check "commands: the shipped ones, with where they run from" \
  "fasten-js-actions	$WORK/bin/fasten-js-actions
record-image-tool	$WORK/bin/record-image-tool" \
  "$(ci-prebuilds commands)"
check "help: the usage, exit 0" \
  "usage: ci-prebuilds <command> [args]
       ci-prebuilds commands   # what this image ships, and from where
0" \
  "$(ci-prebuilds --help; echo $?)"

# --- the list covers every tool a Dockerfile installs ----------------------------------
# A name under /usr/local/bin this repo authors: either <dir>/<name>.sh is COPYed there, or
# a Dockerfile heredoc writes it. Foreign binaries (node, sccache, rustc) have neither, and
# build helpers keep their .sh suffix, so neither shape picks them up. The dispatcher itself
# is installed the same way and is not one of its own commands.
installed_commands=$(
  {
    grep -rhoE "^COPY .*[a-z0-9./-]+\.sh /usr/local/bin/[a-z0-9-]+$" \
      --include="Dockerfile*" "$ROOT" | sed 's|.*/||'
    grep -rhoE "cat > /usr/local/bin/[a-z0-9-]+" --include="Dockerfile*" "$ROOT" \
      | sed 's|.*/||'
  } | grep -vx ci-prebuilds | sort -u
)
listed_commands=$(
  sed -n '/^ci_prebuilds_commands="/,/"$/p' "$DISPATCHER" \
    | sed -e 's/^ci_prebuilds_commands="//' -e 's/"$//' | sort -u
)
check "the list covers every command a Dockerfile installs" \
  "" \
  "$(comm -23 <(echo "$installed_commands") <(echo "$listed_commands") | tr '\n' ' ' \
     | sed 's/ *$//')"
check "the list carries no command no Dockerfile installs" \
  "" \
  "$(comm -13 <(echo "$installed_commands") <(echo "$listed_commands") | tr '\n' ' ' \
     | sed 's/ *$//')"

if (( failures > 0 )); then
  echo "$failures row(s) failed"
  exit 1
fi
echo "all rows passed"
