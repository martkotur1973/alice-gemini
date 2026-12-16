#!/bin/bash
# Первая установка alice-gemini 1.1.0 на N50.
#   sudo bash install.sh
# Если служба уже стоит — запускается update.sh (alice.env не затирается).
# Блок nginx 443 установщик не меняет: фрагмент кладётся в snippets.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "!! запускайте от root: sudo bash install.sh"; exit 1; }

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

for f in app/main.py requirements.txt alice-gemini.service alice.env.example update.sh nginx-alice.location.conf; do
  [ -f "$f" ] || { echo "!! нет файла $f — запускайте из распакованного архива"; exit 1; }
done

if [ -f /opt/alice-gemini/app/main.py ] && [ -f /etc/alice-gemini/alice.env ]; then
  echo "== alice-gemini уже установлена — обновление"
  exec bash update.sh
fi

command -v python3 >/dev/null || { echo "!! нет python3"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "!! нужен Python 3.11+"; exit 1; }
if ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
  echo "== ставлю python3-venv"
  apt-get update -qq && apt-get install -y -qq python3-venv
fi

echo "== пользователь alice-gemini"
id alice-gemini >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/alice-gemini --shell /usr/sbin/nologin alice-gemini

echo "== каталоги"
install -d -m 755 -o alice-gemini -g alice-gemini /opt/alice-gemini /opt/alice-gemini/app
install -d -m 750 -o alice-gemini -g alice-gemini /var/lib/alice-gemini
install -d -m 750 /etc/alice-gemini

if [ ! -d /opt/alice-gemini/venv ]; then
  echo "== виртуальное окружение"
  sudo -u alice-gemini python3 -m venv /opt/alice-gemini/venv
fi
echo "== зависимости"
sudo -u alice-gemini /opt/alice-gemini/venv/bin/pip install --upgrade pip
sudo -u alice-gemini /opt/alice-gemini/venv/bin/pip install -r requirements.txt

echo "== код"
install -m 640 -o alice-gemini -g alice-gemini app/main.py /opt/alice-gemini/app/main.py
install -m 644 requirements.txt /opt/alice-gemini/requirements.txt
for f in INSTALL.md CHANGELOG.md CONTEXT.md CONSTRAINTS.md update.sh install.sh; do
  install -m 644 "$f" "/opt/alice-gemini/$f"
done
install -m 644 alice-gemini.service /etc/systemd/system/alice-gemini.service
install -d -m 755 /etc/nginx/snippets

if [ ! -f /etc/alice-gemini/alice.env ]; then
  install -m 640 -o root -g alice-gemini alice.env.example /etc/alice-gemini/alice.env
  write_nginx_snippet /etc/alice-gemini/alice.env
  echo "! создан /etc/alice-gemini/alice.env из шаблона — впишите ключи и снова запустите install.sh"
  echo "! фрагмент nginx: /etc/nginx/snippets/alice-gemini-location.conf (в server 443 вручную)"
  echo "! путь вебхука: ALICE_WEBHOOK_PATH (по умолчанию /alice); после смены — restart службы и nginx -t && reload"
  exit 0
fi
chown root:alice-gemini /etc/alice-gemini/alice.env
chmod 640 /etc/alice-gemini/alice.env
write_nginx_snippet /etc/alice-gemini/alice.env

/opt/alice-gemini/venv/bin/python - /etc/alice-gemini/alice.env <<'PY'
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

echo "== служба"
systemctl daemon-reload
systemctl enable alice-gemini
systemctl restart alice-gemini
ok=0
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if systemctl is-active --quiet alice-gemini && curl -fsS -m 2 http://127.0.0.1:8765/health >/dev/null; then
    ok=1
    break
  fi
  sleep 1
done
if [ "$ok" != 1 ]; then
  echo "!! служба не отвечает"
  journalctl -u alice-gemini -n 40 --no-pager || true
  exit 1
fi
echo "== alice-gemini $(/opt/alice-gemini/venv/bin/python /opt/alice-gemini/app/main.py --version) работает"
echo "== health: $(curl -fsS -m 2 http://127.0.0.1:8765/health)"
echo "! nginx сам не перезагружался. Фрагмент: /etc/nginx/snippets/alice-gemini-location.conf"
echo "   путь из ALICE_WEBHOOK_PATH в alice.env (по умолчанию /alice)"
echo "   включите фрагмент в server 443, затем: nginx -t && systemctl reload nginx"
echo "   после смены пути обновите URL вебхука в консоли Яндекс Диалогов"
