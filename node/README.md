# node layer — `{ubuntu,alpine}-{dood,dind}-node`

Adds **Node.js + npm** (slim — no compiler) on top of a [`-dood`](../dood/README.md) /
[`-dind`](../dind/README.md) base.

## Usage

Published as `jclaveau/<os>-<mode>-node` on Docker Hub — four variants:
`jclaveau/ubuntu-dood-node`, `…-ubuntu-dind-node`, `…-alpine-dood-node`, `…-alpine-dind-node`.
Tags: `:latest` and version-pinned `:<os>-<node-minor>`, e.g.
`jclaveau/ubuntu-dood-node:ubuntu24.04-node22.12`. Append `-sudoer` to the image name for the
non-hardened flavor.

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    container: jclaveau/ubuntu-dood-node:latest
    steps:
      - uses: actions/checkout@v4
      - run: node -v && npm ci
      - run: npm test
```

For `pnpm` use [`-pnpm`](../pnpm/README.md); for native-addon builds use
[`-pnpm-gyp`](../pnpm-gyp/README.md).

## Keeping `actions/setup-node`

The installed node is registered in the runner tool-cache layout
(`/opt/hostedtoolcache/node/<version>/<arch>`, symlinks to the installed node — no second node in
the image), which is the only place `actions/setup-node` looks before it downloads one. Ask for a
range, as `tc.find` only semver-matches a non-explicit spec and the installed minor floats with
the image's node:

```yaml
      - uses: actions/setup-node@v4
        with:
          node-version: 24.x   # a range: the installed minor floats, so an exact version misses
```

Miss the lookup and `setup-node` installs the `actions/node-versions` build, which is glibc-only:
on Ubuntu a redundant ~56 MiB download per job, on Alpine a node that cannot run — and the step
itself still exits 0, so the failure surfaces one step later as
`cannot execute: required file not found`.

**The lookup hits where the tool cache is the image's own**: `act` with the image as the runner
(`-P ubuntu-latest=<image>`, asserted by `tests/act/smoke-node-setup-node.yml`), a plain
`docker run`, or a self-hosted runner whose process lives in the image.

**It cannot hit in a GitHub Actions container job.** GitHub injects its own `RUNNER_TOOL_CACHE`
([`gha-tools`](../ubuntu-gha-tools/README.md#what-it-implies)) — the *host* runner's cache,
bind-mounted on `/__t` — and overwrites every `RUNNER_*` the workflow sets, per step. So an
Alpine container job still resolves the host's glibc node, and no image-side registration can
change that; registering from a job step would instead write container paths into the host cache
every later job on that runner would read.

`register-node-in-tool-cache` stays on the image, so a job that upgrades node in place can
re-register it — on a `-sudoer` tag, since replacing node needs root and the published tags are
hardened without `sudo`.

## Alpine: the runner's node for the first JS action

Every JS action of a GHA `container:` job is run by the *runner's* node, not the image's: the
runner bind-mounts its own externals read-only on `/__e` and execs
`/__e/node<major>_alpine/bin/node` there. On a fresh VM nothing has read that 126 MiB musl binary
yet — the runner itself ran its glibc one — so the job's first JS action demand-pages all of it off
the host disk, before the action's own first line.

The alpine node layer shadows that path with its own node: a symlink baked at
`$RUNNER_EXTERNALS_NODE_DIR/bin/node`, carried into the job by a `VOLUME` on that directory, which
docker seeds from the image at `docker create` and keeps mounted under the runner's read-only
`/__e`. The node behind it is in the page cache that pulled the image, so the read is gone:
**3.341 → 0.249 s** to the first JS action's start, 10 jobs an arm.

What it means for a consumer job:

- **The actions run on this image's node**, whatever major they declare. GitHub already forces
  node20 actions onto node24 on its own runners, so this is the same substitution one layer down.
- **One anonymous volume per job container**, which outlives it: the runner removes the container
  with `docker rm --force`, no `-v`. Nothing to collect on a GitHub-hosted runner — the VM goes
  with the job — and one stale volume a job on a persistent one, each holding that symlink and
  nothing else; `docker volume prune` sweeps them.
- `$RUNNER_EXTERNALS_NODE_DIR` names the shadowed directory (`/__e/node24_alpine`), so a job can
  assert the shadow rather than re-derive the major.
- **Every layer above has to carry it.** The `VOLUME` is declared on the node layer, but what a
  consumer pins is a layer above (`-pnpm`, `-pnpm-gyp`, `-playwright`). A layer that writes into
  that path, or flattens the image config, loses the mount with every other check still green, so
  `test-pnpm-usage`, `test-pnpm-gyp-usage` and `test-playwright-usage` each read their own
  `/proc/self/mounts` on the alpine legs. The hardened variants have no usage job, so they are
  covered by inheritance only — `harden/` is a `FROM ${BASE_IMAGE}` plus one `rm`.
- **It holds only while the runner keeps resolving that major.** A runner that forces another one
  execs its own node again and the read comes back, silently; `test-node-usage` in
  `test-and-publish.yml` fails on exactly that, by asserting a real JS action ran on the image's
  node. The fix is a one-line `RUNNER_EXTERNALS_NODE_DIR` bump in `node/Dockerfile.alpine`.

## What it adds
- **Node.js + npm** — on Ubuntu from NodeSource (the major comes from the `NODE_VERSION` build-arg); on
  Alpine nodejs.org's musl build of exactly `NODE_VERSION`, from
  [unofficial-builds](https://unofficial-builds.nodejs.org/), in `/usr/local` (#351). Not Alpine's
  `nodejs` package: that one is built without node's code cache and against 10 system libraries,
  and paid for it on every start (`node -e 0` 82 vs 52 ms CPU, #350).
- **Alpine: a pinned checksum per node version** — unofficial-builds signs nothing, so the sha256
  the build checks comes from `node-musl-sha256.txt`, not from the host serving the tarball. A
  version with no line fails the build; `scripts/pin-node-musl-sha.sh <version>` adds it (it
  refuses unless the host's SHASUMS256.txt and the downloaded tarball agree).
- **Alpine: mimalloc-insecure preloaded container-wide** (`LD_PRELOAD`), as in the browser
  images — musl's malloc maps and unmaps every large buffer; Buffer.alloc churn 7747 → 2877 ms CPU
  (ubuntu 3234). Every process here inherits it.
- **That node, registered in the tool cache** — so `actions/setup-node` resolves it instead of
  downloading another one (see [Keeping `actions/setup-node`](#keeping-actionssetup-node)).
- **Alpine: the runner's externals node shadowed by this one** — so the job's first JS action
  does not demand-page the host's musl node (see [Alpine: the runner's node for the first JS
  action](#alpine-the-runners-node-for-the-first-js-action)).
- **A manifest of what it prebuilt**, and the script that asserts the job still runs it, so a
  step that downloads its own node or pnpm gets named rather than silently paid for twice (see
  [The prebuilt-tool manifest](#the-prebuilt-tool-manifest)).
- **Alpine: `fasten-js-actions`**, for a consumer's first step to page in the
  runner's own musl node before the job's first JS action reads it cold (see
  [Warming the runner's Node](#warming-the-runners-node-when-it-outruns-the-image)).
- **`ci-prebuilds <command>`**, the one entry point for those tools, so a consumer's step
  names this repo instead of a bare binary (see [One entry point](#one-entry-point)).

## What it implies
- Built for **both modes and both OSes**: `ubuntu-dood-node`, `alpine-dind-node`, etc.
- The installed Node **minor floats** on Ubuntu (NodeSource serves the latest in that line); Alpine
  installs exactly `NODE_VERSION`. The version-pinned tag (`…-nodeXX.YY`) reflects what's actually
  installed.
- **`node-perf-gate`** (in `test-and-publish.yml`) times `bench/node-perf-kernel.cjs` on the alpine
  node against the ubuntu node, `node:<version>-bookworm-slim` and the alpine node it replaces, on
  one runner. Report-only until its margins are sized.
- **Alpine images declare a volume on `/__e/node24_alpine`** — one anonymous volume per
  container, and the directory shows up on a plain `docker run` of the image too.
- **No node-gyp toolchain here** — inherits the [`gha-tools` compiler omission](../ubuntu-gha-tools/README.md#whats-deliberately-omitted-and-why).
  For `npm`/`pnpm install` runs that compile native modules, use the
  [`-gyp` variant](../pnpm-gyp/README.md) (`{os}-{mode}-pnpm-gyp`).

## One entry point

Every tool these images install lands in `/usr/local/bin` under its own name, which says
nothing about where it came from. `ci-prebuilds` is the way a consumer calls them:

```console
$ ci-prebuilds fasten-js-actions          # execs the flat name, argv and all
$ ci-prebuilds commands                   # what THIS tag ships, and from where
assert-prebuilt-tools-in-use	/usr/local/bin/assert-prebuilt-tools-in-use
fasten-js-actions	/usr/local/bin/fasten-js-actions
record-image-tool	/usr/local/bin/record-image-tool
register-node-in-tool-cache	/usr/local/bin/register-node-in-tool-cache
start-dockerd	/usr/local/bin/start-dockerd
```

The flat names stay on PATH: `prepare@v0` calls them directly on every tag it supports, so
dropping them would need a new major of the action. The dispatcher ships from the node layer,
on both OS flavors, so `command -v ci-prebuilds` answers one question — "is this a
ci-prebuilds image at all" — and that is the guard a consumer's step writes.

Everything past that guard is loud. A command this repo does not have, and a command the tag
does not carry, are both refused with exit 2 rather than skipped:

```console
$ ci-prebuilds fasten-prepare
ci-prebuilds: unknown command "fasten-prepare". This image ships: …

$ ci-prebuilds fasten-js-actions          # on an ubuntu tag, which never ships it
ci-prebuilds: fasten-js-actions is not in this image, which ships: …
```

A pin older than the command a job calls is the job's bug, not an absence — the absence case is
the image not being one of these at all, and `command -v` already covered it.

Rows: `tests/scripts/test-ci-prebuilds-bin.sh` (shimmed commands, run by
`tests-ci-prebuilds-bin.yml`), whose last two assert that the dispatcher's command list and the
tools the Dockerfiles install are the same set; in a real container job, the `test-node-usage`
job of `test-and-publish.yml`.

## The prebuilt-tool manifest

`/etc/ci-prebuilds/prebuilt-tools.tsv` names every tool this image and the layers above it
installed, one row written at build time by `record-image-tool`:

```
node	/usr/local/bin/node	24.22.1	121409536	1762387200
pnpm	/usr/local/bin/pnpm	12.16.1	2143	1762387213
```

Name, resolved path, version, size, mtime. Size and mtime because both survive the layer tar
into every container run — unlike the inode, which overlayfs renumbers — so a step that
overwrites the baked binary with the same version is caught too. The version comes from
running the tool, not from the build ARG: the row describes the file that ended up in the
image.

`assert-prebuilt-tools-in-use` reads it back and reports every row whose name no longer
resolves to that file:

```console
$ assert-prebuilt-tools-in-use --severity warning
  node  /usr/local/bin/node                           24.22.1  image
  pnpm  /__w/_temp/setup-pnpm/node_modules/.bin/pnpm   12.17.0  REPLACED
2 prebuilt tools checked, 1 replaced — severity=warning, not failing the job
```

`--severity error` (its default, a hand-run call being a gate) exits 1 on a finding;
`warning` exits 0. A missing or malformed manifest, an unknown flag and a bad severity value
exit 1 in both modes. `--write-snapshot <file>` records what each tool resolves to now, and
passing it back as `--snapshot <file>` lets the report distinguish a tool replaced *during*
the job from one already shadowed when it started.

Consumers do not call either script: `.github/actions/prepare` snapshots in its main step and
reports in a post step that runs even on a failed job
([the consumer view](../README.md#prebuilt-tools-stay-the-ones-you-run)). The layers above
this one add only their own `record-image-tool <tool>` call — `node/` is a single build
context for both OS flavors, so both scripts exist once.

## Warming the runner's Node when it outruns the image

The alpine images already shadow `$RUNNER_EXTERNALS_NODE_DIR` with their own node
([above](#alpine-the-runners-node-for-the-first-js-action)), so a job whose actions resolve the
baked major pays nothing and needs no step: 3.341 → 0.249 s to the first JS action.

**The shadow covers one major.** A runner that resolves another one — `node26_alpine` after a
runner bump, while the image still pins `node24_alpine` — launches the action with the *host's*
musl node from `/__e`, a read-only bind of `actions-runner/cached/<ver>/externals`, and that
126 MiB binary is demand-paged off the host disk on first touch: **2.89 s** before the action's own
code runs. An Ubuntu job pays **0.14 s** for the same step — the runner process itself already
exec'd its glibc node this VM boot, so those pages are warm.

That window closes with the one-line `RUNNER_EXTERNALS_NODE_DIR` bump in `node/Dockerfile.alpine`,
and `test-node-usage` is the job that reds until someone makes it. Until the rebuilt tag is
published, reading the head of the file in the background, from a shell step placed before the
first action, hands that read to the page cache instead. Only the first pages matter: 24 MiB buys
as much as the whole 126 MiB — measured on a pre-`VOLUME` tag, where every alpine job paid the
cold read (the Planner's e2e jobs, 6.260 → 3.442 s a job).

```yaml
    steps:
      # First, before any `uses:`: a JS action is what pays the cold read. A no-op while the
      # image's own major is the one the runner resolves, which is the normal case.
      - run: '! command -v fasten-js-actions >/dev/null || ci-prebuilds fasten-js-actions'
      - uses: actions/checkout@v7
```

`ci-prebuilds fasten-js-actions` rather than the bare binary, so the line says where the tool
comes from (see [One entry point](#one-entry-point)); the flat name stays on PATH
either way. The guard names `fasten-js-actions`, not `ci-prebuilds`: ubuntu ships the dispatcher
without the tool, and the dispatcher refuses a tool it does not carry with exit 2, so a guard on
the dispatcher would red every ubuntu job. A warm is never worth failing a job over. The
negated guard, rather than `|| true`: a job on another image stays silent, while a tool that
is there and breaks still fails the step.

```console
$ fasten-js-actions            # on an image whose major the runner resolves
/__e/node24_alpine/bin/node is a symlink, so the image already shadows it: nothing to page in

$ fasten-js-actions            # on a runner that moved to node26 before the rebuild
/__e/node24_alpine/bin/node is a symlink, so the image already shadows it: nothing to page in
warming 24 MiB of /__e/node26_alpine/bin/node in the background (pid 42)
```

It returns at once — the read runs on in the background, so the step costs nothing and the pages
land while the action is still being set up. `fasten-js-actions [dir] [MiB]` overrides the
externals dir (default `/__e`) and the prefetch size (default `24`); an empty or relative dir, and a
size that is not a whole number above 0, are refused. Every `node*_alpine` dir the host ships gets
its own read, since the runner picks the dir from the action's `runs:` major.

**It has to be a step, not something the image starts.** The runner creates a job container with
`--entrypoint "tail" … "-f" "/dev/null"`, so the image's own ENTRYPOINT never runs; and the cache to
warm is the *host's*, which no image layer can reach. A separate warm-up job buys nothing either —
each job gets a fresh VM, and the page cache dies with it.

**Ubuntu images do not ship it**: there, the runner's node is already warm, and the script would
report nothing to do. `ACTIONS_RUNNER_HOOK_JOB_STARTED` would do this host-side without a step, but
only on a self-hosted runner.

Rows: `tests/scripts/test-fasten-js-actions.sh` (shimmed `dd`, run by
`tests-fasten-js-actions.yml`); in a real container job, the `test-node-usage` job of
`test-and-publish.yml` — once against `/__e`, where the image's shadow is all there is to
find, and once against a node it does not shadow, which is the only place the real `dd` runs.
