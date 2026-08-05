# ==========================================
# Stage 1️⃣ Builder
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

RUN mkdir -p /app/.EasyOCR/model

# ==========================================
# Stage 2️⃣ Final (Rootless & No Bash)
# ==========================================
FROM registry.access.redhat.com/hi/python:latest AS final

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

USER root
WORKDIR /app

# Copy the venv and set ownership to rootless user (1001)
COPY --from=builder --chown=1001:0 /opt/venv /opt/venv

# Set up the volume mount point with correct permissions
COPY --from=builder --chown=1001:0 /app/.EasyOCR /app/.EasyOCR

# Copy application files and set ownership
COPY --chown=1001:0 . .

# Switch to the non-root user
USER 1001

# Execute uvicorn directly from the virtual environment bin folder
CMD ["/opt/venv/bin/uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8000"]