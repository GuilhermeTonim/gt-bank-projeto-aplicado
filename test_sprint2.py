"""Integração HTTP real, falhas controladas e dados inteiramente sintéticos."""
import io
import json
import platform
import socket
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from gtbank import connect, http, make_server
from resilience import IntegrationPolicy
from test_sprint1 import ADDRESS


class Sprint2(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.servers = []
        self.events = self.root / "events.jsonl"
        self.policy = IntegrationPolicy(.08, 3, .01)
        self.provider = self.start("provider")
        self.legacy = self.start("legacy")
        self.api = self.start("api", provider=self.provider, legacy=self.legacy)

    def start(self, role, **kwargs):
        server = make_server(role, self.root / (role + ".sqlite3"),
            log_path=self.events, policy=self.policy, **kwargs)
        server.calls = {"GET": 0, "POST": 0}
        server.fault = None
        handler = server.RequestHandlerClass

        class FaultHandler(handler):
            def do_GET(self):
                if self.path != "/metrics":
                    server.calls["GET"] += 1
                if server.fault == "query_down" and self.path != "/metrics":
                    return self.send(503, {"error": "temporary"})
                if server.fault == "wrong_404":
                    return self.send(404, {"error": "route_not_found"})
                if server.fault == "wrong_id":
                    return self.send(200, {"operation_id": str(uuid.uuid4()), "state": "CONFIRMED"})
                return super().do_GET()

            def do_POST(self):
                server.calls["POST"] += 1
                if server.fault == "transient" and server.calls["POST"] < 3:
                    return self.send(503, {"error": "temporary"})
                if server.fault == "down":
                    return self.send(503, {"error": "temporary"})
                if server.fault == "slow":
                    time.sleep(.15)
                return super().do_POST()

            def send(self, status, body):
                if server.fault == "lost_ack" and status == 200 and self.command == "POST":
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.close_connection = True
                    return
                return super().send(status, body)

        server.RequestHandlerClass = FaultHandler
        thread = threading.Thread(target=server.serve_forever,
            kwargs={"poll_interval": .005}, daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_port}"

    def service(self, url):
        return next(server for server, _ in self.servers if str(server.server_port) == url.rsplit(":", 1)[1])

    def stop(self, url):
        pair = next(pair for pair in self.servers if pair[0] is self.service(url))
        pair[0].shutdown()
        pair[0].server_close()
        pair[1].join(timeout=3)
        self.servers.remove(pair)

    def tearDown(self):
        for server, thread in reversed(self.servers):
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
        self.temp.cleanup()

    def post(self, key="sprint2"):
        return http("POST", self.api + "/v1/customers/synthetic/address-requests", ADDRESS,
                    {"Idempotency-Key": key})

    def recover(self, operation, api=None, customer="synthetic"):
        return http("POST", (api or self.api) + f"/v1/customers/{customer}/address-requests/{operation}/recover", {})

    def writes(self):
        return http("GET", self.legacy + "/metrics")[1]["writes"]

    def pending(self):
        self.service(self.legacy).fault = "lost_ack"
        status, body = self.post()
        self.assertEqual((status, body["state"], self.writes()), (202, "PENDING", 1))
        self.service(self.legacy).fault = None
        return body["request_id"]

    def test_R04_01_lost_ack_recovery_after_restart(self):
        operation = self.pending()
        self.stop(self.api)
        self.api = self.start("api", provider=self.provider, legacy=self.legacy)
        status, result = self.recover(operation)
        self.assertEqual((status, result), (200, {"request_id": operation, "state": "CONFIRMED"}))
        self.assertEqual((self.writes(), self.service(self.legacy).calls["POST"]), (1, 1))

    def test_R04_02_query_failure_never_rewrites(self):
        operation = self.pending()
        self.service(self.legacy).fault = "query_down"
        self.assertEqual(self.recover(operation)[1]["state"], "PENDING")
        self.assertEqual(self.service(self.legacy).calls, {"GET": 3, "POST": 1})

    def test_R04_03_concurrent_recovery_two_instances(self):
        operation = self.pending()
        second = self.start("api", provider=self.provider, legacy=self.legacy)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: self.recover(operation, self.api if i % 2 else second), range(8)))
        self.assertTrue(all(status in (200, 202) for status, _ in results))
        self.assertEqual({body["request_id"] for _, body in results}, {operation})
        self.assertEqual(self.recover(operation)[1]["state"], "CONFIRMED")
        self.assertEqual((self.writes(), self.service(self.legacy).calls["POST"]), (1, 1))

    def test_R04_04_resume_reserved_operation_before_write(self):
        self.service(self.provider).fault = "down"
        operation = self.post()[1]["request_id"]
        with connect(self.root / "api.sqlite3") as db:
            db.execute("UPDATE requests SET state='PROCESSING',lease_until=0 WHERE id=?", (operation,))
        self.stop(self.api)
        self.service(self.provider).fault = None
        self.api = self.start("api", provider=self.provider, legacy=self.legacy)
        self.assertEqual(self.recover(operation)[1]["state"], "CONFIRMED")
        self.assertEqual(self.writes(), 1)

    def test_R04_05_foreign_customer_cannot_recover(self):
        operation = self.pending()
        self.assertEqual(self.recover(operation, customer="other")[0], 404)
        self.assertEqual(self.service(self.legacy).calls["GET"], 0)

    def test_R04_06_unrelated_404_is_not_absence(self):
        operation = self.pending()
        self.service(self.legacy).fault = "wrong_404"
        self.assertEqual(self.recover(operation)[1]["state"], "PENDING")
        self.assertEqual(self.service(self.legacy).calls["POST"], 1)

    def test_R04_07_mismatched_confirmation_not_accepted(self):
        operation = self.pending()
        self.service(self.legacy).fault = "wrong_id"
        self.assertEqual(self.recover(operation)[1]["state"], "PENDING")
        self.assertEqual(self.service(self.legacy).calls["POST"], 1)

    def test_R04_08_confirmed_recovery_is_read_only(self):
        operation = self.post()[1]["request_id"]
        self.assertEqual(self.recover(operation)[1]["state"], "CONFIRMED")
        self.assertEqual(self.service(self.legacy).calls, {"GET": 0, "POST": 1})

    def test_R04_09_active_lease_blocks_then_expiry_allows_recovery(self):
        operation = self.pending()
        with connect(self.root / "api.sqlite3") as db:
            db.execute("UPDATE requests SET owner='interrupted',lease_until=? WHERE id=?",
                       (time.time() + 60, operation))
        self.assertEqual(self.recover(operation)[1]["state"], "PENDING")
        self.assertEqual(self.service(self.legacy).calls["GET"], 0)
        with connect(self.root / "api.sqlite3") as db:
            db.execute("UPDATE requests SET lease_until=? WHERE id=?", (time.time() - 1, operation))
        self.assertEqual(self.recover(operation)[1]["state"], "CONFIRMED")
        self.assertEqual((self.writes(), self.service(self.legacy).calls["POST"]), (1, 1))

    def test_R04_10_migration_keeps_v16_confirmed_request(self):
        import sqlite3
        operation = str(uuid.uuid4())
        response = {"request_id": operation, "state": "CONFIRMED"}
        self.stop(self.api)
        (self.root / "api.sqlite3").unlink()
        with sqlite3.connect(self.root / "api.sqlite3") as db:
            db.execute("""CREATE TABLE requests (id TEXT PRIMARY KEY, customer TEXT NOT NULL,
                key TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL,
                status INTEGER NOT NULL, response TEXT NOT NULL, UNIQUE(customer,key))""")
            db.execute("INSERT INTO requests VALUES (?,?,?,?,?,?,?)",
                (operation, "synthetic", "v16", "historic", "CONFIRMED", 200, json.dumps(response)))
        self.api = self.start("api", provider=self.provider, legacy=self.legacy)
        self.assertEqual(self.recover(operation), (200, response))
        self.assertEqual(self.service(self.legacy).calls, {"GET": 0, "POST": 0})

    def test_R05_01_safe_validation_retries_until_success(self):
        self.service(self.provider).fault = "transient"
        self.assertEqual(self.post()[1]["state"], "CONFIRMED")
        self.assertEqual(self.service(self.provider).calls["POST"], 3)
        self.assertEqual(self.writes(), 1)

    def test_R05_02_attempt_limit_stops_validation(self):
        self.service(self.provider).fault = "down"
        self.assertEqual(self.post()[1]["state"], "PENDING")
        self.assertEqual((self.service(self.provider).calls["POST"], self.writes()), (3, 0))

    def test_R05_03_uncertain_write_is_not_retried(self):
        self.pending()
        self.assertEqual(self.service(self.legacy).calls["POST"], 1)

    def test_R05_04_timeout_returns_pending(self):
        self.service(self.provider).fault = "slow"
        started = time.monotonic()
        self.assertEqual(self.post()[1]["state"], "PENDING")
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual((self.service(self.provider).calls["POST"], self.writes()), (3, 0))
        time.sleep(.16)  # Deixa as fixtures atrasadas encerrarem antes do cleanup.

    def test_R05_05_invalid_policies_fail_before_serving(self):
        for values in [(0, 3, 0), (float("nan"), 3, 0), (.1, 0, 0), (.1, 6, 0), (.1, True, 0), (.1, 3, -1)]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                IntegrationPolicy(*values)

    def test_R06_01_same_correlation_across_services(self):
        operation = self.post()[1]["request_id"]
        events = [json.loads(line) for line in self.events.read_text().splitlines()]
        self.assertEqual({event["service"] for event in events}, {"api", "provider", "legacy"})
        self.assertEqual({event["correlation_id"] for event in events}, {operation})

    def test_R06_02_logs_exclude_payload_customer_and_key(self):
        self.post(key="secret-idempotency-fixture")
        encoded = self.events.read_text()
        # Um UUID aleatório pode conter por coincidência o número "100".
        # O identificador é verificado separadamente; os demais campos não
        # podem conter nenhum valor do endereço, cliente ou chave.
        without_ids = json.dumps([{key: value for key, value in json.loads(line).items()
                                  if key != "correlation_id"}
                                 for line in encoded.splitlines()])
        for value in list(ADDRESS["address"].values()) + ["synthetic", "secret-idempotency-fixture"]:
            self.assertNotIn(value, without_ids)
        for line in encoded.splitlines():
            self.assertEqual(set(json.loads(line)), {"service", "event", "correlation_id", "attempt", "outcome"})

    def test_R06_03_recovery_keeps_original_correlation(self):
        operation = self.pending()
        self.recover(operation)
        events = [json.loads(line) for line in self.events.read_text().splitlines()]
        self.assertEqual({event["correlation_id"] for event in events}, {operation})
        self.assertIn("operation.lookup", {event["event"] for event in events})

    def test_R07_01_version_two_same_public_contract(self):
        self.stop(self.api)
        self.stop(self.legacy)
        self.legacy = self.start("legacy", legacy_version=2)
        self.api = self.start("api", provider=self.provider, legacy=self.legacy, legacy_version=2)
        status, body = self.post()
        self.assertEqual((status, body["state"], set(body), self.writes()),
                         (200, "CONFIRMED", {"request_id", "state"}, 1))
        self.assertEqual(self.post(), (status, body))
        self.assertEqual(http("POST", self.legacy + "/v2/address-changes",
            {"operation_id": str(uuid.uuid4()), "customer_id": "synthetic", "address": ADDRESS["address"]})[0], 400)
        self.assertEqual(self.writes(), 1)

    def test_R07_02_version_two_recovery(self):
        self.stop(self.api)
        self.stop(self.legacy)
        self.legacy = self.start("legacy", legacy_version=2)
        self.api = self.start("api", provider=self.provider, legacy=self.legacy, legacy_version=2)
        operation = self.pending()
        self.assertEqual(self.recover(operation)[1]["state"], "CONFIRMED")
        self.assertEqual((self.writes(), self.service(self.legacy).calls["POST"]), (1, 1))


class EvidenceResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.perf_counter()
        super().startTest(test)

    def addSuccess(self, test):
        records.append({"test": test.id().split(".")[-1], "result": "PASS",
                        "duration_ms": round((time.perf_counter() - self.started) * 1000, 2)})
        super().addSuccess(test)


if __name__ == "__main__":
    records = []
    output = Path("evidencias/sprint-2")
    output.mkdir(parents=True, exist_ok=True)
    stream = io.StringIO()
    started = datetime.now(timezone.utc).isoformat()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=EvidenceResult).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Sprint2))
    report = {"executed_at_utc": started, "python": platform.python_version(),
        "platform": platform.system(), "tests": result.testsRun, "passed": len(records),
        "failures": len(result.failures), "errors": len(result.errors), "cases": records,
        "scope": "Sprint 2 R04–R07; testes de integração, não campanha final de 50 execuções"}
    (output / "testes-sprint2.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "testes-sprint2.txt").write_text(stream.getvalue(), encoding="utf-8")
    print(stream.getvalue())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
