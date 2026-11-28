# Convenience targets; each one is idempotent.
PYTHON ?= python

.PHONY: install migrate seed run test evidence shots all clean

install:
	$(PYTHON) -m pip install -r requirements-dev.txt

migrate:
	$(PYTHON) -m alembic upgrade head

seed:
	$(PYTHON) -m app.cli.seed

run:
	$(PYTHON) -m uvicorn app.main:app --reload --port 8000

test:
	$(PYTHON) -m pytest

evidence:
	$(PYTHON) tools/make_evidence.py

shots:
	$(PYTHON) tools/capture_openapi.py

all: migrate seed evidence shots test

clean:
	rm -rf .local .pytest_cache
