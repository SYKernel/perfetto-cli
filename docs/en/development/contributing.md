# Contributing

Thank you for considering contributing to perfetto-cli!

## Development Setup

```bash
# Clone the repo
git clone https://github.com/SYKernel/perfetto-cli.git
cd perfetto-cli

# Create a virtual environment
python -m venv .venv
source .venv/bin/activate

# Install in development mode with dev dependencies
pip install -e ".[dev]"
```

## Code Style

This project uses [ruff](https://docs.astral.sh/ruff/) for linting and formatting.

```bash
# Check for lint errors
ruff check .

# Auto-fix lint errors
ruff check . --fix

# Check formatting
ruff format --check .

# Auto-format
ruff format .
```

## Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src/perfetto_cli

# Run specific test file
pytest tests/test_sql_helpers.py

# Verbose mode
pytest -v
```

## Pull Request Process

1. Fork the repository and create your branch from `main`
2. Make your changes — keep commits focused and atomic
3. Add tests for new functionality
4. Ensure all tests pass: `pytest`
5. Ensure linting passes: `ruff check .`
6. Submit a pull request with a clear description of the changes

## Reporting Issues

- Use the [Bug Report](https://github.com/SYKernel/perfetto-cli/issues/new?template=bug_report.md) template for bugs
- Use the [Feature Request](https://github.com/SYKernel/perfetto-cli/issues/new?template=feature_request.md) template for new ideas

## Documentation

To work on documentation locally:

```bash
# Install docs dependencies
pip install -e ".[docs]"

# Serve documentation with live reload
mkdocs serve

# Build static site
mkdocs build
```
