"""PoC local da Sprint 1. Biblioteca padrão Python 3.10+. Dados sintéticos."""
import argparse
import hashlib
import json
import re
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def http(method, url, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(url, data=data, method=method,
                  headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=3) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def validate(body):
    if not isinstance(body, dict) or set(body) != {"address"}:
        return None
    value = body["address"]
    fields = {"street", "number", "city", "state", "postal_code"}
    if not isinstance(value, dict) or set(value) != fields:
        return None
    if any(not isinstance(v, str) or not v.strip() or len(v) > 120 for v in value.values()):
        return None
    value = {key: val.strip() for key, val in value.items()}
    if not re.fullmatch(r"\d{8}", value["postal_code"]) or not re.fullmatch(r"[A-Z]{2}", value["state"]):
        return None
    return {"address": value}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True


def make_server(role, path, port=0, provider=None, legacy=None):
    path = str(path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS requests (
            id TEXT PRIMARY KEY, customer TEXT NOT NULL, key TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL, status INTEGER NOT NULL,
            response TEXT NOT NULL, UNIQUE(customer,key))""")
        db.execute("""CREATE TABLE IF NOT EXISTS changes (
            operation TEXT PRIMARY KEY, customer TEXT NOT NULL, address TEXT NOT NULL)""")
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # O servidor local não registra endereços ou corpos de requisição.

        def send(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                return self.send(200, {"service": role, "status": "ok"})
            if role == "legacy" and self.path == "/metrics":
                with connect(path) as db:
                    total = db.execute("SELECT COUNT(*) FROM changes").fetchone()[0]
                return self.send(200, {"writes": total})
            match = re.fullmatch(r"/v1/customers/([A-Za-z0-9_-]{1,64})/address-requests/([a-f0-9-]{36})", self.path)
            if role == "api" and match:
                with connect(path) as db:
                    row = db.execute("SELECT response FROM requests WHERE customer=? AND id=?", match.groups()).fetchone()
                return self.send(200, json.loads(row[0])) if row else self.send(404, {"error": "request_not_found"})
            return self.send(404, {"error": "route_not_found"})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16384:
                    return self.send(400, {"error": "invalid_body_size"})
                body = json.loads(self.rfile.read(size))
            except (ValueError, UnicodeDecodeError):
                return self.send(400, {"error": "invalid_json"})
            if role == "provider" and self.path == "/validate":
                valid = validate(body)
                # Fixture explicitamente sintética: CEP 00000000 é rejeitado.
                return self.send(200, {"valid": bool(valid and valid["address"]["postal_code"] != "00000000")})
            if role == "legacy" and self.path == "/changes":
                if not isinstance(body, dict) or set(body) != {"operation_id", "customer_id", "address"} or not validate({"address": body.get("address")}):
                    return self.send(400, {"error": "invalid_legacy_payload"})
                with lock, connect(path) as db:
                    saved = db.execute("SELECT customer,address FROM changes WHERE operation=?", (body["operation_id"],)).fetchone()
                    encoded = json.dumps(body["address"], sort_keys=True)
                    if saved and (saved["customer"] != body["customer_id"] or saved["address"] != encoded):
                        return self.send(409, {"error": "operation_conflict"})
                    if not saved:
                        db.execute("INSERT INTO changes VALUES (?,?,?)", (body["operation_id"], body["customer_id"], encoded))
                return self.send(200, {"operation_id": body["operation_id"], "state": "CONFIRMED"})
            match = re.fullmatch(r"/v1/customers/([A-Za-z0-9_-]{1,64})/address-requests", self.path)
            if role != "api" or not match:
                return self.send(404, {"error": "route_not_found"})
            customer = match[1]
            key = self.headers.get("Idempotency-Key", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
                return self.send(400, {"error": "invalid_idempotency_key"})
            payload = validate(body)
            if payload is None:
                return self.send(400, {"error": "invalid_address"})
            digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            # Reserva durável antes de qualquer efeito externo. UNIQUE + transação
            # protegem inclusive duas instâncias usando o mesmo arquivo SQLite.
            with connect(path) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM requests WHERE customer=? AND key=?", (customer, key)).fetchone()
                if row:
                    if row["fingerprint"] != digest:
                        return self.send(409, {"error": "idempotency_conflict"})
                    return self.send(row["status"], json.loads(row["response"]))
                operation = str(uuid.uuid4())
                response = {"request_id": operation, "state": "PROCESSING"}
                db.execute("INSERT INTO requests VALUES (?,?,?,?,?,?,?)", (operation, customer, key, digest, "PROCESSING", 202, json.dumps(response)))
            state, status = "PENDING", 202
            try:
                provider_status, validation = http("POST", provider + "/validate", payload)
                if provider_status != 200 or not isinstance(validation.get("valid"), bool):
                    state = "PENDING"
                elif not validation["valid"]:
                    state, status = "REJECTED", 422
                else:
                    legacy_status, result = http("POST", legacy + "/changes", {"operation_id": operation, "customer_id": customer, "address": payload["address"]})
                    if legacy_status == 200 and result.get("operation_id") == operation and result.get("state") == "CONFIRMED":
                        state, status = "CONFIRMED", 200
            except (URLError, TimeoutError, OSError, ValueError, AttributeError):
                # Sem reenvio cego: recuperação/reconciliação é R04 da Sprint 2.
                state = "PENDING"
            response = {"request_id": operation, "state": state}
            with connect(path) as db:
                db.execute("UPDATE requests SET state=?,status=?,response=? WHERE id=?", (state, status, json.dumps(response), operation))
            return self.send(status, response)

    return LocalServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["api", "provider", "legacy"])
    parser.add_argument("--port", type=int)
    parser.add_argument("--data", default="data")
    parser.add_argument("--provider", default="http://127.0.0.1:8101")
    parser.add_argument("--legacy", default="http://127.0.0.1:8102")
    args = parser.parse_args()
    port = args.port or {"api": 8100, "provider": 8101, "legacy": 8102}[args.role]
    server = make_server(args.role, Path(args.data) / (args.role + ".sqlite3"), port, args.provider, args.legacy)
    print(f"{args.role}: http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
