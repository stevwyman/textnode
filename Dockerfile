# syntax=docker/dockerfile:1

# ==========================================
# Stage 1: Builder
# ==========================================
FROM registry.access.redhat.com/hi/python:3.14-builder AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER root
WORKDIR /app

COPY requirements.txt .

# Use BuildKit cache mount for pip to dramatically speed up Torch/DeepFace installs
RUN --mount=type=cache,target=/root/.cache/pip \
    python3 -m venv /opt/venv && \
    /opt/venv/bin/pip install -r requirements.txt

# ==========================================
# Stage 2: Final (Rootless & No Bash)
# ==========================================
FROM registry.access.redhat.com/hi/python:latest AS final

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

USER root
WORKDIR /app

# Install system dependencies using Red Hat's package manager (microdnf)
# Maps to: libglib2.0-0 -> glib2, libsm6 -> libSM, libxext6 -> libXext, libxrender1 -> libXrender
RUN --mount=type=cache,target=/var/cache/yum \
    microdnf install -y glib2 libSM libXext libXrender mesa-libGL && \
    microdnf clean all

# Copy the venv and set ownership to rootless user (1001)
COPY --from=builder --chown=1001:0 /opt/venv /opt/venv

# Copy application files and set ownership
COPY --chown=1001:0 . .

EXPOSE 8001

# Switch to the non-root user
USER 1001

# Execute uvicorn directly from the virtual environment bin folder
CMD ["/opt/venv/bin/uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8001"]