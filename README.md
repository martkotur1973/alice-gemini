# Навык Gemini/Groq для Алисы

**Версия:** `1.0.0`  
Изменения — [`CHANGELOG.md`](CHANGELOG.md).  
Состояние — [`CONTEXT.md`](CONTEXT.md), установка — [`INSTALL.md`](INSTALL.md), ограничения — [`CONSTRAINTS.md`](CONSTRAINTS.md).

Приватный вебхук навыка Яндекс Алисы: основная модель **Gemini**, при таймауте или ошибке — тот же вопрос уходит в **Groq**. Служба слушает только `127.0.0.1`, снаружи — HTTPS через nginx.

Документация только на русском. Репозиторий **приватный**.

## Возможности

- Вебхук `POST /alice` в формате Яндекс Диалогов
- Gemini как основная модель, Groq как резерв (бюджет ответа под лимит Алисы ~4,5 с)
- История диалога в SQLite (не в `session_state` Алисы)
- Фразы «стоп», «хватит», «пока», «выход» завершают навык и очищают историю
- Необязательная проверка `SKILL_ID`
- Установка и обновление через `install.sh` / `update.sh` с откатом

## Требования

| Компонент | Зачем |
|---|---|
| Ubuntu/Debian, **Python 3.11+** | служба |
| **nginx** с уже настроенным HTTPS (свой домен) | проксирование `/alice` |
| Ключи **Gemini** и **Groq** | модели |
| Аккаунт [Яндекс Диалогов](https://dialogs.yandex.ru/) | навык Алисы |

## Установка с GitHub

Репозиторий: [martkotur1973/alice-gemini](https://github.com/martkotur1973/alice-gemini). Тег: `v1.0.0`.

```bash
git clone --branch v1.0.0 --depth 1 https://github.com/martkotur1973/alice-gemini.git
cd alice-gemini
sudo bash install.sh
```

Пока в `/etc/alice-gemini/alice.env` стоят заглушки, служба не стартует. Получите ключи и настройте навык по инструкциям ниже, затем снова `sudo bash install.sh`.

Альтернатива — архив релиза:

```bash
curl -fsSL -o alice-gemini.tgz \
  https://github.com/martkotur1973/alice-gemini/archive/refs/tags/v1.0.0.tar.gz
tar -xzf alice-gemini.tgz && cd alice-gemini-1.0.0
sudo bash install.sh
```

## Документация

- [INSTALL.md](INSTALL.md) — установка, nginx, обновление и откат
- [docs/API-KEYS.md](docs/API-KEYS.md) — получение ключей Gemini и Groq
- [docs/YANDEX-SKILL.md](docs/YANDEX-SKILL.md) — создание и настройка навыка в Диалогах
- [CHANGELOG.md](CHANGELOG.md) · [CONSTRAINTS.md](CONSTRAINTS.md) · [CONTEXT.md](CONTEXT.md)

## После установки

```bash
# Журнал службы
journalctl -u alice-gemini -f

# Проверка
curl -fsS http://127.0.0.1:8765/health
sudo python3 /opt/alice-gemini/app/main.py --version

# Обновление из текущего клона
sudo bash update.sh

# Откат к предыдущей копии кода
sudo bash update.sh --rollback
```

## Структура

```
alice-gemini/
  app/main.py
  install.sh, update.sh
  alice-gemini.service, alice.env.example
  nginx-alice.location.conf
  docs/  (API-KEYS, YANDEX-SKILL)
  tests/
```

## Безопасность

- Служба только на `127.0.0.1:8765` — наружу не публиковать
- Секреты только в `/etc/alice-gemini/alice.env` (640, `root:alice-gemini`)
- В репозитории и архивах нет реальных ключей
- nginx: `location = /alice`, только POST, тело до 32 КБ

Версия: **1.0.0**.
