"""AgentVerse end-to-end test: the whole flow through the Projects Service API.

Scenario 1 (happy path)
    create project → POST /analyze → poll /projects/{id} + /projects/{id}/analysis (prints agent progress)
    → DONE, 4 agents OK, score 0–100, valid verdict, report_id → download the PDF (%PDF, saved to
    out/e2e-report.local.pdf) → the project's fields match the analysis (i.e. what the callback carried).
Scenario 2 (conflicts)
    while a project is ANALYZING: a second POST /analyze → 409, PUT → 409, DELETE → 409.

The stack must be running (docs/RUNNING.md: docker compose up, or scripts/run-local.ps1).
Only needs the standard library + httpx. Any service venv has httpx, e.g. (PowerShell, repo root):

    .\\projects-service\\.venv\\Scripts\\python scripts\\e2e_test.py                                   # :8001
    .\\projects-service\\.venv\\Scripts\\python scripts\\e2e_test.py --base http://localhost:5173/api  # via the UI proxy

Options: --timeout SECONDS (default 300), --out PATH, --keep (don't delete the test projects).
Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("financial", "technical", "market", "risk")
VERDICTS = {"GO", "GO_WITH_CONDITIONS", "NO_GO"}
POLL_INTERVAL_S = 2.0

PROJECT = {
    "title": "Épicerie fine en ligne « Sfax Gourmet » (test E2E)",
    "description": (
        "Plateforme de commande en ligne de produits du terroir tunisien (huile d’olive, harissa, dattes) "
        "livrés en moins de 24 h dans le Grand Sfax, puis expédiés vers la diaspora en Europe."
    ),
    "sector": "E-commerce alimentaire",
    "target_market": "Ménages du Grand Sfax et diaspora en Europe",
    "budget": 85000,
    "currency": "TND",
    "horizon_months": 18,
    "assumptions": "Panier moyen de 120 TND, 300 commandes par mois la première année.",
}


class Checks:
    def __init__(self) -> None:
        self.results: list[tuple[str, bool, str]] = []

    def __call__(self, name: str, ok: bool, detail: str = "") -> bool:
        self.results.append((name, bool(ok), detail))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}{f'  — {detail}' if detail else ''}", flush=True)
        return bool(ok)

    @property
    def failed(self) -> int:
        return sum(1 for _, ok, _ in self.results if not ok)


def section(title: str) -> None:
    print(f"\n== {title}", flush=True)


def agent_line(analysis: dict | None) -> str:
    if not analysis:
        return "analysis not available yet"
    agents = analysis.get("agents") or {}
    states = " ".join(f"{name}={(agents.get(name) or {}).get('status', '?')}" for name in AGENTS)
    return f"{analysis.get('status')}: {states}"


def wait_until_finished(client: httpx.Client, project_id: str, timeout_s: float, verbose: bool = True) -> tuple[dict, dict | None, float]:
    """Poll the project + its analysis until the project leaves ANALYZING. Returns (project, analysis, seconds)."""
    start = time.monotonic()
    last_line = None
    errors = 0
    project: dict = {}
    analysis: dict | None = None
    while time.monotonic() - start < timeout_s:
        try:
            project = client.get(f"/projects/{project_id}").raise_for_status().json()
            response = client.get(f"/projects/{project_id}/analysis")
            analysis = response.json() if response.status_code == 200 else analysis
            errors = 0
        except httpx.HTTPError as exc:
            errors += 1
            print(f"  [{time.monotonic() - start:5.1f}s] poll error ({exc.__class__.__name__}), retrying", flush=True)
            if errors >= 5:
                raise
        line = agent_line(analysis)
        if verbose and line != last_line:
            print(f"  [{time.monotonic() - start:5.1f}s] {line}", flush=True)
            last_line = line
        if project.get("status") not in (None, "ANALYZING"):
            # Re-read the analysis once: it may have been fetched just before the final state.
            response = client.get(f"/projects/{project_id}/analysis")
            if response.status_code == 200:
                analysis = response.json()
            return project, analysis, time.monotonic() - start
        time.sleep(POLL_INTERVAL_S)
    raise TimeoutError(f"project {project_id} still ANALYZING after {timeout_s:.0f} s")


def scenario_happy_path(client: httpx.Client, check: Checks, args: argparse.Namespace, created: list[str]) -> None:
    section("Scenario 1 — create, analyze, report")
    response = client.post("/projects", json=PROJECT)
    if not check("POST /projects → 201", response.status_code == 201, f"HTTP {response.status_code}"):
        return
    project = response.json()
    project_id = project["id"]
    created.append(project_id)
    check("new project is DRAFT, fields stored as sent (UTF-8)",
          project["status"] == "DRAFT" and project["title"] == PROJECT["title"], project_id)

    response = client.post(f"/projects/{project_id}/analyze")
    accepted = response.json() if response.status_code == 202 else {}
    if not check("POST /analyze → 202 ANALYZING", response.status_code == 202 and accepted.get("status") == "ANALYZING",
                 f"HTTP {response.status_code} {response.text[:200] if response.status_code != 202 else ''}"):
        return

    project, analysis, seconds = wait_until_finished(client, project_id, args.timeout)
    print(f"  analysis finished in {seconds:.1f} s", flush=True)
    check("project DONE", project["status"] == "DONE", f"status={project['status']} last_error={project.get('last_error')}")
    if not check("analysis view available", analysis is not None):
        return
    check("analysis DONE", analysis["status"] == "DONE", f"status={analysis['status']} error={analysis.get('error')}")
    check("analysis_id matches the one returned by /analyze", analysis["analysis_id"] == accepted["analysis_id"] == project["analysis_id"])
    agents = analysis.get("agents") or {}
    statuses = {name: (agents.get(name) or {}).get("status") for name in AGENTS}
    check("4 agents OK", all(s == "OK" for s in statuses.values()), str(statuses))
    for name in AGENTS:
        result = agents.get(name) or {}
        if result.get("status") == "OK":
            score = result.get("score")
            check(f"  {name}: score 0–100, summary, metrics",
                  isinstance(score, int) and 0 <= score <= 100 and bool(result.get("summary")) and bool(result.get("metrics")),
                  f"score={score}, {len(result.get('metrics') or [])} metrics, findings={len(result.get('findings') or [])}")

    synthesis = analysis.get("synthesis") or {}
    score = synthesis.get("overall_score")
    check("synthesis: overall_score 0–100", isinstance(score, int) and 0 <= score <= 100, f"score={score}")
    check("synthesis: valid verdict", synthesis.get("verdict") in VERDICTS, f"verdict={synthesis.get('verdict')}")
    check("synthesis: executive summary present", bool(synthesis.get("executive_summary")))
    check("report_id set", bool(project.get("report_id")) and bool(analysis.get("report_id")), f"report_id={project.get('report_id')}")

    section("Callback consistency (project ↔ analysis)")
    check("overall_score matches", project.get("overall_score") == score, f"{project.get('overall_score')} vs {score}")
    check("verdict matches", project.get("verdict") == synthesis.get("verdict"), f"{project.get('verdict')} vs {synthesis.get('verdict')}")
    check("report_id matches", project.get("report_id") == analysis.get("report_id"))
    check("no last_error", project.get("last_error") is None, str(project.get("last_error")))

    section("Report download (Projects Service → SOAP GetReport)")
    if project.get("report_id"):
        response = client.get(f"/projects/{project_id}/report")
        content = response.content
        disposition = response.headers.get("content-disposition", "")
        check("GET /report → 200 application/pdf", response.status_code == 200 and
              response.headers.get("content-type", "").startswith("application/pdf"), f"HTTP {response.status_code}")
        check("Content-Disposition with agentverse-*.pdf", "attachment" in disposition and "agentverse-" in disposition, disposition)
        check("content starts with %PDF", content[:4] == b"%PDF", f"{len(content)} bytes")
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(content)
        print(f"  saved {out} ({len(content):,} bytes)", flush=True)


def scenario_conflicts(client: httpx.Client, check: Checks, args: argparse.Namespace, created: list[str]) -> None:
    section("Scenario 2 — conflicts while ANALYZING")
    response = client.post("/projects", json={**PROJECT, "title": "Projet de test des conflits (E2E)"})
    if not check("POST /projects → 201", response.status_code == 201, f"HTTP {response.status_code}"):
        return
    project_id = response.json()["id"]
    created.append(project_id)
    check("first POST /analyze → 202", client.post(f"/projects/{project_id}/analyze").status_code == 202)
    second = client.post(f"/projects/{project_id}/analyze")
    check("second POST /analyze → 409", second.status_code == 409, f"HTTP {second.status_code} {second.text[:120]}")
    edit = client.put(f"/projects/{project_id}", json={**PROJECT, "title": "Modification refusée"})
    check("PUT while ANALYZING → 409", edit.status_code == 409, f"HTTP {edit.status_code}")
    delete = client.delete(f"/projects/{project_id}")
    check("DELETE while ANALYZING → 409", delete.status_code == 409, f"HTTP {delete.status_code}")
    project, _, seconds = wait_until_finished(client, project_id, args.timeout, verbose=False)
    check("conflict project finished afterwards", project["status"] in ("DONE", "FAILED"), f"{project['status']} after {seconds:.1f} s")


def main() -> int:
    # Before anything is printed (including --help): the Windows console defaults to cp1252, which has no « → ».
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:8001", help="Projects Service base URL (or http://localhost:5173/api)")
    parser.add_argument("--timeout", type=float, default=300, help="max seconds per analysis (default 300)")
    parser.add_argument("--out", default=str(REPO_ROOT / "out" / "e2e-report.local.pdf"), help="where to save the PDF")
    parser.add_argument("--keep", action="store_true", help="keep the test projects (default: delete them)")
    args = parser.parse_args()

    check = Checks()
    created: list[str] = []
    started = time.monotonic()
    print(f"AgentVerse E2E against {args.base}")

    with httpx.Client(base_url=args.base.rstrip("/"), timeout=30) as client:
        try:
            health = client.get("/health").json()
            check("GET /health", health.get("status") == "ok", str(health))
            scenario_happy_path(client, check, args, created)
            scenario_conflicts(client, check, args, created)
        except (httpx.HTTPError, TimeoutError, KeyError, ValueError) as exc:
            check("scenario ran to the end", False, f"{exc.__class__.__name__}: {exc}")
        finally:
            if not args.keep:
                for project_id in created:
                    try:
                        client.delete(f"/projects/{project_id}")
                    except httpx.HTTPError:
                        pass

    total = len(check.results)
    print(f"\n{total - check.failed}/{total} checks passed in {time.monotonic() - started:.1f} s"
          f"{'' if not check.failed else ' — FAILED: ' + ', '.join(n for n, ok, _ in check.results if not ok)}")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
