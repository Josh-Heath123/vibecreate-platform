#!/bin/sh
# Entrypoint: give PlatformIO a writable home on /tmp (the root filesystem is read-only
# in jobs) that links to the packages installed in /opt/platformio, then run the command.
set -eu
home=/tmp/platformio
if [ ! -d "$home" ]; then
    mkdir -p "$home"
    for name in packages platforms lib; do
        ln -s "/opt/platformio/$name" "$home/$name"
    done
    cp /opt/platformio/appstate.json "$home/" 2>/dev/null || true
fi
export PLATFORMIO_CORE_DIR="$home"
exec "$@"
