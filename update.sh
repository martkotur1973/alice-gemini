#!/bin/bash
# Обновление alice-gemini без затирания /etc/alice-gemini/alice.env.
#   sudo bash update.sh
#   sudo bash update.sh --check
#   sudo bash update.sh --rollback
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "!! запускайте от root: sudo bash update.sh"; exit 1; }

APP=/opt/alice-gemini
ENVF=/etc/alice-gemini/alice.env
UNIT=/etc/systemd/system/alice-gemini.service
B=/var/backups/alice-gemini
PY="$APP/venv/bin/python"

write_nginx_snippet() {
  local envf="${1:-}"
  python3 - nginx-alice.location.conf /etc/nginx/snippets/alice-gemini-location.conf "$envf" <<'PY'
import re, sys

tpl_path, out_path = sys.argv[1], sys.argv[2]
env_path = sys.argv[3] if len(sys.argv) > 3 else ""

SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

def normalize_webhook_path(raw):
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
        if not SEGMENT_RE.match(seg):
            raise ValueError(
                f"invalid ALICE_WEBHOOK_PATH segment {seg!r}: "
                "use ASCII letters, digits, _, -, . only"
            )
    return s

raw = ""
if env_path:
    try:
        for line in open(env_path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == "ALICE_WEBHOOK_PATH":
                raw = val.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass

try:
    path = normalize_webhook_path(raw)
except ValueError as exc:
    print(f"!! {exc}", file=sys.stderr)
    sys.exit(1)

tpl = open(tpl_path, encoding="utf-8").read()
open(out_path, "w", encoding="utf-8").write(tpl.replace("__ALICE_WEBHOOK_PATH__", path))
print(f"== nginx snippet: webhook path {path}")
PY
}

[ -f "$APP/app/main.py" ] || { echo "!! alice-gemini не установлена — sudo bash install.sh"; exit 1; }
[ -x "$PY" ] || { echo "!! нет $PY"; exit 1; }

health() {
  local i
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    systemctl is-active --quiet alice-gemini && curl -fsS -m 2 http://127.0.0.1:8765/health >/dev/null && return 0
    sleep 1
  done
  return 1
}

restore() {
  local src="$1"
  echo "== откат из $src"
  [ -f "$src/main.py" ] && install -m 640 -o alice-gemini -g alice-gemini "$src/main.py" "$APP/app/main.py"
  [ -f "$src/requirements.txt" ] && install -m 644 "$src/requirements.txt" "$APP/requirements.txt"
  [ -f "$src/alice-gemini.service" ] && install -m 644 "$src/alice-gemini.service" "$UNIT"
  if [ -f "$src/requirements.txt" ]; then
    sudo -u alice-gemini "$APP/venv/bin/pip" install -r "$APP/requirements.txt"
  fi
  systemctl daemon-reload
  systemctl restart alice-gemini
  if health; then
    echo "== после отката служба отвечает, версия $($PY "$APP/app/main.py" --version)"
  else
    echo "!! после отката служба не отвечает"
    journalctl -u alice-gemini -n 40 --no-pager || true
    return 1
  fi
}

if [ "${1:-}" = "--rollback" ]; then
  last=$(ls -1d "$B"/*/ 2>/dev/null | sort | tail -1 || true)
  [ -n "${last:-}" ] || { echo "!! резервных копий в $B нет"; exit 1; }
  restore "${last%/}"
  exit 0
fi

OLD=$($PY "$APP/app/main.py" --version 2>/dev/null || echo "?")
NEW=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/main.py | head -1)
echo "== alice-gemini $OLD → $NEW"
if [ "${1:-}" = "--check" ]; then
  cmp -s app/main.py "$APP/app/main.py" && echo "   = app/main.py" || echo "   ≠ app/main.py"
  cmp -s alice-gemini.service "$UNIT" && echo "   = alice-gemini.service" || echo "   ≠ alice-gemini.service"
  echo "   alice.env не сравнивается и не затирается"
  exit 0
fi

[ -f app/main.py ] || { echo "!! нет app/main.py"; exit 1; }
python3 -m py_compile app/main.py

D="$B/$(date +%Y%m%d-%H%M%S)"
install -d -m 700 "$D"
cp -a "$APP/app/main.py" "$D/main.py"
[ -f "$APP/requirements.txt" ] && cp -a "$APP/requirements.txt" "$D/requirements.txt"
[ -f "$UNIT" ] && cp -a "$UNIT" "$D/alice-gemini.service"
# env копируем в резерв только как файл отката прав, update его обратно не пишет
[ -f "$ENVF" ] && cp -a "$ENVF" "$D/alice.env"
ls -1d "$B"/*/ 2>/dev/null | sort | head -n -10 | xargs -r rm -rf
echo "== копия $D"

# Новые ключи верхнего уровня — пустыми, существующие значения не трогаем.
if [ -f alice.env.example ] && [ -f "$ENVF" ]; then
  while IFS= read -r line; do
    case "$line" in
      ''|\#*) continue ;;
    esac
    key=${line%%=*}
    grep -q "^${key}=" "$ENVF" && continue
    printf '%s=\n' "$key" >> "$ENVF"
    echo "== в alice.env добавлен пустой ключ $key"
  done < alice.env.example
  chown root:alice-gemini "$ENVF"
  chmod 640 "$ENVF"
fi

install -m 640 -o alice-gemini -g alice-gemini app/main.py "$APP/app/main.py"
install -m 644 requirements.txt "$APP/requirements.txt"
install -m 644 alice-gemini.service "$UNIT"
install -d -m 755 /etc/nginx/snippets
write_nginx_snippet "$ENVF"
for f in INSTALL.md CHANGELOG.md CONTEXT.md CONSTRAINTS.md update.sh install.sh; do
  [ -f "$f" ] && install -m 644 "$f" "$APP/"
done

echo "== зависимости"
sudo -u alice-gemini "$APP/venv/bin/pip" install -r requirements.txt

if ! "$PY" - "$ENVF" <<'PY'
import sys
need = ("GEMINI_API_KEY", "GROQ_API_KEY")
found = {}
for line in open(sys.argv[1], encoding="utf-8"):
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, val = line.split("=", 1)
    found[key] = val.strip().strip('"').strip("'")
missing = [k for k in need if not found.get(k) or found[k].startswith("ВАШ_")]
if missing:
    print("!! нет ключей в alice.env: " + ", ".join(missing))
    sys.exit(1)
print("== alice.env: обязательные ключи заданы")
PY
then
  echo "!! проверка не прошла — откат"
  restore "$D"
  exit 1
fi

systemctl daemon-reload
systemctl restart alice-gemini
if ! health; then
  echo "!! служба не отвечает — откат"
  journalctl -u alice-gemini -n 40 --no-pager || true
  restore "$D"
  exit 1
fi
echo "== обновление завершено: $($PY "$APP/app/main.py" --version)"
echo "== откат: sudo $APP/update.sh --rollback"
echo "! nginx не перезагружался. Фрагмент обновлён: /etc/nginx/snippets/alice-gemini-location.conf"
echo "   путь из ALICE_WEBHOOK_PATH в alice.env; после смены пути: systemctl restart alice-gemini,"
echo "   nginx -t && systemctl reload nginx, обновите URL в Яндекс Диалогах"
