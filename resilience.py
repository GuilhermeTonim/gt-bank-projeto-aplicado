"""Política de integração e adaptadores da PoC local (R05–R07)."""
import json
import math
import threading
import time
from http.client import HTTPException
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class IntegrationPolicy:
    timeout: float = 0.5
    max_attempts: int = 3
    backoff: float = 0.05

    def __post_init__(self):
        if not math.isfinite(self.timeout) or not 0.01 <= self.timeout <= 10:
            raise ValueError("timeout deve estar entre 0.01 e 10 segundos")
        if type(self.max_attempts) is not int or not 1 <= self.max_attempts <= 5:
            raise ValueError("max_attempts deve estar entre 1 e 5")
        if not math.isfinite(self.backoff) or not 0 <= self.backoff <= 1:
            raise ValueError("backoff deve estar entre 0 e 1 segundo")

    @property
    def lease_seconds(self):
        # Duas operações seguras (consulta + validação), uma escrita e margem.
        return 5 + (2 * self.max_attempts + 1) * self.timeout + 2 * (self.max_attempts - 1) * self.backoff


class EventLog:
    """Esquema fechado: nunca recebe corpo, endereço, cliente ou chave."""
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.Lock()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, service, event, correlation_id, *, attempt=1, outcome=""):
        if not self.path:
            return
        record = {"service": service, "event": event,
                  "correlation_id": correlation_id, "attempt": attempt,
                  "outcome": outcome}
        with self.lock, self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")


class Integration:
    def __init__(self, policy, log):
        self.policy, self.log = policy, log

    def call(self, method, url, body, correlation_id, *, safe, event):
        attempts = self.policy.max_attempts if safe else 1
        for attempt in range(1, attempts + 1):
            self.log.emit("api", event, correlation_id, attempt=attempt, outcome="started")
            data = None if body is None else json.dumps(body).encode()
            request = Request(url, data=data, method=method, headers={
                "Content-Type": "application/json", "X-Correlation-ID": correlation_id})
            try:
                try:
                    with urlopen(request, timeout=self.policy.timeout) as response:
                        status, value = response.status, json.load(response)
                except HTTPError as error:
                    with error:
                        status, value = error.code, json.load(error)
                if not isinstance(value, dict):
                    raise ValueError("invalid_response")
                self.log.emit("api", event, correlation_id, attempt=attempt, outcome=str(status))
                if status not in (502, 503, 504) or attempt == attempts:
                    return status, value
            except (URLError, TimeoutError, OSError, ValueError, HTTPException):
                self.log.emit("api", event, correlation_id, attempt=attempt, outcome="unavailable")
                if attempt == attempts:
                    return 503, {"error": "integration_unavailable"}
            if self.policy.backoff:
                time.sleep(self.policy.backoff)
        raise AssertionError("unreachable")


class LegacyAdapter:
    """Único ponto de tradução entre o contrato público e as duas fixtures."""
    def __init__(self, base_url, version, integration):
        if version not in (1, 2):
            raise ValueError("legacy_version deve ser 1 ou 2")
        self.url, self.version, self.integration = base_url, version, integration

    def lookup(self, operation):
        route = "/operations/" if self.version == 1 else "/v2/address-changes/"
        status, result = self.integration.call("GET", self.url + route + operation,
            None, operation, safe=True, event="legacy.lookup")
        return status, self.normalize(result)

    def apply(self, operation, customer, address):
        if self.version == 1:
            route = "/changes"
            body = {"operation_id": operation, "customer_id": customer, "address": address}
        else:
            route = "/v2/address-changes"
            body = {"id": operation, "client": customer, "location": address}
        status, result = self.integration.call("POST", self.url + route, body,
            operation, safe=False, event="legacy.write")
        return status, self.normalize(result)

    def normalize(self, result):
        if self.version == 1 or "error" in result:
            return result
        return {"operation_id": result.get("id"),
                "state": "CONFIRMED" if result.get("status") == "applied" else None}
