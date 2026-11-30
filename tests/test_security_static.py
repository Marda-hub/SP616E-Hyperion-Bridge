"""AST-based static security gate and Private->Public PII/path hygiene checks."""

from __future__ import annotations

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = PROJECT_ROOT / "src" / "sp616e_bridge"

FORBIDDEN_MODULES: frozenset[str] = frozenset(
    {
        "pickle",
        "cPickle",
        "marshal",
        "shelve",
        "subprocess",
        "urllib",
        "urllib3",
        "requests",
        "httpx",
        "aiohttp",
        "http",
        "ftplib",
        "smtplib",
        "telnetlib",
        "xmlrpc",
        "webbrowser",
    }
)

FORBIDDEN_CALLS: frozenset[str] = frozenset(
    {"eval", "exec", "compile", "__import__"}
)

FORBIDDEN_OS_ATTRS: frozenset[str] = frozenset(
    {
        "system",
        "popen",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnlpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "spawnvpe",
    }
)

FORBIDDEN_BIND_LITERALS: frozenset[str] = frozenset({"0.0.0.0", "::"})


def _get_src_python_files() -> list[Path]:
    files = sorted(SRC_ROOT.rglob("*.py"))
    runner = PROJECT_ROOT / "src" / "run_bridge.py"
    if runner.exists():
        files.append(runner)
    return files


def test_no_forbidden_imports_calls_or_bind_literals_in_src() -> None:
    src_files = _get_src_python_files()
    assert src_files, "Expected Python source files under src/sp616e_bridge"

    for py_file in src_files:
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_mod = alias.name.split(".")[0]
                    assert top_mod not in FORBIDDEN_MODULES, (
                        f"Forbidden import '{alias.name}' in {py_file.name}:{node.lineno}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top_mod = node.module.split(".")[0]
                    assert top_mod not in FORBIDDEN_MODULES, (
                        f"Forbidden from-import '{node.module}' in {py_file.name}:{node.lineno}"
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    assert node.func.id not in FORBIDDEN_CALLS, (
                        f"Forbidden call '{node.func.id}' in {py_file.name}:{node.lineno}"
                    )
                elif isinstance(node.func, ast.Attribute):
                    if (
                        isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "os"
                        and node.func.attr in FORBIDDEN_OS_ATTRS
                    ):
                        raise AssertionError(
                            f"Forbidden call 'os.{node.func.attr}' in {py_file.name}:{node.lineno}"
                        )
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value not in FORBIDDEN_BIND_LITERALS, (
                    f"Forbidden network bind literal '{node.value}' in {py_file.name}:{node.lineno}"
                )


def test_no_personal_local_paths_in_project_files() -> None:
    disallowed_prefixes = (
        "C:\\" + "Users\\",
        "C:/" + "Users/",
        "/" + "Users/",
        "/" + "home/",
    )
    files_to_scan: list[Path] = []
    files_to_scan.extend(SRC_ROOT.rglob("*.py"))
    runner = PROJECT_ROOT / "src" / "run_bridge.py"
    if runner.exists():
        files_to_scan.append(runner)
    files_to_scan.extend((PROJECT_ROOT / "tests").rglob("*.py"))
    for name in (
        "PLAN.md",
        "README.md",
        "SECURITY.md",
        "LICENSE",
        "SP616EBridge.spec",
        "pyproject.toml",
        "requirements.txt",
        "requirements-dev.txt",
        ".github/workflows/build-release.yml",
    ):
        candidate = PROJECT_ROOT / name
        if candidate.exists():
            files_to_scan.append(candidate)

    for path in files_to_scan:
        content = path.read_text(encoding="utf-8")
        for prefix in disallowed_prefixes:
            assert prefix not in content, (
                f"Local user path prefix '{prefix}' leaked in {path.relative_to(PROJECT_ROOT)}"
            )
