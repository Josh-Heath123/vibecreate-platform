# Sandbox image for firmware jobs: PlatformIO Core with the ESP32 (Arduino) and native
# platforms, their toolchains, Unity and an allowlist of libraries, all installed at
# image build time. Jobs run it with no network, a read-only root filesystem, a non-root
# user and writable /out and /tmp only (see backend/src/vibecreate/core/jobs/docker.py),
# so nothing can be downloaded or added at job time.
FROM python:3.12-slim

ARG PLATFORMIO_VERSION=6.2.0
ARG ESPRESSIF32_VERSION=9.0.0
ARG NATIVE_VERSION=1.2.1

# The native platform builds the host-side tests with the system C/C++ compiler.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc g++ libc6-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "platformio==${PLATFORMIO_VERSION}"

# Everything PlatformIO installs lives in /opt/platformio, read-only at job time. The
# download cache is removed in the layer that fills it.
ENV PLATFORMIO_CORE_DIR=/opt/platformio \
    PLATFORMIO_SETTING_ENABLE_TELEMETRY=no \
    PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL=36500 \
    PLATFORMIO_SETTING_CHECK_PRUNE_SYSTEM_THRESHOLD=0 \
    PLATFORMIO_DISABLE_PROGRESSBAR=true \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pio pkg install --global \
        --platform "platformio/espressif32@${ESPRESSIF32_VERSION}" \
        --platform "platformio/native@${NATIVE_VERSION}" \
    && rm -rf /opt/platformio/.cache

# The library allowlist (libraries.txt): the only libraries a firmware job can use.
# Global libraries are found by PlatformIO without lib_deps, and without the network.
COPY libraries.txt /tmp/libraries.txt
RUN grep -v '^#' /tmp/libraries.txt | grep -v '^$' | while read -r lib; do \
        pio pkg install --global --library "$lib" || exit 1; \
    done \
    && rm -rf /tmp/libraries.txt /opt/platformio/.cache

# Build and test a dummy project once, so every tool and the framework are installed
# before the first job. `pio test` installs its test framework (Unity) into each
# project's .pio/libdeps/<env> and does not look in the global libraries, so the
# warm-up project's libdeps are kept in /opt/vibecreate/libdeps; jobs copy them into
# their project before building. Generated projects use the same env names.
COPY warm /tmp/warm
RUN cd /tmp/warm \
    && pio run -e esp32 \
    && pio test -e native \
    && mkdir -p /opt/vibecreate \
    && cp -r /tmp/warm/.pio/libdeps /opt/vibecreate/libdeps \
    && cd / && rm -rf /tmp/warm /opt/platformio/.cache \
    && chmod -R a+rX /opt/platformio /opt/vibecreate

# PlatformIO writes lock files beside its package folders and keeps a cache, so at job
# time it gets a writable home on /tmp whose packages, platforms and libraries are links
# into the read-only /opt/platformio.
COPY pio-home.sh /usr/local/bin/pio-home
RUN chmod 755 /usr/local/bin/pio-home
ENTRYPOINT ["/usr/local/bin/pio-home"]

RUN useradd --create-home --uid 10001 firmware
USER 10001:10001
WORKDIR /out
