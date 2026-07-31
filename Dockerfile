# Dockerfile for Stock News Monitor Telegram Bot
# Single-stage build for simplicity

FROM python:3.12-slim-bookworm

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Create non-root user
RUN useradd --create-home --shell /bin/bash appuser

# Set working directory
WORKDIR /app

# Copy project files (excluding uv.lock to allow fresh resolution)
COPY pyproject.toml ./
COPY main.py helpers.py ./
COPY resources/ resources/
COPY json/ json/

# Create data directory and set ownership
RUN mkdir -p data/models data && \
    chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Install dependencies with CPU-only PyTorch
# Not copying uv.lock so it resolves fresh with CPU-only PyTorch from the extra index
# Use unsafe-best-match to allow getting newer versions from PyPI if PyTorch index has older ones
RUN uv sync --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match

# Expose port (not strictly necessary for Telegram bot, but good practice)
EXPOSE 8080

# Health check (checks if Python process is running)
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD pgrep -f "python.*main.py" || exit 1

# Run the bot
CMD ["uv", "run", "python", "main.py"]
