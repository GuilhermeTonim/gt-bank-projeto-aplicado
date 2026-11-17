"""R08/R09: cinco cenários HTTP, com dez repetições isoladas por cenário."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import statistics
import time
import traceback
from gtbank import http, connect
from test_sprint1 import ADDRESS
from test_sprint2 import Sprint2

SCENARIOS = {
    "H1": "Reenvios sequenciais e concorrentes produzem um efeito",
    "H2": "Perda da confirmação, reinício e recuperação do mesmo pedido",
    "H3": "Lentidão e indisponibilidade respeitam limites e mantêm estado consultável",
    "H4": "Falha de integração identificada por eventos correlacionados",
    "H5": "Legado v1 e v2 preservam o contrato público",
}


def run_case(hypothesis, repetition, output):
    fixture = Sprint2()
    calls, checks = [], []
    record = {"hypothesis": hypothesis, "repetition": repetition,
              "scenario": SCENARIOS[hypothesis], "started_at_utc": datetime.now(timezone.utc).isoformat()}
    started = time.monotonic()
    fixture.setUp()
    def check(name, condition):
        checks.append({"criterion": name, "passed": bool(condition)})
        if not condition:
            raise AssertionError(name)
    def call(label, method, url, body=None, headers=None):
        begin = time.monotonic()
        status, result = http(method, url, body, headers)
        calls.append({"label": label, "method": method, "url": url, "status": status,
                      "response": result, "duration_ms": round((time.monotonic()-begin)*1000, 3)})
        return status, result
    def post(key="campaign"):
        return call("pedido", "POST", fixture.api + "/v1/customers/synthetic/address-requests",
                    ADDRESS, {"Idempotency-Key": key})
    def recover(operation):
        return call("recuperar", "POST", fixture.api +
                    f"/v1/customers/synthetic/address-requests/{operation}/recover", {})
    def state(operation):
        return call("consultar estado", "GET", fixture.api +
                    f"/v1/customers/synthetic/address-requests/{operation}")
    try:
        record["initial_writes"] = fixture.writes()
        check("Banco novo com zero alterações", record["initial_writes"] == 0)
        if hypothesis == "H1":
            status, original = post()
            check("Pedido inicial confirmado", status == 200 and original["state"] == "CONFIRMED")
            second = fixture.start("api", provider=fixture.provider, legacy=fixture.legacy)
            for _ in range(3):
                check("Reenvio sequencial devolve o mesmo pedido", post() == (200, original))
            # As quatro respostas são coletadas após a concorrência, sem depender da ordem das threads.
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(lambda index: http("POST", (fixture.api if index % 2 else second) +
                    "/v1/customers/synthetic/address-requests", ADDRESS,
                    {"Idempotency-Key": "campaign"}), range(4)))
            for status, result in replies:
                calls.append({"label": "reenvio concorrente", "method": "POST", "status": status, "response": result})
            check("Concorrência em duas instâncias preserva o resultado", all(reply == (200, original) for reply in replies))
            check("Legado recebeu uma chamada de escrita", fixture.service(fixture.legacy).calls["POST"] == 1)
        elif hypothesis == "H2":
            fixture.service(fixture.legacy).fault = "lost_ack"
            status, pending = post()
            operation = pending["request_id"]
            check("Escrita ocorreu e resposta perdida mantém pendência", status == 202 and pending["state"] == "PENDING" and fixture.writes() == 1)
            fixture.stop(fixture.api)
            fixture.api = fixture.start("api", provider=fixture.provider, legacy=fixture.legacy)
            check("SQLite preserva o estado após reinício", state(operation) == (200, pending))
            fixture.service(fixture.legacy).fault = None
            check("Recuperação confirma o mesmo pedido", recover(operation) == (200, {"request_id": operation, "state": "CONFIRMED"}))
            check("Recuperação não envia outra escrita", fixture.service(fixture.legacy).calls["POST"] == 1)
        elif hypothesis == "H3":
            provider = fixture.service(fixture.provider)
            provider.fault = "slow"
            begin = time.monotonic()
            status, pending = post("slow")
            elapsed = time.monotonic() - begin
            check("Lentidão retorna pendência em menos de 1,5 s na fixture", status == 202 and pending["state"] == "PENDING" and elapsed < 1.5)
            check("Lentidão usa exatamente três tentativas", provider.calls["POST"] == 3)
            check("Pendência pode ser consultada", state(pending["request_id"]) == (200, pending))
            time.sleep(.16)  # Encerrar as respostas lentas da fixture antes da fase seguinte.
            provider.fault, provider.calls["POST"] = "down", 0
            status, unavailable = post("outage")
            check("Indisponibilidade usa três tentativas e mantém pendência", status == 202 and unavailable["state"] == "PENDING" and provider.calls["POST"] == 3)
            check("Indisponibilidade permanece consultável", state(unavailable["request_id"]) == (200, unavailable))
            check("Falhas do fornecedor não gravam no legado", fixture.writes() == 0)
            provider.fault = None
            check("Após restabelecimento o pedido pode ser recuperado", recover(pending["request_id"])[1]["state"] == "CONFIRMED")
            record["controlled_delay_ms"] = 150
            record["slow_request_duration_ms"] = round(elapsed*1000, 3)
        elif hypothesis == "H4":
            fixture.service(fixture.legacy).fault = "lost_ack"
            status, pending = post()
            check("Perda da confirmação não produz confirmação indevida", status == 202 and pending["state"] == "PENDING")
            events = [json.loads(line) for line in fixture.events.read_text().splitlines()]
            operation = pending["request_id"]
            check("Identificador comum na API, fornecedor e legado", {e["correlation_id"] for e in events} == {operation} and
                  {e["service"] for e in events} == {"api", "provider", "legacy"})
            check("Registro identifica erro de transporte ao legado", any(e["service"] == "api" and
                  e["event"] == "legacy.write" and e["outcome"] == "unavailable" for e in events))
            check("Registro final da API informa pendência", any(e["service"] == "api" and
                  e["event"] == "request.result" and e["outcome"] == "PENDING" for e in events))
            allowed = {"service", "event", "correlation_id", "attempt", "outcome"}
            check("Esquema fechado não recebe dados cadastrais", all(set(e) == allowed for e in events))
        elif hypothesis == "H5":
            status1, first = post("version1")
            fixture.stop(fixture.api)
            fixture.stop(fixture.legacy)
            fixture.legacy = fixture.start("legacy", legacy_version=2)
            fixture.api = fixture.start("api", provider=fixture.provider, legacy=fixture.legacy, legacy_version=2)
            status2, second = post("version2")
            check("Mesmo POST público e resposta nas duas versões", status1 == status2 == 200 and
                  set(first) == set(second) == {"request_id", "state"} and first["state"] == second["state"] == "CONFIRMED")
            check("Consulta pública preservada nas duas versões", state(first["request_id"])[1] == first and state(second["request_id"])[1] == second)
            check("Reenvio em v2 preserva o identificador", post("version2") == (200, second))
            check("Duas intenções distintas produzem duas alterações", fixture.writes() == 2)
        expected_writes = 2 if hypothesis == "H5" else 1
        record["final_writes"] = fixture.writes()
        check("Contador final corresponde ao cenário", record["final_writes"] == expected_writes)
        record["result"] = "PASS"
    except Exception as error:
        record["result"] = "FAIL"
        record["error"] = str(error)
        record["traceback"] = traceback.format_exc()
    finally:
        record["duration_ms"] = round((time.monotonic()-started)*1000, 3)
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        record["checks"], record["calls"] = checks, calls
        record["policy"] = {"timeout_seconds": .08, "max_attempts": 3, "backoff_seconds": .01}
        record["reset"] = "Novo TemporaryDirectory, bancos SQLite e serviços por execução"
        case_dir = output / f"{hypothesis}-{repetition:02d}"
        case_dir.mkdir(parents=True, exist_ok=False)
        if fixture.events.exists():
            (case_dir / "events.jsonl").write_text(fixture.events.read_text(), encoding="utf-8")
        (case_dir / "result.json").write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        fixture.tearDown()
    return record


def aggregate(records, repetitions):
    expected = {(hypothesis, repetition) for hypothesis in SCENARIOS for repetition in range(1, repetitions+1)}
    actual = [(r["hypothesis"], r["repetition"]) for r in records]
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError("Campanha incompleta ou com execuções duplicadas")
    rows = []
    for hypothesis in SCENARIOS:
        cases = [r for r in records if r["hypothesis"] == hypothesis]
        durations = [r["duration_ms"] for r in cases]
        rows.append({"hypothesis": hypothesis, "executions": len(cases),
                     "passed": sum(r["result"] == "PASS" for r in cases),
                     "failed": sum(r["result"] != "PASS" for r in cases),
                     "min_ms": min(durations), "median_ms": round(statistics.median(durations),3),
                     "max_ms": max(durations)})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("evidencias/sprint-3"))
    args = parser.parse_args(argv)
    if not 1 <= args.repetitions <= 100:
        parser.error("repetitions deve estar entre 1 e 100")
    args.output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    records = [run_case(h, n, args.output) for h in SCENARIOS for n in range(1, args.repetitions+1)]
    summary = aggregate(records, args.repetitions)
    payload = {"started_at_utc": started, "finished_at_utc": datetime.now(timezone.utc).isoformat(),
               "python": platform.python_version(), "platform": platform.platform(),
               "repetitions_per_scenario": args.repetitions, "executions": len(records),
               "passed": sum(r["result"] == "PASS" for r in records),
               "failed": sum(r["result"] != "PASS" for r in records), "summary": summary,
               "scope": "PoC local, HTTP real, falhas controladas e dados sintéticos; sem inferência de confiabilidade em produção"}
    (args.output / "campaign.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    with (args.output / "results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["hypothesis", "repetition", "result", "duration_ms", "initial_writes", "final_writes"])
        writer.writeheader()
        for record in records:
            writer.writerow({key: record.get(key) for key in writer.fieldnames})
    lines = ["GT Bank | Sprint 3 | Campanha H1–H5", "Início UTC: " + started,
             "Estado restaurado: bancos e serviços novos em cada execução.",
             "Política: timeout 0,08 s; 3 tentativas seguras; intervalo 0,01 s."]
    for row in summary:
        lines.append(f'{row["hypothesis"]}: {row["passed"]}/{row["executions"]} PASS | falhas {row["failed"]} | mediana {row["median_ms"]} ms')
    lines += [f'TOTAL: {payload["passed"]}/{payload["executions"]} PASS; falhas: {payload["failed"]}.',
              "Durações incluem preparação parcial do cenário, falhas e chamadas; não medem SLA.",
              "Detalhes por execução: Hx-NN/result.json e events.jsonl."]
    (args.output / "summary.log").write_text("\n".join(lines)+"\n", encoding="utf-8")
    # O manifesto identifica os arquivos brutos; o próprio manifesto fica fora da lista.
    files = sorted(p for p in args.output.rglob("*") if p.is_file())
    (args.output / "SHA256SUMS.txt").write_text("".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.relative_to(args.output).as_posix()+"\n" for p in files))
    print("\n".join(lines))
    return 1 if payload["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
