"""Executa a validação em uma cópia isolada e guarda os registros da execução."""
import ast
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts" / "ci" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
SOURCES = ["gtbank.py", "resilience.py", "test_sprint1.py", "test_sprint2.py",
           "demo.py", "validar_entrega.py", "demo_sprint2.py", "campaign_sprint3.py",
           "test_campaign_sprint3.py", "demo_sprint3.py"]

def main():
    OUTPUT.mkdir(parents=True, exist_ok=False)
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    context = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "commit": os.environ.get("GITHUB_SHA") or (revision.stdout.strip() if revision.returncode == 0 else None),
        "event": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "head_branch": os.environ.get("GITHUB_HEAD_REF"),
        "base_branch": os.environ.get("GITHUB_BASE_REF"),
        "run_id": os.environ.get("GITHUB_RUN_ID"),
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
    }
    (OUTPUT / "contexto-execucao.json").write_text(json.dumps(context, indent=2), encoding="utf-8")
    print("Registros:", OUTPUT.relative_to(ROOT))
    for name in SOURCES:
        ast.parse((ROOT / name).read_text(encoding="utf-8"), filename=name)
    contract = json.loads((ROOT / "docs" / "contrato-api.json").read_text(encoding="utf-8"))
    if contract.get("openapi") != "3.0.3":
        raise ValueError("Versão OpenAPI inesperada")
    with tempfile.TemporaryDirectory(prefix="gtbank-ci-") as workspace:
        work = Path(workspace)
        for name in SOURCES:
            shutil.copy2(ROOT / name, work / name)
        shutil.copytree(ROOT / "docs", work / "docs")
        (work / "evidencias").mkdir()
        results = []
        for script in ("validar_entrega.py", "test_sprint2.py", "demo_sprint2.py",
                       "test_campaign_sprint3.py", "campaign_sprint3.py", "demo_sprint3.py"):
            result = subprocess.run([sys.executable, script], cwd=work,
                capture_output=True, text=True, encoding="utf-8", timeout=120)
            results.append(result)
            print(result.stdout, end="")
            print(result.stderr, end="", file=sys.stderr)
            if result.returncode:
                break
        (OUTPUT / "console.log").write_text("\n".join(r.stdout + r.stderr for r in results), encoding="utf-8")
        for source in (work / "evidencias").rglob("*"):
            if source.is_file():
                target = OUTPUT / source.relative_to(work / "evidencias")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        return results[-1].returncode

if __name__ == "__main__":
    raise SystemExit(main())
