"""HarborForge Live: browse the generated Harbor tasks and grade solutions live."""

from __future__ import annotations

import asyncio
import json
import threading
import tomllib
from pathlib import Path

import markdown
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from verifier import TASKS, ROOT, ensure_pristine, run

app = FastAPI(title="HarborForge Live")
HERE = Path(__file__).resolve().parent
RUN_SEM = threading.Semaphore(2)  # keep the free tier responsive
ORDER = ["param_types", "command_routing", "option_parsing", "help_formatting", "shell_completion"]


def _task(slug: str) -> Path:
    d = TASKS / slug
    if "/" in slug or ".." in slug or not d.is_dir():
        raise HTTPException(404, "unknown task")
    return d


def _summary(d: Path) -> dict:
    meta = tomllib.loads((d / "task.toml").read_text())["metadata"]
    instr = (d / "instruction.md").read_text()
    title = instr.strip().splitlines()[0].lstrip("# ").strip()
    if len(title) > 90:
        title = title[:87] + "..."
    return {
        "slug": d.name, "title": title, "subsystem": meta.get("subsystem"),
        "difficulty": meta.get("difficulty"),
        "f2p": len(json.loads((d / "tests" / "fail_to_pass.json").read_text())),
        "p2p": len(json.loads((d / "tests" / "pass_to_pass.json").read_text())),
        "patch_lines": (d / "solution" / "patch.diff").read_text().count("\n"),
    }


@app.on_event("startup")
def _warm() -> None:
    ensure_pristine()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(HERE / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/overview")
def overview() -> dict:
    m = json.loads((ROOT / "docs" / "metrics.json").read_text())
    tasks = sorted((_summary(d) for d in TASKS.iterdir() if d.is_dir()),
                   key=lambda t: ORDER.index(t["subsystem"]) if t["subsystem"] in ORDER else 99)
    return {
        "tasks": tasks,
        "metrics": {
            "validated_tasks": m["validated_tasks"], "llm_calls": m["llm_calls"],
            "tokens": m["tokens"], "latency_ms": m["latency_ms"], "cost_usd": m["cost_usd"],
            "latest_mutants": m["latest_mutants"], "latest_mutants_killed": m["latest_mutants_killed"],
            "mutants": m["mutants"], "mutants_killed": m["mutants_killed"],
            "validation_attempts": m["validation_attempts"], "runs": m["runs"],
            "baseline_checks": m["baseline_checks"], "llm_by_model": m["llm_by_model"],
        },
    }


@app.get("/api/tasks/{slug}")
def task_detail(slug: str) -> dict:
    d = _task(slug)
    tests = {f.name: f.read_text() for f in sorted((d / "tests").glob("test_feature_*.py"))}
    return {
        **_summary(d),
        "instruction_html": markdown.markdown((d / "instruction.md").read_text(),
                                              extensions=["fenced_code", "tables"]),
        "task_toml": (d / "task.toml").read_text(),
        "patch": (d / "solution" / "patch.diff").read_text(),
        "tests": tests,
        "dockerfile": (d / "environment" / "Dockerfile").read_text(),
        "fail_to_pass": json.loads((d / "tests" / "fail_to_pass.json").read_text()),
    }


@app.post("/api/run")
async def run_task(request: Request) -> StreamingResponse:
    body = await request.json()
    slug, mode = body.get("task", ""), body.get("mode", "oracle")
    if mode not in {"nop", "oracle", "custom"}:
        raise HTTPException(400, "mode must be nop, oracle or custom")
    _task(slug)
    patch = body.get("patch") if mode == "custom" else None
    if patch is not None and len(patch) > 200_000:
        raise HTTPException(413, "patch too large")

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def worker() -> None:
        with RUN_SEM:
            try:
                for ev in run(slug, mode, patch):
                    loop.call_soon_threadsafe(queue.put_nowait, ev)
            except Exception as exc:  # noqa: BLE001
                loop.call_soon_threadsafe(queue.put_nowait, {"type": "error", "msg": repr(exc)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=worker, daemon=True).start()

    async def stream():
        while True:
            ev = await queue.get()
            if ev is None:
                break
            yield json.dumps(ev) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.exception_handler(404)
async def nf(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"error": getattr(exc, "detail", "not found")}, status_code=404)
