.PHONY: help test run-tests run-integration-tests lint-check lint-fix lint-fix-unsafe format-check format-fix fix all clean update-control-actions

# When uv is on PATH, run tools via the project environment; otherwise use pytest/ruff from PATH (e.g. activated venv).
UV_RUN := $(if $(shell command -v uv 2>/dev/null),uv run,)

help:
	@echo "Available commands:"
	@echo "  make test                   - Fix formatting and lint, check both, then run the unit tests"
	@echo "  make all                    - Same as 'make test'"
	@echo "  make run-tests              - Run the unit tests (no Lexicon needed)"
	@echo "  make run-integration-tests  - Run the integration tests against Lexicon;"
	@echo "                                needs an empty test library open (README: Integration tests)"
	@echo "  make lint-check             - Check for lint issues with ruff"
	@echo "  make lint-fix               - Auto-fix lint issues with ruff"
	@echo "  make lint-fix-unsafe        - Auto-fix lint issues, including ruff's unsafe fixes"
	@echo "  make format-check           - Check formatting with ruff"
	@echo "  make format-fix             - Auto-fix formatting with ruff"
	@echo "  make fix                    - Run lint-fix and format-fix"
	@echo "  make update-control-actions - Regenerate ControlAction from the vendored spec"
	@echo "  make clean                  - Remove cache files"

# Run tests with coverage
run-tests:
	$(UV_RUN) pytest --cov=src --cov-branch --cov-report=term-missing

# Run integration tests. Lexicon v1.12+ must have an empty test library open (README: Integration tests).
run-integration-tests:
	$(UV_RUN) pytest -m integration

# Run linter
lint-check:
	$(UV_RUN) ruff check .

# Auto-fix linting issues
lint-fix:
	$(UV_RUN) ruff check --fix .

# Ruff unsafe fixes
lint-fix-unsafe:
	$(UV_RUN) ruff check --fix --unsafe-fixes .

# Check formatting (without modifying files)
format-check:
	$(UV_RUN) ruff format --check .

# Auto-fix formatting issues
format-fix:
	$(UV_RUN) ruff format .

# Run all checks
test: format-fix lint-fix format-check lint-check run-tests

# Regenerate the ControlAction list after refreshing docs/lexicon-api-docs.yaml
update-control-actions:
	uv run --with pyyaml python scripts/update_control_actions.py

# Run all fixers
fix: lint-fix format-fix

# Alias for test
all: test

# Clean cache files
clean:
	find . -type d -name "__pycache__" -exec rm -r {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -r {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -r {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -r {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
