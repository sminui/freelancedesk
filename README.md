# FreelanceDesk

Сервис для фрилансера: ведение заказов, этапов и оплаты. LLM разбирает ТЗ заказчика на этапы, часы, риски и вопросы клиенту; результат применяется только после подтверждения.

Стек: Python, FastAPI, SQLAlchemy, SQLite (локально) / PostgreSQL (Docker), HTML/JS, pytest, Docker Compose, GitHub Actions.

## Запуск локально

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env      # для проверки без ключа поставить LLM_MODE=mock
    uvicorn app.main:app --reload --env-file .env

Открыть http://127.0.0.1:8000/ (интерфейс) или /docs (Swagger).

## Запуск в Docker

    docker compose up --build

Проверка: http://127.0.0.1:8000/api/health должен вернуть "database":"postgresql".

## Тесты

    pytest -v

## LLM

Ключ задаётся только в .env (LLM_API_URL, LLM_API_KEY, LLM_MODEL), в репозиторий не попадает. В режиме LLM_MODE=mock возвращается заранее заданный ответ, он используется в тестах. Скриншоты в docs/screenshots сделаны в режиме mock.
