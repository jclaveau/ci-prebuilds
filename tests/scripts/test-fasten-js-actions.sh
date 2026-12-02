#!/usr/bin/env bash
# Rows for node/fasten-js-actions.sh: which files it pages in, which it leaves
# alone, what it refuses, and that the read it starts does NOT block the step.
#
# `dd` is a shim on a scratch PATH that records its argv and then sleeps, so a row can
# assert both the call it made and that the script returned while that call was still
# running. No /__e, no real node, no I/O beyond the scratch dir.
#
# The runtime half — the script really shipping in the image, against the host's own
# /__e — is `test-node-usage` in .github/workflows/test-and-publish.yml.

set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WARM="$HERE/../../node/fasten-js-actions.sh"
[[ -f "$WARM" ]] || { echo "FAIL: $WARM not found" >&2; exit 1; }

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/bin"
export PATH="$WORK/bin:$PATH"
export CALLS="$WORK/calls"

# Records argv first, then sleeps: a row reads the call immediately, and the sleep is still
# running when the script exits, which is what makes the elapsed-time row meaningful.
cat > "$WORK/bin/dd" <<'SHIM'
#!/bin/sh
echo "dd $*" >> "$CALLS"
sleep 3
SHIM
chmod 755 "$WORK/bin/dd"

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

# The script returns while its reads are still starting, so a row that asserts the calls
# waits for them by count rather than by sleeping a guessed delay.
wait_for_calls() {
  local expected_lines=$1 waited_ms=0
  while (( $(wc -l < "$CALLS") < expected_lines )) && (( waited_ms < 5000 )); do
    sleep 0.05
    waited_ms=$((waited_ms + 50))
  done
}

externals_with_node() {
  local root=$1 major=$2
  mkdir -p "$root/node${major}_alpine/bin"
  head -c 1048576 /dev/zero > "$root/node${major}_alpine/bin/node"
}

# --- one host node: warmed in the background, and the step is not held for it ---------------
: > "$CALLS"
root="$WORK/one"
externals_with_node "$root" 24
started_ns=$(date +%s%N)
output=$(bash "$WARM" "$root" 8)
elapsed_ms=$(( ($(date +%s%N) - started_ns) / 1000000 ))
wait_for_calls 1
check "one node: reports the background warm" \
  "warming 8 MiB of $root/node24_alpine/bin/node in the background" \
  "${output% (pid *)}"
check "one node: dd reads the head of that file" \
  "dd if=$root/node24_alpine/bin/node of=/dev/null bs=1M count=8" \
  "$(cat "$CALLS")"
if (( elapsed_ms < 1500 )); then
  echo "ok   one node: returned in ${elapsed_ms} ms while the 3 s read was still running"
else
  echo "FAIL one node: took ${elapsed_ms} ms, so the read blocked the step"
  failures=$((failures + 1))
fi

# --- every major the host ships gets its own read -------------------------------------------
: > "$CALLS"
root="$WORK/two"
externals_with_node "$root" 24
externals_with_node "$root" 26
bash "$WARM" "$root" 1 >/dev/null
wait_for_calls 2
check "two majors: one read each" \
  "dd if=$root/node24_alpine/bin/node of=/dev/null bs=1M count=1
dd if=$root/node26_alpine/bin/node of=/dev/null bs=1M count=1" \
  "$(sort "$CALLS")"

# --- the image's own shadow (VOLUME) is a symlink: nothing to page in -----------------------
: > "$CALLS"
root="$WORK/shadowed"
mkdir -p "$root/node24_alpine/bin"
ln -s /usr/local/bin/node "$root/node24_alpine/bin/node"
check "shadowed: names the symlink and warms nothing" \
  "$root/node24_alpine/bin/node is a symlink, so the image already shadows it: nothing to page in
no runner node under $root/node*_alpine/bin/node: nothing to warm" \
  "$(bash "$WARM" "$root" 8)"
check "shadowed: dd never ran" "" "$(cat "$CALLS")"

# --- no externals at all (a non-container job, or act): says so, exits 0 --------------------
: > "$CALLS"
root="$WORK/empty"
mkdir -p "$root"
check "no externals: names the dir it found nothing under" \
  "no runner node under $root/node*_alpine/bin/node: nothing to warm" \
  "$(bash "$WARM" "$root" 8)"
check "no externals: dd never ran" "" "$(cat "$CALLS")"

# --- refusals -------------------------------------------------------------------------------
check "relative dir: refused by the whole message" \
  "the externals dir to warm must be absolute, got 'relative/externals'" \
  "$(bash "$WARM" relative/externals 8 2>&1 >/dev/null || true)"
check "relative dir: exit 1" "1" "$(bash "$WARM" relative/externals 8 >/dev/null 2>&1; echo $?)"

check "empty dir: refused by the whole message" \
  "the externals dir to warm is empty; pass an absolute path such as /__e" \
  "$(bash "$WARM" '' 8 2>&1 >/dev/null || true)"
check "empty dir: exit 1" "1" "$(bash "$WARM" '' 8 >/dev/null 2>&1; echo $?)"

check "non-numeric size: refused by the whole message" \
  "the prefetch size must be a whole number of MiB above 0, got 'abc'" \
  "$(bash "$WARM" "$WORK/empty" abc 2>&1 >/dev/null || true)"
check "non-numeric size: exit 1" "1" "$(bash "$WARM" "$WORK/empty" abc >/dev/null 2>&1; echo $?)"

check "zero size: refused by the whole message" \
  "the prefetch size must be a whole number of MiB above 0, got '0'" \
  "$(bash "$WARM" "$WORK/empty" 0 2>&1 >/dev/null || true)"
check "zero size: exit 1" "1" "$(bash "$WARM" "$WORK/empty" 0 >/dev/null 2>&1; echo $?)"

# --- the step the docs tell a consumer to copy cannot fail a job without the tool -----------
# A step's script runs under `sh -e`, where `command -v x && x` exits 127 when x is absent —
# the very case the guard is there for: a job on an image that is not one of these, or on the
# host VM. Every documented copy runs here, first with nothing on PATH, then on a PATH where the
# dispatcher routes to the tool. The copies are one-liner `- run:` steps in YAML, so the quotes
# that form carries come off before the run.
check "neither name is on this box, so the rows below are not vacuous" \
  "" "$(command -v ci-prebuilds || command -v fasten-js-actions || true)"
documented_steps=$(sed -n "s/^ *#\\? *-\\? *run: '\\?\\(.*fasten-js-actions[^']*\\)'\\?\$/\\1/p" \
  "$HERE/../../node/README.md" "$WARM" "$HERE/../../node/ci-prebuilds.sh")
check "documented steps: the README's copy, this script's own, and the dispatcher's" \
  "3" "$(printf '%s\n' "$documented_steps" | wc -l | tr -d ' ')"
mkdir -p "$WORK/present"
printf '#!/bin/sh\necho warmed\n' > "$WORK/present/fasten-js-actions"
cp "$HERE/../../node/ci-prebuilds.sh" "$WORK/present/ci-prebuilds"
chmod 755 "$WORK/present/fasten-js-actions" "$WORK/present/ci-prebuilds"
while IFS= read -r documented_step; do
  check "documented step exits 0 without the tool: $documented_step" \
    "0" "$(cd "$WORK" && PATH=/usr/bin:/bin sh -e -c "$documented_step" >/dev/null 2>&1; \
           echo $?)"
  check "documented step warms where the tool is there: $documented_step" \
    "warmed" "$(PATH="$WORK/present:/usr/bin:/bin" sh -e -c "$documented_step" 2>&1)"
done <<< "$documented_steps"

# --- the default dir is the runner's externals bind -----------------------------------------
# Only readable as a row off a runner: inside an Alpine container job /__e holds a real node,
# and the row would be asserting the warm instead of the default.
: > "$CALLS"
if [[ -d /__e ]]; then
  echo "skip /__e exists on this box, so the default-dir row cannot assert an empty one"
else
  check "no arguments: looks under /__e" \
    "no runner node under /__e/node*_alpine/bin/node: nothing to warm" \
    "$(bash "$WARM")"
fi

if (( failures > 0 )); then
  echo "$failures row(s) failed"
  exit 1
fi
echo "all rows passed"
