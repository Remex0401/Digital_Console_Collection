#!/usr/bin/env bash
# Disposable Compose integration test. No host ports, deployment files or live data.
set -euo pipefail
tmp=$(mktemp -d)
export COMPOSE_PROJECT_NAME="gamevault-test-$(openssl rand -hex 8)"
export COMPOSE_FILE="compose.yaml:deploy/compose.auth.yaml:$tmp/test.yaml"
export COMPOSE_DISABLE_ENV_FILE=1
export GATEWAY_CONFIG_DIR="$tmp" BACKUP_DIR="$tmp" AGE_RECIPIENTS="$tmp/recipients.txt"
export IGDB_ACCESS_TOKEN='' IGDB_CLIENT_ID='' OLLAMA_URL='' PRICECHARTING_API_TOKEN=''
export COMPOSE_PROFILES='' UPCITEMDB_ENABLED=0
cleanup() {
    docker compose down --volumes --rmi local >/dev/null
    rm -rf -- "$tmp"
}
trap cleanup EXIT
cat > "$tmp/test.yaml" <<'YAML'
services:
  gateway:
    ports: !reset []
networks:
  default:
    internal: true
YAML
cp deploy/nginx.conf "$tmp/nginx.conf"
password=$(openssl rand -hex 20)
printf 'test:%s\n' "$(printf '%s' "$password" | openssl passwd -apr1 -stdin)" > "$tmp/htpasswd"
chmod 644 "$tmp/htpasswd"
docker compose config --quiet
docker compose up --wait --build gamevault gateway
docker compose exec -T gateway nginx -t
docker compose exec -T -e TEST_PASSWORD="$password" gamevault python - <<'PY'
import os
import httpx

with httpx.Client(base_url="http://gateway:8080", trust_env=False) as client:
    for url in ("/", "/wishlist", "/api/gallery", "/api/gallery?status=wishlist", "/cards.js", "/lang.js?v=1", "/gallery.js", "/style.css"):
        assert client.get(url).status_code == 200, url
    for url in ("/admin", "/app.js", "/api/collection", "/api/collection/covers/progress", "/api/drafts", "/api/backup.sqlite3", "/api/export.csv"):
        assert client.get(url).status_code == 401, url
    for url in ("/api/gallery", "/api/collection", "/api/identify-image", "/api/scan-barcodes"):
        assert client.post(url, json={}).status_code == 401, url
    client.auth = ("test", os.environ["TEST_PASSWORD"])
    assert client.get("/admin").status_code == 200
    assert client.get("/api/collection").json() == []
    sample = {"product": {"kind": "game", "title": "Restore test"}, "item": {"notes": "private example"}}
    assert client.post("/api/collection", json=sample).status_code == 201
    assert "private example" not in client.get("/api/gallery").text
PY

age-keygen -o "$tmp/identity.txt" 2>/dev/null
age-keygen -y "$tmp/identity.txt" > "$AGE_RECIPIENTS"
bash deploy/backup.sh
age -d -i "$tmp/identity.txt" "$tmp"/*.sqlite3.age > "$tmp/restored.sqlite3"
python3 - "$tmp/restored.sqlite3" <<'PY'
import sqlite3
import sys
with sqlite3.connect(sys.argv[1]) as db:
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert db.execute("SELECT notes FROM collection").fetchall() == [("private example",)]
PY
echo "Gateway, encrypted backup and recovery passed"
