#!/usr/bin/env bash
# Make the staged FF dist tree at $DST self-contained:
#   - copy transitive system .so deps into $DST (excluding universal-runtime
#     libs that MUST resolve from the consumer's base)
#   - patchelf RPATH=$ORIGIN on every binary + top-level .so
#   - bundle the ICU data file (Alpine's libicudata.so.{ver} is a stub)
# Result: a fully self-contained artifact that works on any musl base
# regardless of ICU/NSPR/NSS/etc version drift.
#
# Both the cold-build (apply-and-build.sh) and iter (apply-and-build-iter.sh)
# entrypoints source this so the iter path also produces a correctly-bundled
# artifact.
#
# Usage: bundle-dist.sh <dist_dir>
# Expects: <dist_dir>/firefox (built binary)
# Mutates <dist_dir> in place.

set -euo pipefail

DST="${1:?usage: bundle-dist.sh <dist_dir>}"
[ -d "$DST" ] || { echo "bundle-dist: $DST is not a directory" >&2; exit 1; }
[ -x "$DST/firefox" ] || { echo "bundle-dist: $DST/firefox is not executable" >&2; exit 1; }

echo "===== Bundling .so deps + patchelf RPATH=\$ORIGIN ====="
FF_BINS="$DST/firefox $DST/firefox-bin $DST/glxtest $DST/vaapitest $DST/pingsender"

# Universal-runtime libs that MUST resolve from the consumer's base, not the
# bundle. The binary's ELF interpreter is hardcoded to the system loader
# (/lib/ld-musl-x86_64.so.1) — patchelf --set-interpreter can't be relative —
# so the loader+libc ABI is fixed by the consumer's musl version. If we bundle
# our build-time copies, peer .so files resolve them via RPATH=$ORIGIN and end
# up calling a different libc than the loader, which corrupts dynamic linker
# state and segfaults at XPCOM init when the consumer base's musl version
# diverges from the builder's (e.g. consumer alpine 3.21 musl 1.2.5-r11 vs
# builder alpine:edge musl 1.2.6-r0). Skip and let the system loader pick up
# the consumer's matching copies via default search paths.
# - ld-musl-x86_64.so.1: musl loader/libc. Same file as libc.musl-x86_64.so.1.
# - libgcc_s.so.1, libstdc++.so.6: GCC runtime/C++ stdlib. Tracks the system
#   toolchain; bundling a foreign-version copy breaks libc-coupled symbols
#   (__cxa_thread_atexit_impl etc).
EXCLUDE_LIBS="ld-musl-x86_64.so.1 libc.musl-x86_64.so.1 libgcc_s.so.1 libstdc++.so.6"

# Walk ldd on a target, copy system .so deps into $DST (top level only —
# nested gmp-clearkey/ etc. dlopen explicitly and inherit firefox's RPATH).
ldd_walk() {
  local target="$1"
  [ -e "$target" ] || return 0
  for so in $(ldd "$target" 2>/dev/null | awk '{print $3}' | grep '^/' || true); do
    base=$(basename "$so")
    case " $EXCLUDE_LIBS " in *" $base "*) continue ;; esac
    [ -f "$so" ] && [ ! -f "$DST/$base" ] && cp -aL "$so" "$DST"/ || true
  done
}

# Pass 1: walk binaries + already-bundled .so files.
for t in $FF_BINS; do ldd_walk "$t"; done
for so in "$DST"/*.so*; do [ -L "$so" ] || ldd_walk "$so"; done
# Pass 2: deps-of-deps for second-order resolution (libicui18n -> libicuuc, etc.)
for so in "$DST"/*.so*; do [ -L "$so" ] || ldd_walk "$so"; done
# Pass 3: rare third-order (libstdc++ -> libgcc_s, etc.)
for so in "$DST"/*.so*; do [ -L "$so" ] || ldd_walk "$so"; done

# Patchelf RPATH=$ORIGIN on every binary + top-level .so. The loader uses
# RPATH of the LOADING module, so libxul.so needs $ORIGIN to find peer libs
# in the same dir.
for t in $FF_BINS; do
  [ -f "$t" ] && patchelf --set-rpath '$ORIGIN' "$t" 2>/dev/null || true
done
for so in "$DST"/*.so*; do
  [ -L "$so" ] && continue
  patchelf --set-rpath '$ORIGIN' "$so" 2>/dev/null || true
done

# ICU data file. aports builds firefox with --with-system-icu, and Alpine's
# libicudata.so.78 is a 12 KB stub — the actual locale data ships separately
# as /usr/share/icu/${ver}/icudt${maj}l.dat in the icu-data-full apk. At
# runtime libicuuc stats that absolute path; on a consumer base with a
# different ICU major (alpine 3.21 has ICU 76, builder edge has 78) the stat
# returns ENOENT and the load deref's null → SEGV at XPCOM init. Bundle the
# data file next to the .so files; the consumer image sets
# ICU_DATA=<bundle dir> so libicuuc finds it without the absolute path.
ICU_VER=$(ls /usr/share/icu/ 2>/dev/null | head -1)
[ -n "$ICU_VER" ] || { echo "ERROR: no ICU data dir under /usr/share/icu/ on builder" >&2; exit 1; }
ICU_DAT=$(ls /usr/share/icu/"$ICU_VER"/icudt*l.dat 2>/dev/null | head -1)
[ -f "$ICU_DAT" ] || { echo "ERROR: /usr/share/icu/$ICU_VER/icudt*l.dat not found; firefox would SEGV at XPCOM init" >&2; exit 1; }
cp -aL "$ICU_DAT" "$DST"/
echo "===== Bundled ICU data: $(basename "$ICU_DAT") (icu $ICU_VER) ====="
# The bundled libicuuc must read the data baked beside it: the folder it was
# compiled to look in names the same ICU version. Edge moving ICU between the
# apk this script copied the lib from and the data dir fails here, not at launch.
ICU_UC=$(ls "$DST"/libicuuc.so.* 2>/dev/null | head -1)
[ -f "$ICU_UC" ] || { echo "ERROR: no libicuuc.so.* bundled in $DST" >&2; exit 1; }
ICU_UC_DIR=$({ grep -aoE '/usr/share/icu/[0-9][0-9.]*' "$ICU_UC" || true; } | sort -u)
if [ "$ICU_UC_DIR" != "/usr/share/icu/$ICU_VER" ]; then
  echo "ERROR: bundled $(basename "$ICU_UC") reads its data from \"$ICU_UC_DIR\", but the baked data file is ICU \"$ICU_VER\"" >&2
  exit 1
fi
echo "===== libicuuc data dir matches the baked data: $ICU_UC_DIR ====="

# Sanity check: no "not found" in libxul ldd. Fail loud at producer time,
# not silently at consumer runtime. (firefox-bin is small; libxul.so is the
# fat one and most likely to surface missing deps.)
missing=$(ldd "$DST/libxul.so" 2>/dev/null | grep 'not found' || true)
if [ -n "$missing" ]; then
  echo "ERROR: libxul.so still has unresolved deps after bundle:" >&2
  echo "$missing" >&2
  echo "---firefox binary ldd:" >&2
  ldd "$DST/firefox" 2>&1 | head -30 >&2
  exit 1
fi
# Strip ELF symbol tables. aports' mozconfig sets --disable-strip, because a
# distro builds symbols here and strips them in package() -- which we never
# run. So libxul ships .symtab + .strtab: 51.8 MB of the bundle's 380 MB.
# Mozilla's own libxul carries neither, and our WebKit dist is already stripped
# the same way in webkit/Dockerfile.finalize, so this is parity on both sides
# rather than a new tradeoff. Neither section is SHF_ALLOC, so nothing leaves
# the runtime image; .dynsym and the RPATH=$ORIGIN set above are untouched.
#
# Producer-side on purpose: the conformance runner builds from this artifact,
# so what we measure is what we ship.
#
# The ELF-magic gate is load-bearing -- icudt*.dat (33 MB) sits in this same
# directory and `strip` must never be handed it. `du -sk` because the builder
# is busybox, which has no `du -b`.
# The unstripped libxul.so, kept beside the dist and never shipped: the
# artifact image publishes it under /symbols, and browser-perf-record.yml
# serves it to perf through a symfs (symbols_image / symbols_path) so our
# firefox profiles get names — libxul is 95% of a layout kernel's samples and
# every one of them was `[.] 0x...`. Same shape as WebKit's pre-strip twin.
SYMBOLS="$(dirname "$DST")/firefox-symbols"
rm -rf "$SYMBOLS" && mkdir -p "$SYMBOLS"
cp "$DST/libxul.so" "$SYMBOLS/libxul.so"
echo "===== Kept unstripped libxul.so in $SYMBOLS ($(du -sh "$SYMBOLS/libxul.so" | cut -f1)) ====="

echo "===== Stripping ELF symbol tables ====="
strip_before=$(du -sk "$DST" | cut -f1)
stripped=0
while IFS= read -r f; do
  [ "$(od -An -N4 -tx1 < "$f" | tr -d ' \n')" = "7f454c46" ] || continue
  strip --strip-all "$f" 2>/dev/null && stripped=$((stripped + 1))
done < <(find "$DST" -type f)
strip_after=$(du -sk "$DST" | cut -f1)
echo "===== Stripped $stripped ELFs: $((strip_before / 1024)) -> $((strip_after / 1024)) MiB ====="

# A strip that cost us a loadable artifact must fail here, not at consumer run.
if ldd "$DST/libxul.so" 2>&1 | grep -q 'not found'; then
  echo "ERROR: libxul.so has unresolved deps after strip" >&2
  exit 1
fi

echo "===== Self-contained artifact: $(du -sh "$DST" | cut -f1) ====="
