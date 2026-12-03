---
name: project_conformance_runner_mirrors_consumer
description: build-runner.sh builds its own runner, not the consumer image — launchers are now shared scripts (ff-launch.sh, wk-launch.sh) but anything else added only in Dockerfile.alpine is invisible to conformance; conformance-webkit does NOT run on a pull_request
metadata:
  type: project
---

Two independent traps that together let a runtime change ship completely
unvalidated. Both bit on PR #187 and were caught before merge.

**1. The conformance runner does not use the consumer image.**
`pw-conformance.yml` builds its own runner via
`playwright/alpine-browsers/conformance/build-runner.sh`, which starts from
`alpine:edge` and `COPY --from=${IMAGE_REF} /webkit` out of a **producer**
artifact. It never reads `playwright/Dockerfile.alpine` — it **hand-mirrors**
it: compiles fastfmod from source, apk-installs `mimalloc2-insecure`, then
used to write its own `pw_run.sh` with its own `LD_PRELOAD` line.
Since 2026-12-03 the launchers are ONE file each, COPYed by both:
`alpine-browsers/firefox/ff-launch.sh` (ce7fbbf, after the hand copy lacked
ICU_DATA and crashed every shard, [[project_ff_icu_data_dir_hardcoded_by_version]])
and `alpine-browsers/webkit/wk-launch.sh` (dfe2df8; the runner's hand copy
lacked CPU Skia + LP_NUM_THREADS, patched via `EXTRA_ENV`, now dropped). The
probe workflows `ff-perf-ab.yml` / `screenshot-encode-diagnosis.yml` run
ff-launch.sh too, pricing an arm via `FF_LD_PRELOAD`. WK tuning knobs are
runtime ENV (`WK_LP_NUM_THREADS`, `WK_MIMALLOC_PURGE_DELAY`; unset = shipped,
empty = library default). What is STILL mirrored: the apk/fastfmod/zlib-ng
install steps — anything added only to Dockerfile.alpine outside the
launchers is invisible, and conformance goes green on a browser we do not ship.

**2. `conformance-webkit` does NOT run on a `pull_request`** — it is
dispatch-gated. The PR's producer run had 23 non-skipped jobs and not one was a
webkit shard, so a fully green PR check bar proves nothing about the browser.

**How to apply:** put a launch-time change (a preload, an env var) in
`ff-launch.sh` / `wk-launch.sh`, never in a Dockerfile wrapper; for an
install step, change `build-runner.sh` in the same commit, and prefer a shared
script both callers run over an inline `RUN` duplicated twice — the aports
pkgver rule drifted in two of three copies exactly that way
([[project_aports_pkgver_rule_drift]]). `webkit/probes/run-probe.sh` mirrors the
env block too.

Then gate the merge on an explicit dispatch, **with `--ref <your branch>`** — a
dispatch runs the workflow FILE from the given ref, and off `main` it would
build a runner without your change and tell you nothing:

    gh workflow run pw-conformance.yml --ref <branch> \
      -f browser=webkit -f image_ref=ghcr.io/jclaveau/playwright-alpine-browsers:wk-<rev> \
      -f pw_version=1.62.1 -f artifact_rev=<rev>

`pw_version` defaults to **1.60.0**; pass the real one. Then prove the run was
not vacuous by grepping a shard log for your artifact (for zlib-ng:
`zlib-ng smoke ok` and `libz-ng-compat`).

Also add a `paths-ignore` negation in `test-and-publish.yml` for any new
directory under `playwright/alpine-browsers/` that the CONSUMER compiles — the
whole tree is ignored, with negations for `fastfmod/**`, `zlib-ng/**`,
`strip-bundled-libs.sh`, `firefox/ff-launch.sh` and `webkit/wk-launch.sh`. Without it the change lands on main and never reaches a
published image ([[project_tp_paths_ignore_ships_nothing]]).
