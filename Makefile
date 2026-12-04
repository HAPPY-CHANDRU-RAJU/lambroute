.PHONY: help install fmt lint test check build clean

help:  ## list targets
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install:  ## editable install with dev tools (builds the Rust extension)
	pip install -e ".[dev]"

fmt:  ## auto-format Python and Rust
	ruff format python tests examples .github/scripts
	ruff check --fix .
	cargo fmt --all

lint:  ## the same static checks as CI's lint job
	ruff check .
	ruff format --check python tests examples .github/scripts
	mypy
	mypy --strict .github/scripts
	pylint python/lambroute
	cargo fmt --all -- --check
	cargo clippy -p lambroute-native --all-targets --features python -- -D warnings

test:  ## Rust and Python tests (both routing engines)
	cargo test -p lambroute-native
	pytest --cov --cov-report=term-missing

check: lint test  ## everything CI runs

build:  ## wheel + sdist into dist/ (release wheels are built by CI)
	maturin build --release --locked --out dist
	maturin sdist --out dist

clean:  ## remove build and tool caches
	rm -rf dist target htmlcov .mypy_cache .ruff_cache .pytest_cache .coverage
	find . -name __pycache__ -not -path "./.git/*" -prune -exec rm -rf {} +
