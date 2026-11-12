"""PoC local incremental GT Bank. Python 3.10+. Dados sintéticos."""
import argparse
import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from resilience import EventLog, Integration, IntegrationPolicy, LegacyAdapter


def http(method, url, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(url, data=data, method=method,
                  headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=3) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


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


def make_server(role, path, port=0, provider=None, legacy=None, *,
                policy=None, legacy_version=1, log_path=None):
    path = str(path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS requests (
            id TEXT PRIMARY KEY, customer TEXT NOT NULL, key TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL, status INTEGER NOT NULL,
            response TEXT NOT NULL, UNIQUE(customer,key))""")
        db.execute("""CREATE TABLE IF NOT EXISTS changes (
            operation TEXT PRIMARY KEY, customer TEXT NOT NULL, address TEXT NOT NULL)""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(requests)")}
        for name, definition in (("payload", "TEXT"), ("owner", "TEXT"),
                                 ("lease_until", "REAL NOT NULL DEFAULT 0")):
            if name not in columns:
                db.execute(f"ALTER TABLE requests ADD COLUMN {name} {definition}")
    lock = threading.Lock()
    policy = policy or IntegrationPolicy()
    log = EventLog(log_path)
    integration = Integration(policy, log)
    adapter = LegacyAdapter(legacy, legacy_version, integration)

    def process(customer, operation, recovery=False):
        owner = str(uuid.uuid4())
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM requests WHERE customer=? AND id=?",
                             (customer, operation)).fetchone()
            if not row:
                return 404, {"error": "request_not_found"}
            if row["state"] in ("CONFIRMED", "REJECTED") or row["lease_until"] > time.time():
                return row["status"], json.loads(row["response"])
            # Registros históricos sem payload não permitem reconstruir endereço.
            if row["payload"] is None:
                return 202, {"request_id": operation, "state": "PENDING"}
            db.execute("UPDATE requests SET owner=?,lease_until=? WHERE id=?",
                       (owner, time.time() + policy.lease_seconds, operation))
            payload = json.loads(row["payload"])
        log.emit("api", "request.recover" if recovery else "request.start", operation)
        state, status, may_write = "PENDING", 202, True
        if recovery:
            found_status, found = adapter.lookup(operation)
            if found_status == 200 and found.get("operation_id") == operation and found.get("state") == "CONFIRMED":
                state, status, may_write = "CONFIRMED", 200, False
            elif found_status != 404 or found.get("error") != "operation_not_found":
                may_write = False  # Resultado incerto: não repetir a escrita.
        if may_write:
            provider_status, validation = integration.call("POST", provider + "/validate",
                payload, operation, safe=True, event="provider.validate")
            if provider_status == 200 and type(validation.get("valid")) is bool:
                if not validation["valid"]:
                    state, status = "REJECTED", 422
                else:
                    legacy_status, result = adapter.apply(operation, customer, payload["address"])
                    if legacy_status == 200 and result.get("operation_id") == operation and result.get("state") == "CONFIRMED":
                        state, status = "CONFIRMED", 200
        response = {"request_id": operation, "state": state}
        with connect(path) as db:
            # Uma execução que perdeu sua concessão não sobrescreve a sucessora.
            db.execute("""UPDATE requests SET state=?,status=?,response=?,owner=NULL,
                lease_until=0 WHERE id=? AND owner=?""",
                (state, status, json.dumps(response), operation, owner))
            saved = db.execute("SELECT status,response FROM requests WHERE id=?", (operation,)).fetchone()
        log.emit("api", "request.result", operation, outcome=state)
        return saved["status"], json.loads(saved["response"])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # O servidor local não registra endereços ou corpos de requisição.

        def send(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass  # O cliente pode encerrar a conexão após seu timeout.

        def correlation(self):
            try:
                return str(uuid.UUID(self.headers.get("X-Correlation-ID", "")))
            except ValueError:
                return str(uuid.uuid4())

        def do_GET(self):
            if self.path == "/health":
                return self.send(200, {"service": role, "status": "ok"})
            if role == "legacy" and self.path == "/metrics":
                with connect(path) as db:
                    total = db.execute("SELECT COUNT(*) FROM changes").fetchone()[0]
                return self.send(200, {"writes": total})
            route = r"/operations/([a-f0-9-]{36})" if legacy_version == 1 else r"/v2/address-changes/([a-f0-9-]{36})"
            lookup = re.fullmatch(route, self.path)
            if role == "legacy" and lookup:
                operation = lookup[1]
                log.emit("legacy", "operation.lookup", self.correlation())
                with connect(path) as db:
                    exists = db.execute("SELECT 1 FROM changes WHERE operation=?", (operation,)).fetchone()
                if not exists:
                    return self.send(404, {"error": "operation_not_found"})
                result = {"operation_id": operation, "state": "CONFIRMED"} if legacy_version == 1 else {"id": operation, "status": "applied"}
                return self.send(200, result)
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
                log.emit("provider", "address.validate", self.correlation())
                valid = validate(body)
                # Fixture explicitamente sintética: CEP 00000000 é rejeitado.
                return self.send(200, {"valid": bool(valid and valid["address"]["postal_code"] != "00000000")})
            legacy_route = "/changes" if legacy_version == 1 else "/v2/address-changes"
            if role == "legacy" and self.path == legacy_route:
                if legacy_version == 2:
                    if not isinstance(body, dict) or set(body) != {"id", "client", "location"}:
                        return self.send(400, {"error": "invalid_legacy_payload"})
                    body = {"operation_id": body["id"], "customer_id": body["client"], "address": body["location"]}
                if not isinstance(body, dict) or set(body) != {"operation_id", "customer_id", "address"} or not validate({"address": body.get("address")}):
                    return self.send(400, {"error": "invalid_legacy_payload"})
                if not isinstance(body["operation_id"], str) or not re.fullmatch(r"[a-f0-9-]{36}", body["operation_id"]) or not isinstance(body["customer_id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", body["customer_id"]):
                    return self.send(400, {"error": "invalid_legacy_identifiers"})
                with lock, connect(path) as db:
                    db.execute("BEGIN IMMEDIATE")
                    saved = db.execute("SELECT customer,address FROM changes WHERE operation=?", (body["operation_id"],)).fetchone()
                    encoded = json.dumps(body["address"], sort_keys=True)
                    if saved and (saved["customer"] != body["customer_id"] or saved["address"] != encoded):
                        return self.send(409, {"error": "operation_conflict"})
                    if not saved:
                        db.execute("INSERT INTO changes VALUES (?,?,?)", (body["operation_id"], body["customer_id"], encoded))
                log.emit("legacy", "operation.apply", self.correlation(), outcome="CONFIRMED")
                result = {"operation_id": body["operation_id"], "state": "CONFIRMED"} if legacy_version == 1 else {"id": body["operation_id"], "status": "applied"}
                return self.send(200, result)
            recover = re.fullmatch(r"/v1/customers/([A-Za-z0-9_-]{1,64})/address-requests/([a-f0-9-]{36})/recover", self.path)
            if role == "api" and recover:
                if body != {}:
                    return self.send(400, {"error": "recovery_body_must_be_empty"})
                return self.send(*process(recover[1], recover[2], recovery=True))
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
                db.execute("""INSERT INTO requests
                    (id,customer,key,fingerprint,state,status,response,payload)
                    VALUES (?,?,?,?,?,?,?,?)""", (operation, customer, key, digest,
                    "PROCESSING", 202, json.dumps(response), json.dumps(payload)))
            return self.send(*process(customer, operation))

    return LocalServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["api", "provider", "legacy"])
    parser.add_argument("--port", type=int)
    parser.add_argument("--data", default="data")
    parser.add_argument("--provider", default="http://127.0.0.1:8101")
    parser.add_argument("--legacy", default="http://127.0.0.1:8102")
    parser.add_argument("--legacy-version", type=int, choices=[1, 2], default=1)
    parser.add_argument("--timeout", type=float, default=0.5)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--backoff", type=float, default=0.05)
    parser.add_argument("--log", help="Arquivo JSONL de eventos sem endereço")
    args = parser.parse_args()
    port = args.port or {"api": 8100, "provider": 8101, "legacy": 8102}[args.role]
    try:
        policy = IntegrationPolicy(args.timeout, args.max_attempts, args.backoff)
    except ValueError as error:
        parser.error(str(error))
    server = make_server(args.role, Path(args.data) / (args.role + ".sqlite3"), port,
        args.provider, args.legacy, policy=policy, legacy_version=args.legacy_version, log_path=args.log)
    print(f"{args.role}: http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
