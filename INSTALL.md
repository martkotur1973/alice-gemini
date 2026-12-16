# Навык Gemini/Groq для Алисы — установка и эксплуатация

Вебхук навыка Яндекс Алисы: Gemini → при сбое Groq. Слушает `127.0.0.1:8765`, снаружи — ваш nginx на HTTPS.

Ключи API: [docs/API-KEYS.md](docs/API-KEYS.md).  
Настройка навыка в Диалогах: [docs/YANDEX-SKILL.md](docs/YANDEX-SKILL.md).

## 1. Установка

Нужно: Ubuntu/Debian, Python 3.11+, nginx с уже работающим HTTPS на вашем домене.

```bash
sudo bash install.sh
```

Установщик:

1. Создаёт пользователя `alice-gemini`, каталоги `/opt/alice-gemini`, `/var/lib/alice-gemini`, `/etc/alice-gemini`.
2. Ставит venv и зависимости из `requirements.txt`.
3. Копирует код и юнит systemd; генерирует фрагмент nginx в `/etc/nginx/snippets/alice-gemini-location.conf` по `ALICE_WEBHOOK_PATH` (по умолчанию `/alice`).
4. Если `/etc/alice-gemini/alice.env` ещё нет — создаёт из шаблона и **выходит**: впишите ключи, затем снова `sudo bash install.sh`.
5. Проверяет, что в `alice.env` заданы `GEMINI_API_KEY` и `GROQ_API_KEY` (не заглушки `ВАШ_…`).
6. Включает и запускает службу `alice-gemini`, ждёт ответ `/health`.

Уже стоит — повторный `install.sh` вызывает `update.sh` (значения в `alice.env` не затираются).

### Быстрый порядок

1. `sudo bash install.sh` — создаст шаблон env.
2. Получите ключи ([docs/API-KEYS.md](docs/API-KEYS.md)) и впишите их в `/etc/alice-gemini/alice.env`.
3. Снова `sudo bash install.sh`.
4. Подключите фрагмент nginx (раздел 2).
5. Создайте навык в Диалогах ([docs/YANDEX-SKILL.md](docs/YANDEX-SKILL.md)).

## 2. nginx

Установщик **не** правит боевой `server` на 443 и **не** перезагружает nginx. Фрагмент генерируется в:

`/etc/nginx/snippets/alice-gemini-location.conf`

Путь берётся из `ALICE_WEBHOOK_PATH` в `alice.env` (шаблон `nginx-alice.location.conf` содержит плейсхолдер).

В нужный `server { listen 443 … }` добавьте, например:

```nginx
include /etc/nginx/snippets/alice-gemini-location.conf;
```

Если у вас нет `proxy_protocol`, замените в фрагменте `$proxy_protocol_addr` на `$remote_addr` (или на свой заголовок реального IP).

Проверка:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Снаружи вебхук: `https://ВАШ_ДОМЕН` + путь из `ALICE_WEBHOOK_PATH` (по умолчанию `/alice`, только POST).
После смены пути: `sudo bash update.sh` (или `install.sh`), `systemctl restart alice-gemini`, `nginx -t && reload`, новый URL в Диалогах.

## 3. Конфигурация (`alice.env`)

Файл: `/etc/alice-gemini/alice.env`, права **640**, владелец `root:alice-gemini`.

| Переменная | Смысл |
|---|---|
| `GEMINI_API_KEY` | ключ Google AI Studio / Gemini |
| `GROQ_API_KEY` | ключ Groq Cloud |
| `GEMINI_MODEL` | модель Gemini (по умолчанию `gemini-3.1-flash-lite`) |
| `GEMINI_PROXY` | исходящий прокси для Gemini и Groq (пусто — без прокси) |
| `ALICE_DB_PATH` | путь к SQLite (по умолчанию `/var/lib/alice-gemini/dialogs.sqlite3`) |
| `ALICE_WEBHOOK_PATH` | URL-путь POST-вебхука (пусто → `/alice`); совпадает с nginx `location` и URL в Диалогах |
| `SKILL_ID` | необязательный id навыка; пусто — проверка выключена |

После правки env:

```bash
sudo systemctl restart alice-gemini
```

## 4. Обновление и откат

```bash
sudo bash update.sh
sudo bash update.sh --rollback
```

`update.sh` копирует код в `/var/backups/alice-gemini/` (не больше 10 копий), не меняет значения в `alice.env`, дописывает только отсутствующие ключи пустыми, проверяет ключи, перезапускает службу; при сбое откатывает код.

## 5. Проверки

```bash
curl -fsS http://127.0.0.1:8765/health
sudo python3 /opt/alice-gemini/app/main.py --version
systemctl is-active alice-gemini
journalctl -u alice-gemini -f
```

## 6. Типичные проблемы

| Симптом | Что сделать |
|---|---|
| Служба не стартует | заглушки в `alice.env`; смотрите `journalctl -u alice-gemini -n 50` |
| Gemini 503 / таймаут | ожидаемо при перегрузе; должен ответить Groq |
| Алиса: «навык не отвечает» | `ALICE_WEBHOOK_PATH`, nginx `location` и URL в Диалогах совпадают; `nginx -t`, таймауты proxy ≤ 4 с |
| Нет ответа с российского IP у Gemini | VPS вне ограничения или задайте `GEMINI_PROXY` |
