.PHONY: setup lint format test check migrate run worker housekeeping

PYTHON ?= python3.13

setup:
	cd backend && $(PYTHON) -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

lint:
	cd backend && .venv/bin/ruff check .

format:
	cd backend && .venv/bin/ruff format . && .venv/bin/ruff check --fix .

test:
	cd backend && .venv/bin/python -m pytest

check:
	cd backend && .venv/bin/python manage.py check

migrate:
	cd backend && .venv/bin/python manage.py migrate

run:
	cd backend && .venv/bin/python manage.py runserver

worker:
	cd backend && .venv/bin/python manage.py probe_worker

housekeeping:
	cd backend && .venv/bin/python manage.py housekeeping
