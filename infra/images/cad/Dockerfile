# Sandbox image for CAD jobs: build123d (OpenCascade) and trimesh, nothing else.
# Jobs run it with no network, a read-only root filesystem, a non-root user and
# writable /out and /tmp only (see backend/src/vibecreate/core/jobs/docker.py).
FROM python:3.12-slim

# OpenCascade (OCP) wheels link against these system libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp

# Pre-import once so the first job does not pay for bytecode compilation of the
# kernel bindings (the root filesystem is read-only at run time).
RUN python -c "import build123d, trimesh"

RUN useradd --create-home --uid 10001 cad
USER 10001:10001
WORKDIR /out
