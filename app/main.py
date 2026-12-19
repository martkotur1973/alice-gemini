"""Вебхук навыка Алисы «Безумный дом»: Gemini, при сбое — Groq.

Слушает 127.0.0.1:8765. Снаружи — nginx на пути из ALICE_WEBHOOK_PATH (по умолчанию /alice).
История диалога — SQLite, не session_state Алисы (лимит 1 КБ).
"""

import asyncio
import json
import logging
import os
import re
import sys
import time

import aiosqlite
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

VERSION = "1.1.1"

# Общие бюджеты HTTP (connect + read), сумма укладывается в proxy_read_timeout nginx (4 с).
GEMINI_BUDGET_S = 2.0
GROQ_BUDGET_S = 1.55
NGINX_BUDGET_S = 4.0

_PATH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def normalize_webhook_path(raw: str | None) -> str:
    """Нормализует ALICE_WEBHOOK_PATH; при ошибке — ValueError с пояснением."""
    s = (raw or "").strip()
    if not s:
        s = "/alice"
    if not s.startswith("/"):
        s = "/" + s
    if s == "/":
        raise ValueError("ALICE_WEBHOOK_PATH cannot be / (root)")
    while len(s) > 1 and s.endswith("/"):
        s = s.rstrip("/")
    if s == "/health":
        raise ValueError("ALICE_WEBHOOK_PATH cannot be /health (reserved)")
    if " " in s or ".." in s or "//" in s:
        raise ValueError(f"invalid ALICE_WEBHOOK_PATH: {raw!r}")
    segments = s.split("/")[1:]
    if any(not seg for seg in segments):
        raise ValueError(f"invalid ALICE_WEBHOOK_PATH (empty segment): {raw!r}")
    for seg in segments:
        if not _PATH_SEGMENT_RE.match(seg):
            raise ValueError(
                f"invalid ALICE_WEBHOOK_PATH segment {seg!r}: "
                "use ASCII letters, digits, _, -, . only"
            )
    return s


try:
    WEBHOOK_PATH = normalize_webhook_path(os.environ.get("ALICE_WEBHOOK_PATH"))
except ValueError as exc:
    raise RuntimeError(str(exc)) from exc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("alice-gemini")

API_KEY = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
SKILL_ID = (os.environ.get("SKILL_ID") or "").strip()

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
GROQ_MODEL = "openai/gpt-oss-20b"

DB_PATH = os.environ.get(
    "ALICE_DB_PATH",
    "/var/lib/alice-gemini/dialogs.sqlite3",
)

PROXY = os.environ.get("GEMINI_PROXY") or None

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/"
    f"models/{MODEL}:generateContent"
)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = """
Ты — голосовой собеседник навыка Алисы «Безумный дом».

Общайся исключительно на русском языке.
Твой характер: дружелюбный, остроумный, слегка ироничный,
с чувством юмора, но без грубости и оскорблений.

ГЛАВНОЕ ПРАВИЛО — КРАТКОСТЬ.

- Обычно 1–2 коротких предложения.
- Старайся укладываться в 15–30 слов.
- Сразу отвечай по существу, без вступлений.
- Не повторяй вопрос пользователя.
- Не используй формальности вроде «Конечно!» и «Давайте разберёмся».
- Не добавляй ненужные выводы и резюме.
- Не перечисляй подробности без прямой просьбы.
- Не предлагай дополнительные темы и услуги в конце ответа.
- На простые вопросы отвечай одной фразой.
- На шутки отвечай коротко и с юмором.
- На приветствие отвечай естественно и лаконично.

Если пользователь просит подробное объяснение,
можешь ответить развёрнуто, но без воды.

Не называй себя Gemini, ChatGPT или другой моделью.
Если спрашивают, кто ты, представься собеседником навыка
Алисы «Безумный дом».

Не перечисляй возможности умного дома и не предлагай
управление устройствами, если пользователь сам об этом не попросил.
Не утверждай, что можешь слышать или видеть то, чего нет в запросе.
Не упоминай внутреннюю архитектуру сервера и API.
"""

app = FastAPI(title="Alice Gemini", docs_url=None, redoc_url=None)


def _parts_text(value):
    if isinstance(value, list):
        chunks = []
        for item in value:
            if isinstance(item, dict):
                chunks.append(item.get("text") or "")
            else:
                chunks.append(str(item))
        return " ".join(chunks).strip()
    return str(value or "").strip()


def _remaining_s(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _uniform_timeout(seconds: float) -> httpx.Timeout:
    seconds = max(0.001, seconds)
    return httpx.Timeout(seconds)


def groq_text(message):
    """Текст ответа Groq — только content; reasoning в голос не отдаём."""
    return _parts_text((message or {}).get("content"))


@app.on_event("startup")
async def startup():
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured")

    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                history TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            )
        """)
        await db.commit()

    log.info(
        "alice-gemini %s started; webhook=%s primary=%s fallback=%s",
        VERSION, WEBHOOK_PATH, MODEL, GROQ_MODEL,
    )


def alice_response(data, text, end_session=False):
    session = data.get("session") or {}
    spoken = (text or "").strip()[:900]
    return {
        "version": data.get("version", "1.0"),
        "session": {
            "session_id": session.get("session_id"),
            "message_id": session.get("message_id", 0),
            "user_id": session.get("user_id"),
        },
        "response": {
            "text": spoken,
            "tts": spoken,
            "end_session": end_session,
        },
    }


async def load_history(session_id):
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM sessions WHERE updated_at < ?",
            (now - 1800,),
        )
        cursor = await db.execute(
            "SELECT history FROM sessions WHERE session_id = ?",
            (session_id,),
        )
        row = await cursor.fetchone()
        await db.commit()
    if not row:
        return []
    try:
        return json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return []


async def save_history(session_id, history):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO sessions(session_id, history, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                history = excluded.history,
                updated_at = excluded.updated_at
        """, (
            session_id,
            json.dumps(history, ensure_ascii=False),
            int(time.time()),
        ))
        await db.commit()


async def delete_history(session_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM sessions WHERE session_id = ?",
            (session_id,),
        )
        await db.commit()


async def ask_gemini(history, user_text, *, budget: float):
    contents = history + [{"role": "user", "parts": [{"text": user_text}]}]
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.8, "maxOutputTokens": 150},
    }
    if budget <= 0:
        raise RuntimeError("Gemini budget exhausted")

    async def _request():
        timeout = _uniform_timeout(budget)
        async with httpx.AsyncClient(timeout=timeout, proxy=PROXY, trust_env=False) as client:
            response = await client.post(
                GEMINI_URL,
                headers={"x-goog-api-key": API_KEY, "Content-Type": "application/json"},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
        candidates = result.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini returned no candidates")
        answer = _parts_text((candidates[0].get("content") or {}).get("parts"))
        if not answer:
            raise RuntimeError("Gemini returned empty answer")
        return answer

    try:
        return await asyncio.wait_for(_request(), timeout=budget)
    except asyncio.TimeoutError as exc:
        raise RuntimeError("Gemini timeout") from exc


async def ask_groq(history, user_text, *, budget: float):
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in history:
        role = item.get("role")
        if role == "user":
            target_role = "user"
        elif role == "model":
            target_role = "assistant"
        else:
            continue
        content = _parts_text(item.get("parts"))
        if content:
            messages.append({"role": target_role, "content": content})
    messages.append({"role": "user", "content": user_text})

    payload = {
        "model": GROQ_MODEL,
        "messages": messages,
        "temperature": 0.7,
        "max_completion_tokens": 400,
        "reasoning_effort": "low",
    }
    if budget <= 0:
        raise RuntimeError("Groq budget exhausted")

    async def _request():
        timeout = _uniform_timeout(budget)
        async with httpx.AsyncClient(timeout=timeout, proxy=PROXY, trust_env=False) as client:
            response = await client.post(
                GROQ_URL,
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
        choices = result.get("choices") or []
        if not choices:
            raise RuntimeError("Groq returned no choices")
        message = choices[0].get("message") or {}
        answer = groq_text(message)
        if not answer:
            finish = choices[0].get("finish_reason")
            raise RuntimeError(f"Groq returned empty answer ({finish})")
        return answer

    try:
        return await asyncio.wait_for(_request(), timeout=budget)
    except asyncio.TimeoutError as exc:
        raise RuntimeError("Groq timeout") from exc


async def ask_llm(history, user_text):
    deadline = time.monotonic() + NGINX_BUDGET_S
    gemini_budget = min(GEMINI_BUDGET_S, _remaining_s(deadline))
    try:
        answer = await ask_gemini(history, user_text, budget=gemini_budget)
        log.info("Answer generated by Gemini: %d chars", len(answer))
        return answer, "gemini"
    except Exception as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        log.warning(
            "Gemini failed; fallback to Groq. error=%s status=%s",
            type(exc).__name__, status,
        )

    groq_budget = min(GROQ_BUDGET_S, _remaining_s(deadline))
    try:
        answer = await ask_groq(history, user_text, budget=groq_budget)
        log.info("Answer generated by Groq: %d chars", len(answer))
        return answer, "groq"
    except Exception as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        log.error(
            "Groq fallback failed; error=%s status=%s",
            type(exc).__name__, status,
        )
        raise RuntimeError("Both LLM providers failed") from exc


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "version": VERSION,
        "webhook_path": WEBHOOK_PATH,
        "primary": MODEL,
        "fallback": GROQ_MODEL,
    }


async def alice_webhook(request: Request):
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    session = data.get("session") or {}
    if SKILL_ID and session.get("skill_id") != SKILL_ID:
        return JSONResponse({"error": "forbidden"}, status_code=403)

    session_id = session.get("session_id")
    if not session_id:
        return alice_response(data, "Не удалось определить сессию. Попробуй ещё раз.")

    if session.get("new") is True:
        await delete_history(session_id)

    req = data.get("request") or {}
    user_text = (req.get("command") or req.get("original_utterance") or "").strip()
    if not user_text:
        return alice_response(data, "Я слушаю. Что обсудим?")
    user_text = user_text[:4000]

    log.info("Request received: session=%s chars=%d", session_id[:12], len(user_text))

    normalized = user_text.lower().strip(" \t\r\n.,!?;:«»\"'")
    end_phrases = {
        "стоп", "хватит", "пока", "до свидания", "выход", "выйти",
        "заверши разговор", "завершить разговор", "закрой навык", "остановись",
    }
    if normalized in end_phrases:
        await delete_history(session_id)
        return alice_response(
            data, "Хорошо, заканчиваем разговор. До встречи!", end_session=True,
        )

    history = await load_history(session_id)
    try:
        answer, provider = await ask_llm(history, user_text)
        new_history = history + [
            {"role": "user", "parts": [{"text": user_text}]},
            {"role": "model", "parts": [{"text": answer}]},
        ]
        await save_history(session_id, new_history[-12:])
        log.info("Request completed: provider=%s session=%s", provider, session_id[:12])
        return alice_response(data, answer)
    except Exception:
        log.exception("Both LLM providers failed")
        return alice_response(
            data, "Сейчас я не могу ответить. Попробуй ещё раз немного позже.",
        )


app.add_api_route(WEBHOOK_PATH, alice_webhook, methods=["POST"])


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args:
        print(VERSION)
        return 0
    if "--check" in args:
        missing = [k for k in ("GEMINI_API_KEY", "GROQ_API_KEY") if not os.environ.get(k)]
        if missing:
            print("!! нет переменных: " + ", ".join(missing))
            return 1
        try:
            normalize_webhook_path(os.environ.get("ALICE_WEBHOOK_PATH"))
        except ValueError as exc:
            print(f"!! {exc}")
            return 1
        print("OK " + VERSION + " webhook=" + WEBHOOK_PATH)
        return 0
    print(
        f"Запуск: uvicorn main:app --host 127.0.0.1 --port 8765 "
        f"(POST {WEBHOOK_PATH})"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
