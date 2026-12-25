#!/usr/bin/env bash
# Start Ollama with the network cut off and list what it tried to reach. macOS only.
# `egress_check.py` drives onpar's app, which cannot start Ollama without a tag from
# its registry, so this one talks to Ollama itself. Ollama is a Go program and Go's
# HTTP client reads HTTPS_PROXY; an attempt that ignored it would fail and be in its log.
#
#   tools/egress_ollama.sh llama3.2:3b     # a model `ollama list` already shows
set -euo pipefail
model="${1:?usage: $0 <a tag already pulled>}"
dir="$(mktemp -d)"
free() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
proxy="$(free)"; port="$(free)"
python3 - "$proxy" "$dir/asked" <<'PY' &
import socketserver, sys
class Refuse(socketserver.StreamRequestHandler):
    def handle(self):
        with open(sys.argv[2], "a") as f:
            f.write(self.rfile.readline().decode("latin-1"))
        self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
socketserver.ThreadingTCPServer(("127.0.0.1", int(sys.argv[1])), Refuse).serve_forever()
PY
listener=$!
profile="$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import egress_check; print(egress_check.PROFILE)' "$(dirname "$0")")"
touch "$dir/asked"
HTTPS_PROXY="http://127.0.0.1:$proxy" HTTP_PROXY="http://127.0.0.1:$proxy" NO_PROXY=127.0.0.1 \
  OLLAMA_HOST="127.0.0.1:$port" sandbox-exec -p "$profile" ollama serve >"$dir/log" 2>&1 &
ollama=$!
trap 'kill $ollama $listener 2>/dev/null || true' EXIT
until curl -s -o /dev/null "http://127.0.0.1:$port/api/version"; do sleep 0.5; done
# The listener has to be able to notice something, or an empty list means nothing.
curl -s -o /dev/null -x "http://127.0.0.1:$proxy" http://example.invalid/ || true
echo "  listener works, it noted:  $(tr -d '\r' <"$dir/asked" | head -1)"
: >"$dir/asked"
reply="$(curl -s "http://127.0.0.1:$port/v1/chat/completions" \
  -d "{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"Name three primary colours.\"}],\"max_tokens\":24}")"
echo "  ollama $(curl -s "http://127.0.0.1:$port/api/version" | tr -dc '0-9.')"
echo "  $model answered:  $(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["choices"][0]["message"]["content"])' "$reply" | head -1)"
sleep 20
asked="$(sort -u "$dir/asked" | tr -d '\r' | paste -sd, -)"
echo "  start, one answer, then 20 seconds idle. asked for:  ${asked:-nothing}"
echo "  refused connections in its log:  $(grep -ciE 'dial tcp|operation not permitted' "$dir/log" || true)"
