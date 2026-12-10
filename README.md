# CI-Prebuilds

[![Test and Publish](https://github.com/jclaveau/ci-prebuilds/actions/workflows/test-and-publish.yml/badge.svg)](https://github.com/jclaveau/ci-prebuilds/actions/workflows/test-and-publish.yml)

Speed up [GitHub Actions](https://docs.github.com/en/actions/get-started/quickstart) and [Act](https://nektosact.com) by removing the dep-install steps from your workflows

## Goals
- [x] Speed up CI (Even more relevant at the Agentic era)
- [x] Provide an environment similar to the default `ubuntu-latest` (`docker compose`, `shell aliases`, ...)
- [x] Debugable / Fast using `dind` or `dood`
- [x] Fast and light using the `Alpine` versions
- [x] Easy to extend / Request a specific version
- [x] Easy to revert / Small footprint in the CI workflows

## Quickstart

Pull from Docker Hub (`docker.io/jclaveau/<image>`) or GHCR (`ghcr.io/jclaveau/<image>`, same
tags; no Docker Hub rate limit on GitHub-hosted runners) — drop one into your workflow as the job
`container:`:

```yaml
# Example for acceptance tests
jobs:
  e2e-front:
    runs-on: ubuntu-latest
    container: jclaveau/ubuntu-dood-playwright-gyp:latest
    steps:
      - uses: actions/checkout@v4
      - uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0  # DOCKER_MODE/HOST_ADDRESS defaults, start-dockerd under dind, prebuilt-tool report
      - run: pnpm install --frozen-lockfile
      - run: docker compose up -d --wait  # no docker mcr.microsoft.com/playwright
      - run: pnpm exec playwright test    # no `playwright install --with-deps` required
  e2e-back:
    runs-on: ubuntu-latest
    container: jclaveau/ubuntu-dood-pnpm-gyp:latest
    steps:
      - uses: actions/checkout@v4
      - uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0
      - run: pnpm install --frozen-lockfile
      - run: docker compose up -d --wait
      - run: pnpm exec vitest
```


## Images

Images are layered — each builds on the previous — and every layer above the base ships in two
**flavors**, `-dood` and `-dind`:

```
ubuntu-gha-tools            GitHub ubuntu-latest mimic (users, env, OS tools; slim — no compiler)
  └─ docker  (internal)     + Docker Engine & Compose
       ├─ dood              shares the host daemon (mounted socket)
       └─ dind              boots its own inner daemon
            then:  node ─┬─ pnpm ─────── playwright          (slim; each in both -dood and -dind)
                         └─ pnpm-gyp ─── playwright-gyp       (+ node-gyp toolchain, for native addons)
```

Image names follow `<os>-<mode>[-<layer>][-sudoer]`. Pick one of each axis:

| Axis | Options | Default if unsure |
| --- | --- | --- |
| **OS** | `ubuntu` · `alpine` | `ubuntu` |
| **Mode** | `dood` (faster) · `dind` (isolated) | `dind` |
| **Layer** | none · `-node` · `-pnpm` · `-pnpm-gyp` · `-playwright` · `-playwright-gyp` | your needs |
| **Flavor** | default (no runtime sudo) · `-sudoer` | hardened |

- **`dood` and published ports:** a `dood` job container is a sibling of the containers it starts,
  so a port that `docker compose` publishes is on the runner host, not on the job container's
  `localhost`, and GitHub Actions rejects `--network` in `container.options`. Reach them through
  `$HOST_ADDRESS` (baked per mode), or use `dind`, where published ports land on the job
  container's `localhost`. Job-level `services:` are reached by service name in both modes.
- **`-gyp` or slim:** pick `-gyp` only when a dependency has no prebuilt binary for your libc and
  Node ABI and must compile on install. Many native addons ship musl and glibc prebuilds,
  so slim is often enough; `-gyp` adds about 100 MB to the compressed pull.
- Playwright on Alpine carries **all three browsers** — chromium, firefox and webkit, built from source against musl rather than taken from the system packages.

| Image | What it adds | Docs |
| --- | --- | --- |
| `ubuntu-gha-tools` | GitHub `ubuntu-latest` mimic (users, env, OS tools; no compiler) | [README](ubuntu-gha-tools/README.md) |
| `ubuntu-dood` / `ubuntu-dind` | + Docker Engine & Compose | [dood](dood/README.md) · [dind](dind/README.md) |
| `…-node` | + Node, npm (slim — no compiler) | [README](node/README.md) |
| `…-pnpm` | + pnpm | [README](pnpm/README.md) |
| `…-pnpm-gyp` | + node-gyp toolchain (for native addons) | [README](pnpm-gyp/README.md) |
| `…-playwright` | + Playwright | [README](playwright/README.md) |
| `…-playwright-gyp` | + Playwright on the `-gyp` base | [README](pnpm-gyp/README.md) |

(The `docker` layer is an internal, unpublished base — see [docker/README.md](docker/README.md).)


### Tags
Every combination is published with a `:latest` tag, a version-pinned tag
`<os><version>[-node<x.y>][-pnpm<x.y>][-pw<x.y>][-gyp][-sudoer]`, and — for the images whose tag
carries node — the [majors-only pin](#the-majors-only-pin-when-you-must-hold-a-major), that tag
with node and pnpm cut to `<x>`. The versions move with every release, so the table shows the
shape, not a promise. Examples as of 2026-10-12:

| Image | Version-pinned tag example |
| --- | --- |
| `jclaveau/ubuntu-gha-tools` · `jclaveau/ubuntu-dood` · `jclaveau/ubuntu-dind` | `:ubuntu26.04` |
| `jclaveau/ubuntu-dood-node` | `:ubuntu26.04-node24.21` |
| `jclaveau/ubuntu-dood-pnpm` | `:ubuntu26.04-node24.21-pnpm12.11` |
| `jclaveau/ubuntu-dood-playwright` | `:ubuntu26.04-node24.21-pnpm12.11-pw1.62` |
| `jclaveau/ubuntu-dood-playwright-gyp` | `:ubuntu26.04-node24.21-pnpm12.11-pw1.62-gyp` |
| `jclaveau/alpine-dood-playwright` | `:alpine3.24-node24.18-pnpm12.11-pw1.62` |

To see what `:latest` is right now, read the image's tags on Docker Hub
(`https://hub.docker.com/r/jclaveau/<image>/tags`: the pinned tag pushed with `:latest` shares
its digest) or ask the image itself:

```sh
docker run --rm jclaveau/alpine-dood-playwright:latest playwright --version
```

#### Playwright version must match exactly
Playwright finds its browsers by revision, so your `@playwright/test` must be the same version as
the image's `playwright` (`pw1.62` = 1.62.x); otherwise it fails with `Executable doesn't exist`.
Older Playwright versions are **not** rebuilt on the current Node/pnpm chain. To get one, file a
[build request](https://github.com/jclaveau/ci-prebuilds/issues/new?template=build-request.yml)
with the Node, pnpm and Playwright versions you need:

- **Ubuntu**: any Playwright version; the build installs that version's own browsers.
- **Alpine**: only Playwright versions whose musl browsers were built here. The request derives
  the chromium revision from the requested version, but firefox and webkit stay at the current
  revisions, so pin to the current `pw` minor on Alpine if you need all three browsers.

> `ghcr.io/jclaveau/…:sha-<commit>`, `:edge` and `:buildcache` tags also exist but are **build
> intermediates** — the consumer contract is `:latest`, the version-pinned tags above and the
> majors-only pin below, on either registry.

#### A version-pinned tag stops moving once its minors do

`promote` composes the pinned tag from the minors the release resolved, so when one of them moves,
the old tag string is never written again: it keeps the build it had that day, and no later fix
reaches it. `:latest` moves, and so do the majors-only pin and the OS-only pin below.

What that costs: the `docker` layer joins a group per docker gid a hosted runner ships, and gid
`111` was added to that floor on 2026-11-21. A job pinning
`ubuntu-dood-pnpm-gyp:ubuntu26.04-node24.22-pnpm12.16-gyp`, last published on 2026-11-05, still
breaks on a gid-`111` host. `prepare` warns

```
::warning::/var/run/docker.sock has gid 111, which this image bakes no group for, and `sudo -n
groupadd` failed (…): every docker call in this job will read "permission denied"
```

and returns, so what fails is the first step that touches docker. That build predates both the
floor and the narrow `groupadd`/`usermod` sudo grant the runtime join needs, which `dood` has
carried under its own `sudoers.d` name — surviving the hardened flavor's strip — only since
2026-11-21. Take `-sudoer`, or move to `:latest`, or, when your major is no longer the primary
one, ask for an on-demand build of it: that build pushes the majors-only pin below, which then
carries this fix, and every later on-demand build of that major moves it on.

Read a tag's real age before trusting it as the carrier of a fix, or as an arm of a measurement:

```sh
docker buildx imagetools inspect ghcr.io/jclaveau/ubuntu-dood-pnpm-gyp:latest \
  --format '{{index .Image.Config.Labels "org.opencontainers.image.created"}} {{index .Image.Config.Labels "org.opencontainers.image.revision"}}'
```

#### The majors-only pin, when you must hold a major

A main release pushes each version-pinned tag whose image carries node with a majors-only pin
on the same digest, node and pnpm cut to their major:

| pinned, frozen at its build | majors-only pin, moves with that major |
| --- | --- |
| `:ubuntu26.04-node24.22-pnpm12.16-gyp` | `:ubuntu26.04-node24-pnpm12-gyp` |
| `:alpine3.24-node24.18-pnpm12.11-pw1.62` | `:alpine3.24-node24-pnpm12-pw1.62` |

Use the majors-only pin when your repo cannot follow `:latest` across a node major but still wants
the fixes: it is rewritten by every build that resolves that major, where the minor-pinned string is
written once and never again. A main release writes the primary major's majors-only pin; an
on-demand build of any other major writes that major's. Playwright keeps its minor —
`@playwright/test` must equal the shipped browsers ([above](#playwright-version-must-match-exactly))
— and `-sudoer` lands on it too (`:ubuntu26.04-node24-pnpm12-gyp-sudoer`).

Four limits:

- `gha-tools`, `dood` and `dind` carry no node in their tag, so they have no majors-only pin: their
  pin is the OS version alone, and it moves — under a wider gate than the majors-only pin, since an
  on-demand build rewrites it too.
- A majors-only pin stops moving the day its major stops being built, exactly like a pin. It buys
  the fixes published while that major is still built, not forever.
- **A majors-only pin whose node major, pnpm major or OS version is not the primary one is written
  only by an on-demand build carrying it.** A main release resolves the primary versions, so it
  writes the primary majors-only pin alone. Ask for yours on the issue-driven on-demand path: that
  build pushes the minor pin and `<os>-node24-pnpm12-gyp` on the same digest, and names both in its
  "Build complete. Published:" comment. Every later on-demand build of those majors moves it on.
  Until one has run, that majors-only pin does not exist yet. The primary one stays on `:latest`'s
  gate, so an on-demand build of an older primary minor cannot drag it backwards.
- **An on-demand build moves a majors-only pin forward only.** Before writing it, the build reads
  every page of the tags already published for that image, and leaves the tag where it is when a
  newer node minor **or** a newer pnpm minor under the same majors holds it — either on its own:
  asking for node 24.19 once 24.22 has shipped publishes `:ubuntu26.04-node24.19-pnpm12.16-gyp` and
  nothing else, and asking for node 24.25 with pnpm 12.15 while the tag holds pnpm 12.16 publishes
  only `:ubuntu26.04-node24.25-pnpm12.15-gyp`. Same when that tag list cannot be read, or runs past
  20 pages of 1000 tags — the version pin ships, the moving tag stays, and the run says so in a
  `::warning::`.

## Security

- Once every deps are installed you may not require sudo anymore. So sudo is disabled by default
- add `-sudoer` to any image to get sudo back
- For local `act --bind` use on untrusted code, prefer **rootless docker**


## Gains

Median job wall-clock on GitHub-hosted runners, last 4 nightly
[benchmarks](https://github.com/jclaveau/ci-prebuilds/actions/workflows/benchmark-playwright.yml)
(2026-10-10 to 2026-10-14). Baseline = plain `ubuntu-latest` with
`playwright install --with-deps`; official = `mcr.microsoft.com/playwright`:

| Job | chromium only, image vs baseline | all three browsers, image vs baseline |
| --- | --- | --- |
| baseline (VM + install) | 76 s | 202 s |
| official image | 98 vs 76 s (1.29x) | 174 vs 202 s (0.86x) |
| `alpine-dood-playwright` | 76 vs 76 s (1.00x) | 153 vs 202 s (0.76x) |
| `alpine-dind-playwright` | 82 vs 76 s (1.08x) | 149 vs 202 s (0.74x) |
| `ubuntu-dood-playwright` | 78 vs 76 s (1.03x) | 162 vs 202 s (0.80x) |
| `ubuntu-dind-playwright` | 70 vs 76 s (0.92x) | 166 vs 202 s (0.82x) |

With one browser, pulling the image costs about what installing that browser
saves, so there is no gain. The image pays off when the suite runs all three browsers: the Alpine
images bake all three, the Ubuntu images bake chromium only and install firefox and webkit in the job.


## Full control usage

```yaml
jobs:
  e2e-front:
    name: ${{ matrix.mode }}
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        include: # Switch between ci environments to debug or save time
          - mode: dood
            image: jclaveau/ubuntu-dood-playwright-gyp:latest
            options: --volume /var/run/docker.sock:/var/run/docker.sock
          # - mode: dind
          #   image: jclaveau/ubuntu-dind-playwright-gyp:latest
          #   options: --privileged --env DOCKER_HOST=unix:///var/run/dind.sock
          # - mode: vm
          #   image: ""    # empty image → run on the host VM
          #   options: ""
    container:
      image: ${{ matrix.image }}
      options: ${{ matrix.options }}
    steps:
      - uses: actions/checkout@v4
      - uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0  # DOCKER_MODE/HOST_ADDRESS defaults, start-dockerd under dind, prebuilt-tool report

      - if: env.DOCKER_MODE == 'vm'
        uses: actions/setup-node@v4
      - if: env.DOCKER_MODE == 'vm'
        uses: pnpm/action-setup@v4
        with:
          run_install: false

      - run: pnpm install --frozen-lockfile
      - run: docker compose up -d --wait

      - if: env.DOCKER_MODE == 'vm'
        name: Install Playwright browsers (vm)
        run: pnpm exec playwright install --with-deps

      - run: pnpm exec playwright test
```

See [the action](.github/actions/prepare/action.yml). Versioning:

- `@v0` — moving tag, advanced manually on compatible action updates
- `@v0.1.0` (immutable) or a commit SHA — full reproducibility
- `@v1` will exist once the repo reaches v1


## Prebuilt tools stay the ones you run

Every job that starts with `prepare@v0` gets, in its post step, a report of each tool the
image prebuilt that the job stopped running — a step put its own copy first on PATH
(`actions/setup-node`, `pnpm/action-setup`), or overwrote the baked binary in place. That is
the image paid for twice: once as a pull, once as a download.

```
Post Prepare container/vm mode
  2 prebuilt tools checked, 1 replaced — severity=warning, not failing the job

    node  /usr/local/bin/node                             24.22.1  image
    pnpm  /__w/_temp/setup-pnpm/node_modules/.bin/pnpm    12.17.0  REPLACED
```

plus one annotation per finding, so it shows on the job without opening the log:

```
Warning: pnpm was the image's /usr/local/bin/pnpm at prepare and resolves to
/__w/_temp/setup-pnpm/node_modules/.bin/pnpm by the end of the job — a step installed its own
```

`warning` is the default: a tag bump must not turn a green workflow red. Make it a gate per
job with

```yaml
      - uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0
        with:
          tools-severity: error
```

Nothing to add on the consumer side beyond the `prepare` step it already has, and nothing to
remove: the report names the replacement, deciding whether to drop the step is yours.

`prepare` is a JavaScript action, so it needs a node to run on. In a GitHub container job that
node comes from the runner (`/__e/node24`, `/__e/node24_alpine` on musl), whatever the image
ships — including the node-less `dood` / `dind` tags. Under `act` there is no such mount: the
image itself must carry node, so drive it with a `-node` tag or above.

The manifest it reads is written at build time by `record-image-tool`, one row per tool with
its path, version and a size+mtime fingerprint, and lives from the
[node layer](node/README.md#the-prebuilt-tool-manifest) up. Below it (`gha-tools`, `docker`,
`dood`, `dind`) there is no tool worth asserting, and the post step says so instead of
finding nothing.

## One pnpm store cache per libc, not per path shape

`actions/cache` tars every entry relative to `$GITHUB_WORKSPACE`, and the pnpm store moves
with the image: a musl container resolves other optional deps and compiles other native
addons than the glibc VM, so one `Linux-pnpm-store-<lockfile hash>` entry served both
arms — whichever wrote it first. `prepare` resolves all of it when asked:

```yaml
      - uses: actions/checkout@v4
      - uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0
        with:
          pnpm-store: true

      - uses: actions/cache@v4
        with:
          path: ${{ env.STORE_PATH }}
          key: ${{ env.PNPM_STORE_CACHE_PREFIX }}${{ hashFiles('./pnpm-lock.yaml') }}
          restore-keys: ${{ env.PNPM_STORE_CACHE_PREFIX }}

      - run: pnpm install --frozen-lockfile
```

It exports three variables for the steps that follow:

| variable | value | who reads it |
|---|---|---|
| `pnpm_config_store_dir` | absolute, `$GITHUB_WORKSPACE/.pnpm-store` by default | pnpm itself |
| `STORE_PATH` | the same path relative to the workspace, which is where the store has to live; absolute under act alone, which binds a host store | `actions/cache`'s `path` |
| `PNPM_STORE_CACHE_PREFIX` | the whole key but the lockfile hash: `Linux-musl-pnpm-store-` | `actions/cache`'s `key` and `restore-keys` |

`hashFiles` stays in the workflow: it is a GHA expression, and the workflow is what knows
which lockfiles it has. The prefix is the half `prepare` knows — the runner os and the
libc — so no caller composes it, and a job that reaches the action without `RUNNER_OS` is
refused rather than handed a key both arms would share.

A store outside the workspace restores into `../../../`, which is `/` in a job container,
where uid 1001 cannot mkdir. `STORE_PATH` is also hashed into the cache version, so a
trailing slash or a `.` segment would quietly open a second version under the one key.
Those shapes, the workspace root, a relative path and a value holding a newline are
refused by name:

```
Error: pnpm_config_store_dir=/__w/Planner/Planner/.pnpm-store/ is refused: it ends with a slash
```

Override the default by setting `pnpm_config_store_dir` in the job env — pnpm's own
variable, which the action then validates instead of replacing. It has to stay under the
workspace; the one exception is a run under `act`, which sets `ACT` and serves a bound
host store back from its own cache server, so there an absolute path outside is kept.

## Costs the images do not cover

Two knobs a consumer sets itself, both measured on a private consumer repo's e2e jobs on these
images. Neither can move image-side: each is a property of the consumer's lockfile and repo
layout, not of the image — setting the first in the image would silently drop a dependency check
every consumer gets today, and only the consumer knows where its coverage file is.

### pnpm reinstalls the workspace inside the first `pnpm <script>` step

pnpm 12 verifies the store before running a script, and installs the workspace when it disagrees
— so a job with an explicit `pnpm install --frozen-lockfile` step pays the install twice, the
second time inside whatever script step comes first. Turn the verification off and keep the
install an explicit step:

```yaml
    env:
      pnpm_config_verify_deps_before_run: false
```

With that, plus the install and the store-cache restore moved ahead of the step that boots the
compose stack, install + stack went from 135.6 to 91.7 s a shard (1.48x).

### codecov-action downloads its own CLI, and scans for coverage it will not find

`codecov/codecov-action@v5` fetches a CLI build for the container's libc, then searches the
workspace and runs its gcov and python plugins before uploading. Naming the file and dropping the
plugins drop that phase, which costs 3.3 s on alpine and 2.05 s on ubuntu:

```yaml
      - uses: codecov/codecov-action@v5
        with:
          files: ./coverage/lcov.info
          disable_search: true
          plugins: noop
```

What is left is the CLI's own local phase, where the musl build is still 1.81x the glibc one
(5.94 vs 3.28 s) on the same runner class — the image's node does not run it, so no image change
reaches it ([#350](https://github.com/jclaveau/ci-prebuilds/issues/350#issuecomment-7386005908)).

## The image's node and pnpm against the checkout's pins

The image bakes node and pnpm, so the version a job runs is the image tag's, not the one the
app pins. `prepare` checks both, each on request:

```yaml
      - uses: actions/checkout@v4
      - id: prepare
        uses: jclaveau/ci-prebuilds/.github/actions/prepare@v0
        with:
          node-version-file: .nvmrc
          compare-pnpm-pin: true

      # only when the image does not ship the pnpm package.json pins
      - if: steps.prepare.outputs.pnpm-matches-pin != 'true'
        uses: pnpm/action-setup@v4
```

| input | reads | on a mismatch |
|---|---|---|
| `node-version-file` | the file named, at its own precision: major.minor for `24.11.0`, major for `24` | fails the step: `node mismatch: .nvmrc=24.11 image=24.22 — bump the image tag` |
| `compare-pnpm-pin` | `packageManager` in package.json, corepack's `+sha512…` suffix dropped | sets the `pnpm-matches-pin` output to `false`; the step stays green |

Both read the checkout, which is why `prepare` runs right after `actions/checkout`; asked for
before it, they fail naming the file. A non-numeric `.nvmrc` (`lts/*`) and a package.json with
no pnpm pin are refused by name. Under `DOCKER_MODE=vm` there is no image node, so the node
check is left to `actions/setup-node`.


## Alpine jobs: the first JS action runs on the image's node

In a GHA `container:` job, JS actions (`actions/checkout`, `actions/cache`, …) are run by the
*runner's* node, read from its externals bind-mounted read-only on `/__e`. On Alpine that is a
126 MiB musl binary nothing on a fresh VM has read yet, so the job's first JS action pages all of
it off the host disk before its own first line: **3.341 → 0.249 s** to that action's start once
the alpine node layer shadows the path with its own node (10 jobs an arm,
[run 43293915953](https://github.com/jclaveau/ci-prebuilds/actions/runs/43293915953)).

Nothing to opt into — the alpine `-node` images and the layers above them carry it. Two
consequences worth knowing: the actions run on the **image's** node whatever major they declare
(GitHub already forces node20 actions onto node24 on its own runners), and each job container
gets **one anonymous volume** on `$RUNNER_EXTERNALS_NODE_DIR`. See
[node/README.md](node/README.md#alpine-the-runners-node-for-the-first-js-action).

The shadow only covers the node major the image carries. When the runner resolves a newer one
(`/__e/node26_alpine` against an image shadowing `node24_alpine`), that cold read is back, and the
first step of the job hands it to the page cache instead:

```yaml
    steps:
      # First, before any `uses:`: a JS action is what pays the cold read. A no-op while the
      # image's own major is the one the runner resolves.
      - run: '! command -v fasten-js-actions >/dev/null || ci-prebuilds fasten-js-actions'
      - uses: actions/checkout@v7
```

The guard names `fasten-js-actions` and not `ci-prebuilds`: ubuntu images ship the dispatcher
without that tool, and the dispatcher refuses a tool it does not carry with exit 2. Why the guard
is negated rather than `|| true`, and what it costs on each image:
[node/README.md](node/README.md#warming-the-runners-node-when-it-outruns-the-image).


## Roadmap

See [open issues](https://github.com/jclaveau/ci-prebuilds/issues).

## License

MIT
