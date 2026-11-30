## Запуск с нуля

1. Установите `uv`: [https://docs.astral.sh/uv/](https://docs.astral.sh/uv/)
2. Клонируйте репозиторий и поставьте зависимости:

```bash
git clone https://github.com/ahiehe/hzs-back-template.git
cd hzs-back-template
uv sync
```

3. Создайте `.env` на основе `.env.example` и заполните переменные окружения.
4. Запустите сервер:

```bash
uv run uvicorn app.main:app --reload
```