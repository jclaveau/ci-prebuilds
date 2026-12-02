#!/bin/sh
# `ci-prebuilds <command> [args]`: the one entry point for the tools these images install
# under /usr/local/bin, so a consumer's step says where its tool comes from
#
#     - run: '! command -v ci-prebuilds >/dev/null || ci-prebuilds fasten-js-actions'
#
# instead of naming a bare binary no reader can trace back to a repo. It execs the flat
# name, which stays on PATH: `prepare@v0` calls those directly across every tag it
# supports, so dropping them would need a new major of the action.
#
# A tag ships the subset of commands its layers add — `fasten-js-actions` is alpine-only,
# `start-dockerd` comes with dind — so the list is filtered by PATH before anything is
# printed or run, and a command this repo does not have is refused rather than exec'd.
#
# The guard a consumer writes is `command -v ci-prebuilds`, which answers "is this a
# ci-prebuilds image at all": absence is silent, since the job may run on another image or
# on the host VM. Everything past that guard is loud, this script's own refusals included:
# a pinned tag older than the command a job calls is the job's bug, not an absence.
set -eu

# Every command this repo installs under /usr/local/bin, flavor-independent.
# tests/scripts/test-ci-prebuilds-bin.sh fails when a Dockerfile installs one missing here.
ci_prebuilds_commands="assert-prebuilt-tools-in-use
fasten-js-actions
link-node-into-runner-externals
nss-wrapper-setup
record-image-tool
register-node-in-tool-cache
share-dir-with-runner-group
start-dockerd"

shipped_commands() {
  for candidate_command in $ci_prebuilds_commands; do
    if command -v "$candidate_command" >/dev/null; then echo "$candidate_command"; fi
  done
}

shipped_list() {
  shipped_commands | awk '{ printf "%s%s", separator, $0; separator = ", " } END { print "" }'
}

if [ "$#" -eq 0 ]; then
  echo "ci-prebuilds: needs a command. This image ships: $(shipped_list)" >&2
  exit 2
fi

requested_command=$1
shift

case $requested_command in
  help | -h | --help)
    echo "usage: ci-prebuilds <command> [args]"
    echo "       ci-prebuilds commands   # what this image ships, and from where"
    exit 0
    ;;
  commands)
    [ "$#" -eq 0 ] \
      || { echo "ci-prebuilds: commands takes no arguments, got: $*" >&2; exit 2; }
    shipped_commands | while IFS= read -r shipped_command; do
      printf '%s\t%s\n' "$shipped_command" "$(command -v "$shipped_command")"
    done
    exit 0
    ;;
esac

# Newlines around both sides so a prefix never matches a longer command.
case "
$ci_prebuilds_commands
" in
  *"
$requested_command
"*) ;;
  *)
    echo "ci-prebuilds: unknown command \"$requested_command\"." \
         "This image ships: $(shipped_list)" >&2
    exit 2
    ;;
esac

command -v "$requested_command" >/dev/null || {
  echo "ci-prebuilds: $requested_command is not in this image," \
       "which ships: $(shipped_list)" >&2
  exit 2
}

exec "$requested_command" "$@"
