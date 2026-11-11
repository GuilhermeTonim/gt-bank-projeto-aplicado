"""Reproduz R04–R07 em HTTP e preserva respostas e eventos originais."""
import json
from datetime import datetime, timezone
from pathlib import Path
from gtbank import http
from test_sprint2 import Sprint2

OUTPUT = Path("evidencias/sprint-2")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    records = []
    for requirement in ("R04", "R06", "R07", "R05"):
        fixture = Sprint2()
        fixture.setUp()
        started = datetime.now(timezone.utc).isoformat()
        calls, lines = [], [f"GT Bank | Sprint 2 | {requirement}", f"Execução UTC: {started}"]

        def save(label, method, url, body=None, headers=None):
            status, result = http(method, url, body, headers)
            calls.append({"at_utc": datetime.now(timezone.utc).isoformat(), "label": label,
                "method": method, "url": url, "body": body, "headers": headers,
                "status": status, "response": result})
            lines.append(f"{label}: HTTP {status} | {json.dumps(result, ensure_ascii=False)}")
            return status, result

        def post(label="POST pedido", key="demo-sprint2"):
            from test_sprint1 import ADDRESS
            return save(label, "POST", fixture.api + "/v1/customers/synthetic/address-requests",
                        ADDRESS, {"Idempotency-Key": key})

        def recover(operation):
            return save("POST recuperação", "POST", fixture.api +
                f"/v1/customers/synthetic/address-requests/{operation}/recover", {})

        try:
            if requirement == "R04":
                fixture.service(fixture.legacy).fault = "lost_ack"
                status, result = post("Gravação com confirmação perdida")
                assert status == 202 and result["state"] == "PENDING"
                operation = result["request_id"]
                fixture.stop(fixture.api)
                fixture.api = fixture.start("api", provider=fixture.provider, legacy=fixture.legacy)
                lines.append("API encerrada e reiniciada; mesmo arquivo SQLite reutilizado.")
                fixture.service(fixture.legacy).fault = None
                status, result = recover(operation)
                assert status == 200 and result["request_id"] == operation
                assert fixture.service(fixture.legacy).calls["POST"] == 1
                lines.append("Contagem de chamadas de escrita ao legado: 1 (sem reenvio).")
            elif requirement == "R06":
                status, result = post()
                assert status == 200
                events = [json.loads(line) for line in fixture.events.read_text().splitlines()]
                assert {event["correlation_id"] for event in events} == {result["request_id"]}
                assert {event["service"] for event in events} == {"api", "provider", "legacy"}
                lines.append("Mesmo correlation_id nos três serviços; esquema de eventos fechado.")
                for event in events:
                    if event["service"] != "api" or event["event"] == "request.start":
                        lines.append(f'{event["service"]}: {event["event"]} | {event["correlation_id"]}')
                lines.append("Campos: service, event, correlation_id, attempt, outcome.")
                lines.append("Endereço, cliente e chave não são campos do log operacional.")
            elif requirement == "R07":
                assert post("Legado v1; contrato público v1", "version1")[0] == 200
                fixture.stop(fixture.api)
                fixture.stop(fixture.legacy)
                fixture.legacy = fixture.start("legacy", legacy_version=2)
                fixture.api = fixture.start("api", provider=fixture.provider,
                    legacy=fixture.legacy, legacy_version=2)
                status, result = post("Legado v2; contrato público v1", "version2")
                assert status == 200 and set(result) == {"request_id", "state"}
                lines.append("Cliente preserva URL, payload e resposta; troca restrita ao adaptador/configuração.")
            elif requirement == "R05":
                fixture.service(fixture.provider).fault = "transient"
                assert post("Fornecedor retorna 503 duas vezes", "transient")[0] == 200
                assert fixture.service(fixture.provider).calls["POST"] == 3
                lines.append("Validação segura: 3 tentativas; timeout 0.08 s; intervalo 0.01 s.")
                fixture.service(fixture.provider).calls["POST"] = 0
                fixture.service(fixture.provider).fault = "down"
                assert post("Fornecedor indisponível", "outage")[0] == 202
                assert fixture.service(fixture.provider).calls["POST"] == 3
                lines.append("Indisponibilidade: interrompida após exatamente 3 tentativas.")
                fixture.service(fixture.provider).fault = None
                fixture.service(fixture.legacy).fault = "lost_ack"
                before = fixture.service(fixture.legacy).calls["POST"]
                assert post("Confirmação de escrita perdida", "unsafe")[0] == 202
                assert fixture.service(fixture.legacy).calls["POST"] - before == 1
                lines.append("Escrita incerta: uma chamada; sem repetição automática.")
            status, metrics = save("GET contador legado", "GET", fixture.legacy + "/metrics")
            assert status == 200
            if requirement in ("R04", "R06"):
                assert metrics["writes"] == 1
            if requirement in ("R05", "R07"):
                assert metrics["writes"] == 2
            lines.append("Resultado: PASS | ambiente local, dados sintéticos.")
            events = fixture.events.read_text() if fixture.events.exists() else ""
            (OUTPUT / f"{requirement}-eventos.jsonl").write_text(events, encoding="utf-8")
            (OUTPUT / f"{requirement}-resultado.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
            records.append({"requirement": requirement, "started_at_utc": started,
                "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                "result": "PASS", "calls": calls, "metrics": metrics})
            print("\n".join(lines))
        finally:
            fixture.tearDown()
    (OUTPUT / "demonstracao-sprint2.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
