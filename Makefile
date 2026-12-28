# Development tasks. The tools come from the "dev" dependency group, via uv;
# their settings are in pyproject.toml.

# The launcher script has no .py extension, so the tools must be told about it
SOURCES = src tests thermal-printer-ble

.PHONY: check test format format-check lint typecheck clean

# Everything that should pass before a commit; does not modify the sources
check: format-check lint typecheck test

# HTML report: htmlcov/index.html
test:
	uv run pytest --cov --cov-report=term-missing --cov-report=html

format:
	uv run ruff format $(SOURCES)

format-check:
	uv run ruff format --diff $(SOURCES)

# Some problems can be fixed automatically: uv run ruff check --fix
lint:
	uv run ruff check $(SOURCES)

typecheck:
	uv run mypy

clean:
	rm -rf htmlcov .coverage .mypy_cache .pytest_cache .ruff_cache
