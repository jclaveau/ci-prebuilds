---
name: project_ff_icu_data_dir_hardcoded_by_version
description: FF's bundled libicuuc hardcodes /usr/share/icu/<full ver>; edge icu 78.1→78.3 made the conformance runner (no ICU_DATA) SIGSEGV at launch while the shipped consumer (shim sets ICU_DATA) launches fine
metadata:
  type: project
---

Bisect 2026-12-03, run 46997597058 (conformance-firefox red on every shard, SIGSEGV at launch).

| artifact | built | bundled libicuuc | data dir compiled in | baked icudt78l.dat |
|---|---|---|---|---|
| sha-f1cbd63 (ff-latest) | 11-17 | 78.1 | /usr/share/icu/78.1 | 78.1, tz 2025b |
| sha-d182b26 | 12-02 | 78.3 | /usr/share/icu/78.3 | 78.3, tz 2026a |

Arms on the 3.24 consumer image (launch.mjs, N=2), files swapped one at a time:
- with ICU_DATA=$DIR (consumer shim): all 8 libxul×libicu×data arms ok, with or without apk icu-libs
- without ICU_DATA: old libicuuc ok (finds apk icu-data 78.1 by luck), new libicuuc bad=2/2 — libxul and the .dat are irrelevant

Cause: alpine:edge bumped icu to 78.3; the FF bundle carries edge's libicuuc, which looks for data at /usr/share/icu/78.3. The consumer shim (Dockerfile.alpine `ICU_DATA="$DIR"`) covers it; build-runner.sh's firefox wrapper sets no ICU_DATA, so only the runner crashed. Another case of [[project_conformance_runner_mirrors_consumer]].

Not the cause: #370's patch, the preload, libxul, a system-ICU/bundled-ICU mix. An earlier session claim "system icu-libs 78.1 vs 78.3 mismatch" came from running the raw binary without ICU_DATA; apk-upgrading icu-data-en to 78.3 only "fixed" it by creating /usr/share/icu/78.3.

Knock-on: strip-bundled-libs.sh dedups webkit's libicu to firefox's only on `cmp -s`, so 78.3 FF vs 78.1 WK just stops the symlink (~5.7 MB), no breakage.

**How to apply:** any red FF launch after an edge rebuild → check `strings libicuuc.so.78 | grep /usr/share/icu` against the image's data dir and whether the launcher sets ICU_DATA, before touching the mozconfig.

**Fixed 2026-12-03 (ce7fbbf), promoted by run 47073249878:** firefox's launcher is now one file, `playwright/alpine-browsers/firefox/ff-launch.sh`, COPYed by both Dockerfile.alpine and build-runner.sh; `bundle-dist.sh` fails build-firefox when the bundled libicuuc's data dir (`grep -aoE '/usr/share/icu/[0-9][0-9.]*'`) names another ICU version than the baked .dat. The probe workflows ff-perf-ab.yml and screenshot-encode-diagnosis.yml still write their own wrapper (they set ICU_DATA).
