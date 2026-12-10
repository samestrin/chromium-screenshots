# Contributing to Chromium Screenshots

First off, thanks for taking the time to contribute! 🎉

The following is a set of guidelines for contributing to Chromium Screenshots. These are mostly guidelines, not rules. Use your best judgment, and feel free to propose changes to this document in a pull request.

## Code of Conduct

This project and everyone participating in it is governed by a Code of Conduct. By participating, you are expected to uphold this code.

## How Can I Contribute?

### Reporting Bugs

This section guides you through submitting a bug report. Following these guidelines helps maintainers and the community understand your report, reproduce the behavior, and find related reports.

- **Use a clear and descriptive title** for the issue to identify the problem.
- **Describe the exact steps which reproduce the problem** in as much detail as possible.
- **Provide specific examples** to demonstrate the steps.

### Suggesting Enhancements

This section guides you through submitting an enhancement suggestion, including completely new features and minor improvements to existing functionality.

- **Use a clear and descriptive title** for the issue to identify the suggestion.
- **Provide a step-by-step description of the suggested enhancement** in as much detail as possible.
- **Explain why this enhancement would be useful** to most users.

### Pull Requests

1. Fork the repo and create your branch from `main`.
2. If you've added code that should be tested, add tests.
3. If you've changed APIs, update the documentation.
4. Ensure the test suite passes (`uv run pytest`).
5. Make sure your code lints (`uv run ruff check .`).

## Development Setup

This project uses [uv](https://docs.astral.sh/uv/). Dependencies live in `pyproject.toml`
and are locked in `uv.lock`.

```bash
# Create .venv and install all extras plus the dev group from the lock file
uv sync --all-extras

# Install Chromium
uv run playwright install chromium

# Run tests
uv run pytest
```

To add or change a dependency, edit `pyproject.toml` (or use `uv add`), run `uv lock`, and
commit both files.
