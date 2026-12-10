# Chrome Screenshot Service
# Uses Playwright's official Python image with Chromium pre-installed

FROM mcr.microsoft.com/playwright/python:v1.49.1-noble

# uv, pinned, from its official image
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

# Set working directory
WORKDIR /app

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Playwright settings
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    # uv settings: use the image's Python, never download one
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    # Put the project virtualenv first so python, uvicorn and playwright resolve to it
    PATH=/app/.venv/bin:$PATH

# Copy dependency metadata first for better caching
COPY pyproject.toml uv.lock ./

# Install the API runtime dependencies from the lock file (the app runs from /app, not installed)
RUN uv sync --locked --no-dev --extra api --no-install-project

# Install only Chromium (skip Firefox and WebKit to save space)
RUN playwright install chromium --with-deps

# Copy application code
COPY app/ ./app/

# Create non-root user for security
RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app

USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/health', timeout=5).raise_for_status()"

# Run the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
