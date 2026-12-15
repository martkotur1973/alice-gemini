# Получение API-ключей Gemini и Groq

Ключи нужны для файла `/etc/alice-gemini/alice.env`. В репозиторий и архивы **не** кладите настоящие значения — только заглушки из `alice.env.example`.

## 1. Google Gemini

1. Откройте [Google AI Studio](https://aistudio.google.com/apikey) (нужен аккаунт Google).
2. Создайте API key (или скопируйте существующий).
3. Вставьте в `alice.env`:

```bash
GEMINI_API_KEY=ваш_ключ_gemini
GEMINI_MODEL=gemini-3.1-flash-lite
```

Модель можно сменить на другую Flash/Lite из каталога AI Studio, если она доступна вашему ключу. Имя модели должно совпадать с тем, что принимает `generativelanguage.googleapis.com`.

### Ограничение по региону

С российских IP Gemini часто отвечает отказом (`User location is not supported`). Ставьте службу на VPS вне этого ограничения или задайте исходящий прокси:

```bash
GEMINI_PROXY=socks5://127.0.0.1:1080
```

Тот же прокси используется и для запросов к Groq. Переменные `HTTP_PROXY` / `HTTPS_PROXY` процесса служба **не** читает.

## 2. Groq

1. Откройте [Groq Console](https://console.groq.com/keys) и войдите.
2. Создайте API key.
3. Вставьте в `alice.env`:

```bash
GROQ_API_KEY=ваш_ключ_groq
```

Модель резерва в коде зафиксирована: `openai/gpt-oss-20b`. Отдельной переменной для смены модели Groq в `alice.env` нет.

## 3. Права на файл и перезапуск

```bash
sudo chown root:alice-gemini /etc/alice-gemini/alice.env
sudo chmod 640 /etc/alice-gemini/alice.env
sudo systemctl restart alice-gemini
curl -fsS http://127.0.0.1:8765/health
```

Пока значения начинаются с `ВАШ_` или пустые, `install.sh` / `update.sh` службу не поднимут.

## 4. Проверка без Алисы

```bash
journalctl -u alice-gemini -n 30 --no-pager
```

В журнале не пишется текст реплик — только длина запроса и имя провайдера (`gemini` / `groq`). Если Gemini не успел за 2 с, в логе обычно виден переход на Groq.
