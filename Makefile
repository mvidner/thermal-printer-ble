# Development tasks. The tools come from the "dev" dependency group, via uv;
# their settings are in pyproject.toml.

# The launcher script has no .py extension, so Black must be told about it
BLACK_PATHS = src tests thermal-printer-ble

.PHONY: check test format format-check typecheck clean

# Everything that should pass before a commit; does not modify the sources
check: format-check typecheck test

# HTML report: htmlcov/index.html
test:
	uv run pytest --cov --cov-report=term-missing --cov-report=html

format:
	uv run black $(BLACK_PATHS)

format-check:
	uv run black --check --diff $(BLACK_PATHS)

typecheck:
	uv run mypy

clean:
	rm -rf htmlcov .coverage .mypy_cache .pytest_cache
