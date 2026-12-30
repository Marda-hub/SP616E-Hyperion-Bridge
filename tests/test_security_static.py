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
        "importlib",
        "ssl",
        "poplib",
        "imaplib",
        "nntplib",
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
FORBIDDEN_ATTRS: frozenset[str] = frozenset({"SO_REUSEADDR"})
FORBIDDEN_SOCKET_CALLS: frozenset[str] = frozenset(
    {
        "create_connection",
        "connect",
        "connect_ex",
        "sendto",
        "send",
        "sendall",
        "getaddrinfo",
        "gethostbyname",
    }
)
FORBIDDEN_CTYPES_ATTRS: frozenset[str] = frozenset(
    {"cdll", "oledll", "pydll", "LibraryLoader"}
)
CTYPES_DLL_LOADERS: frozenset[str] = frozenset(
    {"WinDLL", "CDLL", "OleDLL", "PyDLL", "LibraryLoader"}
)
ALLOWED_CTYPES_DLLS: frozenset[str] = frozenset({"kernel32"})


def _is_allowed_dll_call(node: ast.Call) -> bool:
    dll_node: ast.AST | None = node.args[0] if node.args else None
    for kw in node.keywords:
        if kw.arg == "name":
            dll_node = kw.value
    return (
        isinstance(dll_node, ast.Constant)
        and isinstance(dll_node.value, str)
        and dll_node.value.lower() in ALLOWED_CTYPES_DLLS
    )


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
            elif isinstance(node, ast.Attribute):
                assert node.attr not in FORBIDDEN_ATTRS, (
                    f"Forbidden attribute '{node.attr}' in {py_file.name}:{node.lineno}"
                )
                if (
                    isinstance(node.value, ast.Name)
                    and node.value.id == "ctypes"
                    and node.attr in FORBIDDEN_CTYPES_ATTRS
                ):
                    raise AssertionError(
                        f"Forbidden 'ctypes.{node.attr}' usage in {py_file.name}:{node.lineno}"
                    )
                if (
                    isinstance(node.value, ast.Attribute)
                    and isinstance(node.value.value, ast.Name)
                    and node.value.value.id == "ctypes"
                    and node.value.attr == "windll"
                    and node.attr not in ALLOWED_CTYPES_DLLS
                ):
                    raise AssertionError(
                        f"Disallowed ctypes.windll.{node.attr} in {py_file.name}:{node.lineno}"
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    assert node.func.id not in FORBIDDEN_CALLS, (
                        f"Forbidden call '{node.func.id}' in {py_file.name}:{node.lineno}"
                    )
                    if node.func.id in CTYPES_DLL_LOADERS and not _is_allowed_dll_call(node):
                        raise AssertionError(
                            f"Disallowed DLL loader call '{node.func.id}' in {py_file.name}:{node.lineno}"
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
                    if node.func.attr in FORBIDDEN_SOCKET_CALLS:
                        raise AssertionError(
                            f"Forbidden outbound socket call '{node.func.attr}' in {py_file.name}:{node.lineno}"
                        )
                    if node.func.attr in CTYPES_DLL_LOADERS and not _is_allowed_dll_call(node):
                        raise AssertionError(
                            f"Disallowed DLL loader call '{node.func.attr}' in {py_file.name}:{node.lineno}"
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
        ".github/dependabot.yml",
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
