.PHONY: setup lint format test check migrate run worker housekeeping

setup:
	cd backend && uv sync

lint:
	cd backend && uv run ruff check .

format:
	cd backend && uv run ruff format . && uv run ruff check --fix .

test:
	cd backend && uv run pytest

check:
	cd backend && uv run python manage.py check

migrate:
	cd backend && uv run python manage.py migrate

run:
	cd backend && uv run python manage.py runserver

worker:
	cd backend && uv run python manage.py probe_worker

housekeeping:
	cd backend && uv run python manage.py housekeeping
