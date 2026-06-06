# module_db

Unified Data Hub service for metaproject pipeline state.

## Stack

- FastAPI
- SQLAlchemy 2.0
- SQLite with WAL and busy timeout
- Alembic
- sqladmin
- Pydantic v2
- pytest

## Run

```bash
python -m pip install -r requirements.txt
make migrate
make run
```

API docs: http://localhost:8000/docs

Admin: http://localhost:8000/admin

## Configuration

Copy `.env.example` to `.env` or set environment variables directly. `API_TOKEN` is the exception: it is read only from the process environment, not from `.env`.

- `DB_URL`, default `sqlite:///data/metaproject.db`
- `APP_HOST`, default `127.0.0.1`
- `APP_PORT`, default `8000`
- `API_TOKEN`, optional shared secret for write endpoints via `X-API-Token`; export it in the process environment
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `ADMIN_SECRET_KEY`
- `SQLITE_BUSY_TIMEOUT_MS`

## Test

```bash
make test
```

## Как сгенерировать API_TOKEN

Криптостойким способом — модулем `secrets` (не `random` и не `uuid4`: первый предсказуем, второй про идентичность, а не про секреты):

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

To enable write-token auth:

```bash
export API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
```
