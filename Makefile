.PHONY: run test migrate revision

run:
	uvicorn app.main:app --reload --host $${APP_HOST:-127.0.0.1} --port $${APP_PORT:-8000}

test:
	python -m pytest

migrate:
	alembic upgrade head

revision:
	alembic revision --autogenerate -m "$${msg:-schema change}"
