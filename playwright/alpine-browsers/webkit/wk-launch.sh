#!/bin/sh
# The webkit launcher, installed as <bundle>/pw_run.sh in front of PW's own
# script (renamed pw_run.real.sh, which resolves everything from its own
# directory). One file for the consumer image (playwright/Dockerfile.alpine)
# and the conformance runner (conformance/build-runner.sh), so the suite
# launches webkit exactly the way the image ships it. Why each line, in
# Dockerfile.alpine's comment above its COPY.
DIR="${0%/*}"
ZNG=""
[ "${WK_ZLIB_NG:-1}" = 1 ] && ZNG=":/usr/lib/libz-ng-compat.so.1"
export LD_PRELOAD=/usr/lib/libmimalloc-insecure.so.2:/usr/lib/libm-fmod-custom.so$ZNG
export WEBKIT_SKIA_ENABLE_CPU_RENDERING=1
REG="${XDG_CACHE_HOME:-$HOME/.cache}/gstreamer-1.0/registry.x86_64.bin"
[ -n "$GST_REGISTRY$GST_REGISTRY_1_0" ] || [ -e "$REG" ] || { mkdir -p "${REG%/*}" && cp "$DIR/gst-registry.bin" "$REG"; } 2>/dev/null
# Unset: the shipped value. Set empty: the library's own default, which
# perf-gate prices through candidate_build_args.
LP="${WK_LP_NUM_THREADS-0}"
[ -n "$LP" ] && export LP_NUM_THREADS="$LP"
PURGE="${WK_MIMALLOC_PURGE_DELAY--1}"
[ -n "$PURGE" ] && export MIMALLOC_PURGE_DELAY="$PURGE"
exec "$DIR/pw_run.real.sh" "$@"
