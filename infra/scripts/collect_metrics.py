#!/usr/bin/env python3
"""
Coletor unificado e multiplataforma de métricas de código, complexidade ciclomática
e cobertura de testes (Backend Python/FastAPI + Frontend React/TypeScript).

Compatível com Windows (PowerShell) e Linux (Ubuntu / GitHub Actions), sem depender
de binários externos (`cloc`/`scc`) ou serviços pagos.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from radon.complexity import cc_rank, cc_visit
from radon.metrics import mi_rank, mi_visit
from radon.raw import analyze as radon_raw_analyze

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"
DOCS_METRICS_PATH = REPO_ROOT / "docs" / "METRICS.md"
DEFAULT_COVERAGE_JSON = BACKEND_DIR / "coverage.json"
DEFAULT_HTMLCOV_DIR = BACKEND_DIR / "htmlcov"
FRONTEND_COLLECTOR_SCRIPT = FRONTEND_DIR / "scripts" / "collect_frontend_metrics.mjs"

HTTP_ROUTE_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "options", "head"}
)
IGNORED_DIR_NAMES = frozenset(
    {".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "htmlcov"}
)


def _iter_py_files(base_dir: Path) -> list[Path]:
    if not base_dir.exists():
        return []
    result: list[Path] = []
    for path in base_dir.rglob("*.py"):
        if any(part in IGNORED_DIR_NAMES for part in path.parts):
            continue
        result.append(path)
    return sorted(result, key=lambda p: p.as_posix())


def _count_fastapi_decorators(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for dec in fn_node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if (
            isinstance(target, ast.Attribute)
            and target.attr in HTTP_ROUTE_METHODS
            and isinstance(target.value, ast.Name)
        ):
            counts[target.attr.upper()] += 1
    return counts


def collect_python_tree_metrics(
    base_dir: Path,
    *,
    rel_to: Path = REPO_ROOT,
    compute_complexity: bool = False,
) -> dict[str, Any]:
    py_files = _iter_py_files(base_dir)

    total_lines = 0
    sloc = 0
    comment_lines = 0
    blank_lines = 0

    classes_count = 0
    sync_functions_count = 0
    async_functions_count = 0
    test_functions_count = 0
    endpoints_total = 0
    endpoints_by_method: dict[str, int] = defaultdict(int)

    cc_blocks_all: list[dict[str, Any]] = []
    mi_scores: list[float] = []

    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        rel_posix = py_file.relative_to(rel_to).as_posix()

        raw = radon_raw_analyze(source)
        total_lines += raw.loc
        sloc += raw.sloc
        comment_lines += raw.single_comments + raw.multi
        blank_lines += raw.blank

        tree = ast.parse(source, filename=rel_posix)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes_count += 1
            elif isinstance(node, ast.FunctionDef):
                sync_functions_count += 1
                if node.name.startswith("test_"):
                    test_functions_count += 1
                for method_name, cnt in _count_fastapi_decorators(node).items():
                    endpoints_total += cnt
                    endpoints_by_method[method_name] += cnt
            elif isinstance(node, ast.AsyncFunctionDef):
                async_functions_count += 1
                if node.name.startswith("test_"):
                    test_functions_count += 1
                for method_name, cnt in _count_fastapi_decorators(node).items():
                    endpoints_total += cnt
                    endpoints_by_method[method_name] += cnt

        if compute_complexity:
            blocks = cc_visit(source)
            for b in blocks:
                # Ignora blocos de classe no ranking de funções, mantendo métodos e funções
                b_type = getattr(b, "letter", "")
                if b_type == "C":
                    continue
                classname = getattr(b, "classname", None)
                qualname = f"{classname}.{b.name}" if classname else b.name
                cc_blocks_all.append(
                    {
                        "file": rel_posix,
                        "lineno": b.lineno,
                        "name": qualname,
                        "complexity": b.complexity,
                        "rank": cc_rank(b.complexity),
                    }
                )
            if raw.sloc > 0 and py_file.name != "__init__.py":
                mi_val = float(mi_visit(source, multi=True))
                mi_scores.append(mi_val)

    result: dict[str, Any] = {
        "files_count": len(py_files),
        "total_lines": total_lines,
        "sloc": sloc,
        "comment_lines": comment_lines,
        "blank_lines": blank_lines,
        "classes": classes_count,
        "sync_functions": sync_functions_count,
        "async_functions": async_functions_count,
        "total_functions": sync_functions_count + async_functions_count,
        "test_functions": test_functions_count,
        "fastapi_endpoints": endpoints_total,
        "endpoints_by_method": dict(sorted(endpoints_by_method.items())),
    }

    if compute_complexity:
        avg_cc = (
            round(
                sum(item["complexity"] for item in cc_blocks_all) / len(cc_blocks_all),
                2,
            )
            if cc_blocks_all
            else 0.0
        )
        avg_mi = round(sum(mi_scores) / len(mi_scores), 2) if mi_scores else 100.0
        top_complex = sorted(
            cc_blocks_all,
            key=lambda x: (-int(x["complexity"]), str(x["file"]), int(x["lineno"])),
        )[:5]

        result["complexity"] = {
            "evaluated_functions_count": len(cc_blocks_all),
            "average_cyclomatic_complexity": avg_cc,
            "average_cyclomatic_rank": cc_rank(avg_cc),
            "average_maintainability_index": avg_mi,
            "average_maintainability_rank": mi_rank(avg_mi),
            "top_5_complex_functions": top_complex,
        }

    return result


def _classify_coverage_domain(posix_path: str) -> str:
    """Agrupa um caminho relativo de `app/` em seu domínio arquitetural."""
    clean = posix_path.lstrip("./")
    if clean.startswith("backend/"):
        clean = clean[len("backend/") :]
    if clean.startswith("app/"):
        sub = clean[len("app/") :]
    else:
        sub = clean

    parts = sub.split("/")
    if len(parts) == 1:
        return "app (bootstrap & cli)"
    if parts[0] == "core":
        return "app/core"
    if parts[0] == "api":
        return "app/api"
    if parts[0] == "domains" and len(parts) >= 3 and not parts[2].endswith(".py"):
        return f"domains/{parts[1]}/{parts[2]}"
    if parts[0] == "domains" and len(parts) >= 2:
        return f"domains/{parts[1]}"
    return f"app/{parts[0]}"


def parse_coverage_report(coverage_json_path: Path) -> dict[str, Any]:
    if not coverage_json_path.is_file():
        return {
            "available": False,
            "percent_covered": 0.0,
            "num_statements": 0,
            "covered_lines": 0,
            "missing_lines": 0,
            "by_domain": [],
            "lowest_5_files": [],
        }

    raw_data = json.loads(coverage_json_path.read_text(encoding="utf-8"))
    totals = raw_data.get("totals", {})
    files_map: dict[str, Any] = raw_data.get("files", {})

    domain_acc: dict[str, dict[str, int]] = defaultdict(
        lambda: {"files": 0, "num_statements": 0, "covered_lines": 0, "missing_lines": 0}
    )
    per_file_rows: list[dict[str, Any]] = []

    for raw_file_path, info in files_map.items():
        norm_path = raw_file_path.replace("\\", "/")
        if norm_path.endswith("/__init__.py") or norm_path == "__init__.py":
            continue

        summary = info.get("summary", {})
        stmts = int(summary.get("num_statements", 0))
        covered = int(summary.get("covered_lines", 0))
        missing = int(summary.get("missing_lines", 0))
        pct = round((covered / stmts * 100.0), 2) if stmts > 0 else 100.0

        if not norm_path.startswith("backend/") and norm_path.startswith("app/"):
            display_path = f"backend/{norm_path}"
        else:
            display_path = norm_path

        domain = _classify_coverage_domain(norm_path)
        d_entry = domain_acc[domain]
        d_entry["files"] += 1
        d_entry["num_statements"] += stmts
        d_entry["covered_lines"] += covered
        d_entry["missing_lines"] += missing

        if stmts > 0:
            per_file_rows.append(
                {
                    "file": display_path,
                    "num_statements": stmts,
                    "covered_lines": covered,
                    "missing_lines": missing,
                    "percent_covered": pct,
                }
            )

    by_domain: list[dict[str, Any]] = []
    for domain_name, vals in sorted(domain_acc.items(), key=lambda kv: kv[0]):
        stmts = vals["num_statements"]
        cov = vals["covered_lines"]
        pct = round((cov / stmts * 100.0), 2) if stmts > 0 else 100.0
        by_domain.append(
            {
                "domain": domain_name,
                "files": vals["files"],
                "num_statements": stmts,
                "covered_lines": cov,
                "missing_lines": vals["missing_lines"],
                "percent_covered": pct,
            }
        )

    lowest_5 = sorted(
        per_file_rows,
        key=lambda r: (float(r["percent_covered"]), -int(r["missing_lines"]), str(r["file"])),
    )[:5]

    total_stmts = int(totals.get("num_statements", 0))
    total_covered = int(totals.get("covered_lines", 0))
    total_missing = int(totals.get("missing_lines", 0))
    total_pct = round(
        float(
            totals.get(
                "percent_covered",
                (total_covered / total_stmts * 100.0) if total_stmts else 0.0,
            )
        ),
        2,
    )

    return {
        "available": True,
        "percent_covered": total_pct,
        "num_statements": total_stmts,
        "covered_lines": total_covered,
        "missing_lines": total_missing,
        "by_domain": by_domain,
        "lowest_5_files": lowest_5,
    }


def run_pytest_coverage(
    *,
    coverage_json_path: Path = DEFAULT_COVERAGE_JSON,
    htmlcov_dir: Path = DEFAULT_HTMLCOV_DIR,
) -> None:
    env = os.environ.copy()
    env.setdefault("APP_ENV", "test")
    env.setdefault("AUTO_SEED_SUPERADMIN", "false")

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "--cov=app",
        "--cov-report=term-missing",
        f"--cov-report=json:{coverage_json_path}",
        f"--cov-report=html:{htmlcov_dir}",
    ]
    proc = subprocess.run(cmd, cwd=BACKEND_DIR, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Execução do Pytest com cobertura falhou (exit code {proc.returncode})."
        )


def collect_frontend_metrics() -> dict[str, Any]:
    node_bin = shutil.which("node")
    if node_bin is None or not FRONTEND_COLLECTOR_SCRIPT.is_file():
        return {
            "available": False,
            "total_files": 0,
            "total_lines": 0,
            "code_lines": 0,
            "comment_lines": 0,
            "blank_lines": 0,
            "by_extension": {},
            "ast": {
                "function_declarations": 0,
                "arrow_functions": 0,
                "function_expressions": 0,
                "method_declarations": 0,
                "total_functions_and_components": 0,
                "react_components": 0,
                "interfaces": 0,
                "type_aliases": 0,
                "total_interfaces_and_types": 0,
            },
            "feature_pages_count": 0,
            "feature_pages": [],
        }

    proc = subprocess.run(
        [node_bin, str(FRONTEND_COLLECTOR_SCRIPT)],
        cwd=FRONTEND_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    parsed = json.loads(proc.stdout)
    parsed["available"] = True
    return parsed


def _get_git_commit_short() -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return "unknown"
    proc = subprocess.run(
        [
            git_bin,
            "-c",
            f"safe.directory={REPO_ROOT.as_posix()}",
            "-C",
            str(REPO_ROOT),
            "rev-parse",
            "--short",
            "HEAD",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "unknown"


def collect_all_metrics(
    *,
    coverage_json_path: Path = DEFAULT_COVERAGE_JSON,
    include_frontend: bool = True,
) -> dict[str, Any]:
    backend_app = collect_python_tree_metrics(
        BACKEND_DIR / "app", compute_complexity=True
    )
    backend_tests = collect_python_tree_metrics(
        BACKEND_DIR / "tests", compute_complexity=False
    )
    backend_migrations = collect_python_tree_metrics(
        BACKEND_DIR / "alembic" / "versions", compute_complexity=False
    )
    coverage = parse_coverage_report(coverage_json_path)
    frontend = (
        collect_frontend_metrics()
        if include_frontend
        else {
            "available": False,
            "total_files": 0,
            "total_lines": 0,
            "code_lines": 0,
            "comment_lines": 0,
            "blank_lines": 0,
            "by_extension": {},
            "ast": {
                "total_functions_and_components": 0,
                "react_components": 0,
                "total_interfaces_and_types": 0,
            },
            "feature_pages_count": 0,
            "feature_pages": [],
        }
    )

    grand_total_files = (
        backend_app["files_count"]
        + backend_tests["files_count"]
        + backend_migrations["files_count"]
        + frontend["total_files"]
    )
    grand_total_lines = (
        backend_app["total_lines"]
        + backend_tests["total_lines"]
        + backend_migrations["total_lines"]
        + frontend["total_lines"]
    )
    grand_total_sloc = (
        backend_app["sloc"]
        + backend_tests["sloc"]
        + backend_migrations["sloc"]
        + frontend["code_lines"]
    )

    return {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": _get_git_commit_short(),
        "totals": {
            "files": grand_total_files,
            "total_lines": grand_total_lines,
            "code_lines_sloc": grand_total_sloc,
            "backend_functions": backend_app["total_functions"],
            "backend_classes": backend_app["classes"],
            "backend_tests": backend_tests["test_functions"],
            "fastapi_endpoints": backend_app["fastapi_endpoints"],
            "frontend_functions_and_arrows": frontend["ast"][
                "total_functions_and_components"
            ],
            "frontend_react_components": frontend["ast"]["react_components"],
            "frontend_interfaces_and_types": frontend["ast"][
                "total_interfaces_and_types"
            ],
            "frontend_feature_pages": frontend["feature_pages_count"],
            "backend_coverage_pct": coverage["percent_covered"],
        },
        "backend": {
            "app": backend_app,
            "tests": backend_tests,
            "migrations": backend_migrations,
            "coverage": coverage,
        },
        "frontend": frontend,
    }


def render_metrics_markdown(data: dict[str, Any], *, compact: bool = False) -> str:
    t = data["totals"]
    b_app = data["backend"]["app"]
    b_tests = data["backend"]["tests"]
    b_mig = data["backend"]["migrations"]
    cov = data["backend"]["coverage"]
    fe = data["frontend"]
    comp = b_app["complexity"]

    cov_str = (
        f"**{cov['percent_covered']:.2f}%** ({cov['covered_lines']} / {cov['num_statements']} stmts)"
        if cov["available"]
        else "Não coletada (`--run-coverage` pendente)"
    )

    lines: list[str] = []
    if compact:
        lines.append("## 📊 Resumo de Métricas & Cobertura — Studio Flow SaaS")
    else:
        lines.append("# Métricas de Engenharia & Cobertura de Testes — Studio Flow SaaS")
        lines.append("")
        lines.append(
            "Relatório consolidado gerado automaticamente pelo coletor determinístico "
            "`infra/scripts/collect_metrics.py` (Python AST + `radon` + `pytest-cov` + TypeScript Compiler API)."
        )

    lines.extend(
        [
            "",
            f"- **Gerado em (UTC):** `{data['generated_at_utc']}`",
            f"- **Commit Base:** `{data['git_commit']}`",
            f"- **Cobertura Global Backend (`app/`):** {cov_str}",
            "",
            "---",
            "",
            "## 1. Visão Consolidada de Volume de Código (LOC)",
            "",
            "| Escopo | Arquivos | Linhas Totais | Código (SLOC) | Comentários / Docstrings | Em Branco |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
            f"| **Backend Aplicação (`backend/app/`)** | {b_app['files_count']} | {b_app['total_lines']} | {b_app['sloc']} | {b_app['comment_lines']} | {b_app['blank_lines']} |",
            f"| **Backend Testes (`backend/tests/`)** | {b_tests['files_count']} | {b_tests['total_lines']} | {b_tests['sloc']} | {b_tests['comment_lines']} | {b_tests['blank_lines']} |",
            f"| **Migrations Alembic (`alembic/versions/`)** | {b_mig['files_count']} | {b_mig['total_lines']} | {b_mig['sloc']} | {b_mig['comment_lines']} | {b_mig['blank_lines']} |",
            f"| **Frontend SPA (`frontend/src/`)** | {fe['total_files']} | {fe['total_lines']} | {fe['code_lines']} | {fe['comment_lines']} | {fe['blank_lines']} |",
            f"| **Total Consolidado** | **{t['files']}** | **{t['total_lines']}** | **{t['code_lines_sloc']}** | **{b_app['comment_lines'] + b_tests['comment_lines'] + b_mig['comment_lines'] + fe['comment_lines']}** | **{b_app['blank_lines'] + b_tests['blank_lines'] + b_mig['blank_lines'] + fe['blank_lines']}** |",
            "",
            "---",
            "",
            "## 2. Inventário Estrutural (AST Backend & Frontend)",
            "",
            "| Indicador Arquitetural | Valor | Detalhamento |",
            "| :--- | ---: | :--- |",
            f"| **Endpoints HTTP FastAPI** | **{b_app['fastapi_endpoints']}** | "
            + ", ".join(f"`{m}`: {c}" for m, c in b_app["endpoints_by_method"].items())
            + " |",
            f"| **Classes Python (`app/`)** | **{b_app['classes']}** | Modelos ORM, Repositórios Multi-Tenant, Schemas Pydantic e Enums |",
            f"| **Funções Backend (`app/`)** | **{b_app['total_functions']}** | `{b_app['async_functions']}` assíncronas (`async def`) + `{b_app['sync_functions']}` síncronas (`def`) |",
            f"| **Casos de Teste Pytest (`test_*`)** | **{b_tests['test_functions']}** | Distribuídos em `{b_tests['files_count']}` módulos de teste |",
            f"| **Componentes React (`.tsx`)** | **{fe['ast']['react_components']}** | `{fe['feature_pages_count']}` páginas em `src/features/` + componentes reutilizáveis |",
            f"| **Funções & Handlers Frontend** | **{fe['ast']['total_functions_and_components']}** | `FunctionDeclaration` ({fe['ast'].get('function_declarations', 0)}) + `ArrowFunction` ({fe['ast'].get('arrow_functions', 0)}) + `FunctionExpression` ({fe['ast'].get('function_expressions', 0)}) |",
            f"| **Contratos TypeScript (`interface`/`type`)** | **{fe['ast']['total_interfaces_and_types']}** | `{fe['ast'].get('interfaces', 0)}` interfaces + `{fe['ast'].get('type_aliases', 0)}` type aliases |",
            "",
            "---",
            "",
            "## 3. Qualidade & Complexidade Ciclomática Backend (`radon`)",
            "",
            f"- **Complexidade Ciclomática Média (`app/`):** **`{comp['average_cyclomatic_complexity']}`** ( Nota **`{comp['average_cyclomatic_rank']}`** em `{comp['evaluated_functions_count']}` funções/métodos avaliados )",
            f"- **Índice de Manutenibilidade Médio (`MI`):** **`{comp['average_maintainability_index']}`** ( Nota **`{comp['average_maintainability_rank']}`** )",
            "",
            "### Top 5 Funções Mais Complexas (Pontos de Atenção para Refatoração)",
            "",
            "| # | Função / Método | Arquivo | Linha | Complexidade | Rank |",
            "| :---: | :--- | :--- | ---: | ---: | :---: |",
        ]
    )

    for idx, fn in enumerate(comp["top_5_complex_functions"], start=1):
        lines.append(
            f"| {idx} | `{fn['name']}` | `{fn['file']}` | {fn['lineno']} | **{fn['complexity']}** | `{fn['rank']}` |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Cobertura de Testes Backend por Domínio (`pytest-cov`)",
            "",
        ]
    )

    if not cov["available"]:
        lines.append(
            "> Execute `python infra/scripts/collect_metrics.py --run-coverage --write-doc` para incluir os dados de cobertura."
        )
    else:
        lines.extend(
            [
                f"- **Statements Totais (`app/`):** `{cov['num_statements']}`",
                f"- **Linhas Cobertas:** `{cov['covered_lines']}`",
                f"- **Linhas Descobertas:** `{cov['missing_lines']}`",
                f"- **Percentual Total de Cobertura:** **`{cov['percent_covered']:.2f}%`**",
                "",
                "### Cobertura por Domínio Arquitetural",
                "",
                "| Domínio / Módulo | Arquivos | Statements | Cobertas | Descobertas | Cobertura (%) |",
                "| :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for d in cov["by_domain"]:
            lines.append(
                f"| `{d['domain']}` | {d['files']} | {d['num_statements']} | {d['covered_lines']} | {d['missing_lines']} | **{d['percent_covered']:.2f}%** |"
            )

        if not compact and cov["lowest_5_files"]:
            lines.extend(
                [
                    "",
                    "### 5 Arquivos com Menor Cobertura Relativa",
                    "",
                    "| Arquivo | Statements | Cobertas | Descobertas | Cobertura (%) |",
                    "| :--- | ---: | ---: | ---: | ---: |",
                ]
            )
            for lf in cov["lowest_5_files"]:
                lines.append(
                    f"| `{lf['file']}` | {lf['num_statements']} | {lf['covered_lines']} | {lf['missing_lines']} | **{lf['percent_covered']:.2f}%** |"
                )

    if not compact and fe.get("available"):
        lines.extend(
            [
                "",
                "---",
                "",
                "## 5. Quebra do Frontend por Extensão (`frontend/src/`)",
                "",
                "| Extensão | Arquivos | Linhas Totais | Código (SLOC) | Comentários | Em Branco |",
                "| :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for ext, stats in fe["by_extension"].items():
            lines.append(
                f"| `{ext}` | {stats['files']} | {stats['total_lines']} | {stats['code_lines']} | {stats['comment_lines']} | {stats['blank_lines']} |"
            )

        lines.extend(
            [
                "",
                "### Páginas Operacionais Mapeadas (`src/features/*Page.tsx`)",
                "",
            ]
        )
        for pg in fe["feature_pages"]:
            lines.append(f"- `frontend/{pg}`")

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Coletor unificado de métricas de código e cobertura (Backend + Frontend)."
    )
    parser.add_argument(
        "--run-coverage",
        action="store_true",
        help="Executa pytest --cov=app antes de consolidar as métricas.",
    )
    parser.add_argument(
        "--coverage-json",
        type=Path,
        default=DEFAULT_COVERAGE_JSON,
        help="Caminho do arquivo coverage.json do backend.",
    )
    parser.add_argument(
        "--write-doc",
        action="store_true",
        help="Atualiza docs/METRICS.md com o relatório completo em Markdown.",
    )
    parser.add_argument(
        "--doc-path",
        type=Path,
        default=DOCS_METRICS_PATH,
        help="Caminho de saída do documento Markdown (padrão: docs/METRICS.md).",
    )
    parser.add_argument(
        "--github-summary",
        action="store_true",
        help="Anexa o resumo compacto em GITHUB_STEP_SUMMARY (quando definido no CI).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Imprime todas as métricas consolidadas em JSON no stdout.",
    )
    args = parser.parse_args(argv)

    if args.run_coverage:
        run_pytest_coverage(coverage_json_path=args.coverage_json)

    metrics = collect_all_metrics(coverage_json_path=args.coverage_json)

    if args.write_doc:
        args.doc_path.parent.mkdir(parents=True, exist_ok=True)
        full_md = render_metrics_markdown(metrics, compact=False)
        args.doc_path.write_text(full_md, encoding="utf-8")

    if args.github_summary:
        summary_env = os.getenv("GITHUB_STEP_SUMMARY")
        summary_md = render_metrics_markdown(metrics, compact=True)
        if summary_env:
            summary_path = Path(summary_env)
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            with summary_path.open("a", encoding="utf-8") as fh:
                fh.write(summary_md + "\n")
        else:
            sys.stdout.write(summary_md + "\n")

    if args.json:
        sys.stdout.write(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n")
    elif not args.github_summary:
        t = metrics["totals"]
        sys.stdout.write(
            f"[Metrics] Arquivos={t['files']} | Linhas Totais={t['total_lines']} "
            f"(SLOC={t['code_lines_sloc']}) | Endpoints={t['fastapi_endpoints']} | "
            f"Funções Backend={t['backend_functions']} | Funções/Arrows Frontend={t['frontend_functions_and_arrows']} | "
            f"Cobertura Backend={t['backend_coverage_pct']:.2f}%\n"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
