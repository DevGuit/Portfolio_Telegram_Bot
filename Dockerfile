# Dockerfile for Stock News Monitor Telegram Bot
# Multi-stage build for smaller final image

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

# Set working directory
WORKDIR /app

# Copy dependency files first for better caching
COPY pyproject.toml uv.lock ./

# Install dependencies using uv
# Force CPU-only PyTorch to reduce build time and image size (no CUDA)
# Note: Not using --frozen because lock file contains CUDA version
ENV PIP_INDEX_URL=https://download.pytorch.org/whl/cpu
RUN uv sync --no-dev
ENV PIP_INDEX_URL=https://pypi.org/simple

# Final stage - minimal runtime image
FROM python:3.12-slim-bookworm

# Install system dependencies for torch and other packages
RUN apt-get update && apt-get install -y \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user for security
RUN useradd --create-home --shell /bin/bash appuser

# Set working directory
WORKDIR /app

# Copy uv from builder stage
COPY --from=builder /root/.local /root/.local
ENV PATH="/root/.local/bin:$PATH"

# Copy project files
COPY pyproject.toml uv.lock ./
COPY main.py helpers.py ./
COPY resources/ resources/
COPY json/ json/

# Create data directory for model cache and news cache
RUN mkdir -p data/models data && \
    chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Install dependencies
# Force CPU-only PyTorch
# Note: Not using --frozen because lock file contains CUDA version
ENV PIP_INDEX_URL=https://download.pytorch.org/whl/cpu
RUN uv sync
ENV PIP_INDEX_URL=https://pypi.org/simple

# Expose port (not strictly necessary for Telegram bot, but good practice)
EXPOSE 8080

# Health check (checks if Python process is running)
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD pgrep -f "python.*main.py" || exit 1

# Run the bot
CMD ["uv", "run", "python", "main.py"]
