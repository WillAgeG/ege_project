#!/usr/bin/env python3
"""Параллельный раннер автотестов проекта (pytest по файлам + JSC/Node JS smoke-проверки) без внешних зависимостей."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
JSC_MACOS = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
_HEAVY_ORDER = (
    "test_ops_monitoring.py",
    "test_server.py",
    "test_teacher_agent_api.py",
    "test_prod_hardening.py",
    "test_marketplace_api.py",
    "test_chat.py",
)
_PASSED_RE = re.compile(r"(\d+)\s+passed")
_SKIPPED_RE = re.compile(r"(\d+)\s+skipped")
_FAILED_RE = re.compile(r"(\d+)\s+(?:failed|error)")


@dataclass(slots=True)
class TaskResult:
    name: str
    kind: str  # "py" | "js"
    ok: bool
    elapsed_sec: float
    passed: int
    skipped: int
    failed: int
    output: str


def _resolve_python() -> str:
    venv_py = ROOT_DIR / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _resolve_js_runner() -> str | None:
    if JSC_MACOS.is_file():
        return str(JSC_MACOS)
    for candidate in ("jsc", "node"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _discover_py_tasks(tests_dir: Path) -> list[Path]:
    files = sorted(tests_dir.glob("test_*.py"))
    priority = {name: idx for idx, name in enumerate(_HEAVY_ORDER)}
    return sorted(files, key=lambda p: (priority.get(p.name, len(_HEAVY_ORDER)), p.name))


def _parse_pytest_counts(text: str) -> tuple[int, int, int]:
    passed_m = _PASSED_RE.findall(text)
    skipped_m = _SKIPPED_RE.findall(text)
    failed_m = _FAILED_RE.findall(text)
    passed = int(passed_m[-1]) if passed_m else 0
    skipped = int(skipped_m[-1]) if skipped_m else 0
    failed = int(failed_m[-1]) if failed_m else 0
    return passed, skipped, failed


def _run_pytest_file(py_exe: str, test_file: Path, base_env: dict[str, str]) -> TaskResult:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [py_exe, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)],
        cwd=str(ROOT_DIR),
        env=base_env,
        capture_output=True,
        text=True,
    )
    elapsed = time.perf_counter() - t0
    combined = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    passed, skipped, failed = _parse_pytest_counts(combined)
    ok = proc.returncode == 0
    if not ok and failed == 0:
        failed = 1
    return TaskResult(
        name=test_file.name,
        kind="py",
        ok=ok,
        elapsed_sec=elapsed,
        passed=passed,
        skipped=skipped,
        failed=failed,
        output=combined.strip(),
    )


def _run_js_check(js_exe: str, name: str, script_rel: str, extra_env: dict[str, str], base_env: dict[str, str]) -> TaskResult:
    env = dict(base_env)
    env.update(extra_env)
    t0 = time.perf_counter()
    proc = subprocess.run(
        [js_exe, script_rel],
        cwd=str(ROOT_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    elapsed = time.perf_counter() - t0
    combined = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    ok = proc.returncode == 0 and "APP_SMOKE_TESTS_OK" in combined
    return TaskResult(
        name=name,
        kind="js",
        ok=ok,
        elapsed_sec=elapsed,
        passed=1 if ok else 0,
        skipped=0,
        failed=0 if ok else 1,
        output=combined.strip(),
    )


def main(argv: list[str] | None = None) -> int:
    default_workers = min(os.cpu_count() or 4, 8)
    parser = argparse.ArgumentParser(description="Параллельный запуск pytest и JS smoke-тестов Вектор.")
    parser.add_argument("-j", "--workers", type=int, default=default_workers, help=f"Число воркеров (по умолч. {default_workers})")
    parser.add_argument("--py-only", action="store_true", help="Запустить только pytest")
    parser.add_argument("--js-only", action="store_true", help="Запустить только JS smoke-тесты")
    args = parser.parse_args(argv)

    run_py = not args.js_only
    run_js = not args.py_only
    py_exe = _resolve_python()
    js_exe = _resolve_js_runner() if run_js else None

    env = dict(os.environ)
    env.setdefault("VEKTOR_FAST_TEST_SQLITE", "1")

    futures = []
    t_wall0 = time.perf_counter()

    py_tasks = _discover_py_tasks(ROOT_DIR / "tests") if run_py else []
    js_tasks: list[tuple[str, str, dict[str, str]]] = []
    if run_js and js_exe:
        js_tasks = [
            ("check_app.js", "tests/check_app.js", {}),
            ("check_app.js [ANTIGRAVITY=1]", "tests/check_app.js", {"EGE_ANTIGRAVITY": "1"}),
        ]

    total_tasks = len(py_tasks) + len(js_tasks)
    if total_tasks == 0:
        print("Нет задач для запуска.")
        return 1

    workers = max(1, min(int(args.workers or 1), total_tasks))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for tf in py_tasks:
            futures.append(pool.submit(_run_pytest_file, py_exe, tf, env))
        for j_name, j_script, j_env in js_tasks:
            futures.append(pool.submit(_run_js_check, js_exe, j_name, j_script, j_env, env))

        results: list[TaskResult] = [fut.result() for fut in as_completed(futures)]

    wall_elapsed = time.perf_counter() - t_wall0
    results.sort(key=lambda r: r.elapsed_sec, reverse=True)

    py_res = [r for r in results if r.kind == "py"]
    js_res = [r for r in results if r.kind == "js"]
    failed_res = [r for r in results if not r.ok]

    for r in results:
        status = "PASS" if r.ok else "FAIL"
        detail = f"{r.passed} passed, {r.skipped} skipped" if r.kind == "py" else ("OK" if r.ok else "ERROR")
        print(f"[{status}] {r.name:<34} {r.elapsed_sec:5.2f}s  ({detail})")

    if failed_res:
        print("\n--- FAILURES ---")
        for r in failed_res:
            print(f"\n=== {r.name} ===\n{r.output}")

    py_passed = sum(r.passed for r in py_res)
    py_skipped = sum(r.skipped for r in py_res)
    py_failed = sum(r.failed for r in py_res)
    print(f"\nSummary (workers={workers}, wall={wall_elapsed:.2f}s):")
    if py_res:
        print(f"  pytest: {py_passed} passed, {py_skipped} skipped, {py_failed} failed ({len(py_res)} files)")
    if js_res:
        js_ok = sum(1 for r in js_res if r.ok)
        print(f"  js:     {js_ok}/{len(js_res)} passed ({Path(js_exe).name})")

    return 1 if failed_res else 0


if __name__ == "__main__":
    raise SystemExit(main())
