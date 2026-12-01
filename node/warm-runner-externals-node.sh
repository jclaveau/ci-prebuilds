#!/bin/sh
# Every alpine image shadows the externals node for the ONE major it bakes, through a
# `VOLUME $RUNNER_EXTERNALS_NODE_DIR` (node/README.md), so a job whose actions resolve that major
# reads a local file and has nothing to warm. What is left is the window where a runner resolves
# ANOTHER major — node26_alpine after a runner bump, while the image still pins node24_alpine:
# its first JS action demand-pages the HOST's own musl node off /__e, a read-only bind of the
# host's externals dir, 2.89 s cold, against 0.14 s for the glibc node an Ubuntu job gets (the
# runner itself already exec'd that one this VM boot). The window closes when the image is
# rebuilt with the ARG bumped; until that tag is published, reading the head of the file in the
# BACKGROUND lets the action's own read hit a warm page cache instead. 24 MiB is as good as the
# whole 126 MiB, measured on a pre-VOLUME tag where every alpine job paid the cold read
# (Planner #830: 6.260 -> 3.442 s a job).
#
# Why a `run:` step's tool and not something the image starts on its own: a container job's
# ENTRYPOINT never runs — the runner creates the container with `--entrypoint tail ... -f
# /dev/null` — so no image-side hook fires. Call it as the FIRST step of the job, before any
# `uses:`, because a JS action pays the very read this hides:
#
#     - name: Warm the runner's Node for the first JS action
#       run: if command -v warm-runner-externals-node >/dev/null; then warm-runner-externals-node; fi
#
# Alpine only, which is why it ships from node/Dockerfile.alpine alone: on Ubuntu the runner's
# node is already in the page cache, so there is nothing to warm.
#
# The node*_alpine glob is deliberate: the runner picks the dir from the action's own `runs:`
# major (node24_alpine today, node26_alpine after a runner bump), and warming whichever majors
# the host ships costs one background read each.
set -eu

# `${1-...}`, not `${1:-...}`: an argument that is present but empty is a mistake to
# name, not a reason to fall back to the default.
externals_dir=${1-/__e}
prefetch_mib=${2-24}

case "$externals_dir" in
  '')
    echo "the externals dir to warm is empty; pass an absolute path such as /__e" >&2
    exit 1
    ;;
  /*) ;;
  *)
    echo "the externals dir to warm must be absolute, got '$externals_dir'" >&2
    exit 1
    ;;
esac

case "$prefetch_mib" in
  ''|*[!0-9]*)
    echo "the prefetch size must be a whole number of MiB above 0, got '$prefetch_mib'" >&2
    exit 1
    ;;
esac
[ "$prefetch_mib" -gt 0 ] || {
  echo "the prefetch size must be a whole number of MiB above 0, got '$prefetch_mib'" >&2
  exit 1
}

warmed_count=0
for node_binary in "$externals_dir"/node*_alpine/bin/node; do
  # A symlink here is the image's own shadow of the runner's node, from a
  # `VOLUME /__e/node<major>_alpine`: the target is a local file the container already reads
  # warm, so paging it in buys nothing.
  if [ -L "$node_binary" ]; then
    echo "$node_binary is a symlink, so the image already shadows it: nothing to page in"
    continue
  fi
  # An unexpanded glob lands here too, carrying its '*': not a regular file, so it drops out.
  [ -f "$node_binary" ] || continue

  nohup dd "if=$node_binary" of=/dev/null bs=1M count="$prefetch_mib" >/dev/null 2>&1 &
  echo "warming ${prefetch_mib} MiB of $node_binary in the background (pid $!)"
  warmed_count=$((warmed_count + 1))
done

[ "$warmed_count" -gt 0 ] \
  || echo "no runner node under $externals_dir/node*_alpine/bin/node: nothing to warm"
