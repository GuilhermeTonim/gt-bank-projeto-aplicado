"""R10: demonstração final reproduzível, separada da campanha de 50 execuções."""
from pathlib import Path
from campaign_sprint3 import main as campaign


def main():
    for name in ("docs/DAS-final.md", "docs/cenarios-sprint3.md", "docs/contrato-api.json"):
        if not Path(name).is_file():
            raise FileNotFoundError(name)
    result = campaign(["--repetitions", "1", "--output", "evidencias/demonstracao-final"])
    if result:
        return result
    print("R10: DAS final e contrato presentes; cinco cenários demonstrados em HTTP real.")
    print("Demonstração de 5 execuções separada da campanha H1–H5 de 50 execuções.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
