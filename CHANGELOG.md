# CHANGELOG — Навык Gemini/Groq для Алисы

Единый накопительный журнал (новые записи сверху).

## 1.0.0 — 08.12.2026 (пакет GitHub 15.12.2026)

Основа: рабочий код вебхука Алисы (Gemini + резерв Groq). Первый полный билд и первая публикация в приватный GitHub.

### Что изменилось

- Номер `VERSION = "1.0.0"`, ключи `--version` и `/health` с полем `version`.
- Пустой `content` Groq (модель `openai/gpt-oss-20b`) больше не считается полным провалом: если текст лежит в `reasoning` / `reasoning_content`, в голос берётся последняя строка. В запрос добавлены `reasoning_effort: low` и `max_completion_tokens: 400`.
- `session.new` очищает историю до проверки пустой фразы.
- Необязательный `SKILL_ID`: пустой не меняет доступ.
- В ответ Алисе добавлено поле `tts`, совпадающее с `text`.
- Состав пакета: `install.sh`, `update.sh` (`--check`, `--rollback`, копии в `/var/backups/alice-gemini`, не больше 10), шаблон `alice.env.example`, юнит, фрагмент nginx, CONTEXT, CONSTRAINTS, INSTALL, инструкции по API и навыку.

### Что не менялось

- Порт `127.0.0.1:8765`, пользователь `alice-gemini`, путь базы, стиль промпта навыка.
- Таймауты Gemini 2 с и Groq 1,55 с. Прокси тот же `GEMINI_PROXY` для обоих.
- Значения в `alice.env` обновление не переписывает.
- Боевой конфиг nginx установщик не трогает.

### Как обновить и откатить

Из клона / распакованного каталога: `sudo bash update.sh`.  
Откат: `sudo bash /opt/alice-gemini/update.sh --rollback` или `sudo bash update.sh --rollback` из каталога со скриптом.

### Проверено

- `python -m py_compile` и `tests/test_groq_text.py` на машине сборки.

### Не проверено в этом пакете

- Живой ответ навыка в приложении Алисы на конкретном стенде владельца после клона с GitHub.
- Поведение при пустом `GEMINI_PROXY` и при socks-прокси заново не гонялось (в venv socks есть, зависимость `httpx[socks]`).
