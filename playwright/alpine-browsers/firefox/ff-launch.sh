#!/bin/sh
# The firefox launcher, installed as <bundle>/firefox in front of firefox.real.
# One file for the consumer image (playwright/Dockerfile.alpine) and the
# conformance runner (conformance/build-runner.sh), so the suite launches
# firefox exactly the way the image ships it. Why each line, in
# Dockerfile.alpine's "Firefox launch shim" comment.
D="${0%/*}"
export LD_PRELOAD=/usr/lib/libmimalloc-insecure.so.2:/usr/lib/libm-fmod-custom.so
# The bundled libicuuc looks for its data in /usr/share/icu/<the builder's
# ICU version>, a folder the 3.24 images lack once edge moves ICU; the
# producer bakes that data file beside it. Not image-wide: node has its own ICU.
export ICU_DATA="$D"
case " $* " in
  *" --remote-debugging-port"*) exec "$D/firefox.real" "$@" ;;
  *) exec "$D/firefox.real" --remote-debugging-port=0 "$@" ;;
esac
