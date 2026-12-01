from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
COLLECTOR_SCRIPT = REPO_ROOT / "infra" / "scripts" / "collect_metrics.py"


def test_unified_metrics_collector_cli_loc_ast_complexity_and_coverage(
    tmp_path: Path,
) -> None:
    assert COLLECTOR_SCRIPT.is_file(), "Script collect_metrics.py não encontrado."

    fake_coverage_json = tmp_path / "coverage.json"
    fake_coverage_json.write_text(
        json.dumps(
            {
                "totals": {
                    "num_statements": 2000,
                    "covered_lines": 1820,
                    "missing_lines": 180,
                    "percent_covered": 91.0,
                },
                "files": {
                    "app/core/security.py": {
                        "summary": {
                            "num_statements": 100,
                            "covered_lines": 95,
                            "missing_lines": 5,
                        }
                    },
                    "app/domains/core/finance/pos_service.py": {
                        "summary": {
                            "num_statements": 400,
                            "covered_lines": 360,
                            "missing_lines": 40,
                        }
                    },
                    "app/domains/piercing/services/service.py": {
                        "summary": {
                            "num_statements": 80,
                            "covered_lines": 76,
                            "missing_lines": 4,
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    out_doc = tmp_path / "METRICS.md"
    step_summary = tmp_path / "github_step_summary.md"

    env = os.environ.copy()
    env["GITHUB_STEP_SUMMARY"] = str(step_summary)

    proc = subprocess.run(
        [
            sys.executable,
            str(COLLECTOR_SCRIPT),
            "--coverage-json",
            str(fake_coverage_json),
            "--doc-path",
            str(out_doc),
            "--write-doc",
            "--github-summary",
            "--json",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"Erro no coletor: {proc.stderr}"

    payload = json.loads(proc.stdout)
    assert "totals" in payload
    assert "backend" in payload
    assert "frontend" in payload

    totals = payload["totals"]
    assert totals["files"] >= 80
    assert totals["total_lines"] >= 20000
    assert totals["code_lines_sloc"] >= 15000
    assert totals["fastapi_endpoints"] >= 50
    assert totals["backend_functions"] >= 150
    assert totals["backend_classes"] >= 80
    assert totals["backend_tests"] >= 29
    assert totals["backend_coverage_pct"] == 91.0

    # Complexidade Radon e ranking Top 5
    comp = payload["backend"]["app"]["complexity"]
    assert comp["average_cyclomatic_complexity"] > 0
    assert comp["average_maintainability_index"] > 0
    assert len(comp["top_5_complex_functions"]) == 5

    # Cobertura por domínio e arquivos com menor cobertura
    cov = payload["backend"]["coverage"]
    assert cov["available"] is True
    assert cov["covered_lines"] == 1820
    assert cov["missing_lines"] == 180
    assert len(cov["by_domain"]) == 3
    assert len(cov["lowest_5_files"]) == 3

    # Métricas do Frontend (quando Node.js está presente no ambiente)
    if payload["frontend"]["available"]:
        assert totals["frontend_functions_and_arrows"] >= 100
        assert totals["frontend_react_components"] >= 25
        assert totals["frontend_interfaces_and_types"] >= 50
        assert totals["frontend_feature_pages"] >= 20

    # Valida geração de docs/METRICS.md e GITHUB_STEP_SUMMARY
    assert out_doc.is_file()
    doc_text = out_doc.read_text(encoding="utf-8")
    assert "# Métricas de Engenharia & Cobertura de Testes" in doc_text
    assert "Top 5 Funções Mais Complexas" in doc_text
    assert "5 Arquivos com Menor Cobertura Relativa" in doc_text

    assert step_summary.is_file()
    summary_text = step_summary.read_text(encoding="utf-8")
    assert "Resumo de Métricas & Cobertura" in summary_text
    assert "91.00%" in summary_text
