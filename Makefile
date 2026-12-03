SHELL = /bin/bash

# Extra arguments of the perf measurement, e.g. PERF_ARGS="--samples 1000 --diff-commit 4baf8ce"
PERF_ARGS ?=

.PHONY: acceptance pylint flake8 mypy black-check test perf

acceptance: pylint flake8 mypy black-check

pylint:
	pipenv run pylint src tests perf

flake8:
	pipenv run flake8 .

mypy:
	pipenv run mypy .

black-check:
	pipenv run black --check --line-length 120 .

test:
	pipenv run pytest

perf:
	pipenv run python -m perf.measure $(PERF_ARGS)
