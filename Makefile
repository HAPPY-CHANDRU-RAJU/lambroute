.PHONY: install fmt lint test check build clean

install:  ## editable install with dev tools (builds the Rust extension)
	pip install -e ".[dev]"

fmt:  ## auto-format
	ruff format python tests examples
	ruff check --fix .

lint:  ## same checks as CI
	ruff check .
	ruff format --check python tests examples
	mypy
	pylint python/lambroute

test:
	pytest --cov --cov-report=term-missing

check: lint test  ## everything CI runs

build:  ## wheel + sdist into dist/
	maturin build --release --out dist
	maturin sdist --out dist

clean:
	rm -rf dist target .mypy_cache .ruff_cache .pytest_cache .coverage
	find . -name __pycache__ -not -path "./.git/*" -prune -exec rm -rf {} +
