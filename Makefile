.PHONY: check lint test

# Everything CI checks. Run it before every push.
check: lint test

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run ty check

test:
	uv run pytest -q
