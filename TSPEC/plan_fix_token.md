
## План фикса

Цель: `API_TOKEN` берётся **только** из `os.getenv`, всё остальное — из локального `.env` (как сейчас, через `env_file=".env"`). Минимальный blast radius — `settings.api_token` остаётся доступным, поэтому `deps.py` не трогаем.

**1. `app/config.py` — убрать `api_token` из полей, заменить property на `os.getenv`.**

Удалить строку поля:
```python
api_token: str | None = Field(default=None, validation_alias="API_TOKEN")
```
Добавить `import os` сверху и property в класс (после `model_config`):
```python
    @property
    def api_token(self) -> str | None:
        """Секрет: только из реального окружения, не из .env."""
        return os.getenv("API_TOKEN")
```
Почему так: убрав поле, мы лишаем pydantic-settings возможности подтянуть `API_TOKEN` из `.env`-файла; при `extra="ignore"` стрэй-переменная просто игнорируется. Property читает живой `os.getenv`, а вызовы `settings.api_token` в `deps.py` продолжают работать без изменений.

**2. `.env.example` — убрать `API_TOKEN`, оставить подсказку.**

Удалить строку `API_TOKEN=` и заменить комментарием, чтобы файл не вводил в заблуждение (значение из `.env` теперь не читается):
```bash
# API_TOKEN здесь НЕ читается — экспортируй в окружении:
#   export API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

**3. `tests/test_api.py` — починить фикстуру (иначе auth-тесты молча сломаются).**

Сейчас фикстура передаёт `API_TOKEN="secret"` в `Settings(...)`. После фикса это поле игнорируется → `settings.api_token` вернёт `None` → `require_write_token` пропустит проверку → `test_write_auth_and_project_idempotency` упадёт (ждёт `401`, получит `201`). Чинится через `monkeypatch.setenv`:
```python
@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    settings = Settings(
        DB_URL=f"sqlite:///{tmp_path / 'test.db'}",
        ADMIN_USERNAME="admin",
        ADMIN_PASSWORD="admin",
        ADMIN_SECRET_KEY="test-secret",
    )
    ...
```
То есть просто убрать `API_TOKEN="secret"` из вызова `Settings(...)` и выставить его через `monkeypatch.setenv` (он сам откатит после теста).

**4. `README.md` — в разделе Configuration уточнить, что `API_TOKEN` приходит из окружения (не из `.env`), и дать команду генерации из ответа выше.**

---

Порядок проверки после правок: `make migrate` → `make test` (все auth/idempotency-тесты зелёные) → `export API_TOKEN=...` → `make run`, и `POST` без заголовка должен давать `401`, с верным `X-API-Token` — проходить.
