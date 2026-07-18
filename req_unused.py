#!/usr/bin/env python3
"""req-unused: find Python packages declared in requirements files but never imported in code."""

import ast
import argparse
import json
import os
import re
import sys
from pathlib import Path

# ── package-name → import-name overrides ──────────────────────────────────────
# When the PyPI name doesn't match the importable module name, list it here.
# Normalized fallback (lowercase, hyphens→underscores, strip "python-") covers the rest.
_NAME_MAP: dict[str, list[str]] = {
    "pillow": ["PIL"],
    "pil": ["PIL"],
    "scikit-learn": ["sklearn"],
    "scikit_learn": ["sklearn"],
    "beautifulsoup4": ["bs4"],
    "python-dateutil": ["dateutil"],
    "python_dateutil": ["dateutil"],
    "python-dotenv": ["dotenv"],
    "python_dotenv": ["dotenv"],
    "mysqlclient": ["MySQLdb"],
    "mysql-connector-python": ["mysql"],
    "mysql_connector_python": ["mysql"],
    "psycopg2-binary": ["psycopg2"],
    "psycopg2_binary": ["psycopg2"],
    "opencv-python": ["cv2"],
    "opencv_python": ["cv2"],
    "opencv-python-headless": ["cv2"],
    "pyyaml": ["yaml"],
    "py-yaml": ["yaml"],
    "google-cloud-storage": ["google"],
    "google-auth": ["google"],
    "google-api-python-client": ["googleapiclient"],
    "google_api_python_client": ["googleapiclient"],
    "pyzmq": ["zmq"],
    "py-zmq": ["zmq"],
    "grpcio": ["grpc"],
    "protobuf": ["google"],
    "gitpython": ["git"],
    "git-python": ["git"],
    "click": ["click"],
    "cryptography": ["cryptography"],
    "pyopenssl": ["OpenSSL"],
    "py-openssl": ["OpenSSL"],
    "pyserial": ["serial"],
    "py-serial": ["serial"],
    "python-magic": ["magic"],
    "python_magic": ["magic"],
    "celery": ["celery"],
    "kombu": ["kombu"],
    "redis": ["redis"],
    "pymongo": ["pymongo"],
    "motor": ["motor"],
    "aiohttp": ["aiohttp"],
    "httpx": ["httpx"],
    "requests": ["requests"],
    "urllib3": ["urllib3"],
    "boto3": ["boto3"],
    "botocore": ["botocore"],
    "s3transfer": ["s3transfer"],
    "paramiko": ["paramiko"],
    "fabric": ["fabric"],
    "invoke": ["invoke"],
    "jinja2": ["jinja2"],
    "markupsafe": ["markupsafe"],
    "wtforms": ["wtforms"],
    "flask": ["flask"],
    "django": ["django"],
    "fastapi": ["fastapi"],
    "starlette": ["starlette"],
    "uvicorn": ["uvicorn"],
    "gunicorn": ["gunicorn"],
    "sqlalchemy": ["sqlalchemy"],
    "alembic": ["alembic"],
    "pydantic": ["pydantic"],
    "attrs": ["attr", "attrs"],
    "arrow": ["arrow"],
    "pendulum": ["pendulum"],
    "pytz": ["pytz"],
    "tzdata": ["tzdata"],
    "tqdm": ["tqdm"],
    "rich": ["rich"],
    "colorama": ["colorama"],
    "termcolor": ["termcolor"],
    "tabulate": ["tabulate"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "scipy": ["scipy"],
    "matplotlib": ["matplotlib"],
    "seaborn": ["seaborn"],
    "plotly": ["plotly"],
    "pytest": ["pytest", "_pytest"],
    "pytest-cov": ["pytest_cov"],
    "coverage": ["coverage"],
    "mypy": ["mypy"],
    "black": ["black"],
    "isort": ["isort"],
    "flake8": ["flake8"],
    "pylint": ["pylint"],
    "bandit": ["bandit"],
    "pre-commit": ["pre_commit"],
    "pre_commit": ["pre_commit"],
    "setuptools": ["setuptools", "pkg_resources"],
    "wheel": ["wheel"],
    "pip": ["pip"],
    "twine": ["twine"],
    "build": ["build"],
    "flit": ["flit"],
    "poetry": ["poetry"],
    "hatch": ["hatch"],
    "typing-extensions": ["typing_extensions"],
    "typing_extensions": ["typing_extensions"],
    "importlib-metadata": ["importlib_metadata"],
    "importlib_metadata": ["importlib_metadata"],
    "packaging": ["packaging"],
    "filelock": ["filelock"],
    "platformdirs": ["platformdirs"],
    "appdirs": ["appdirs"],
    "chardet": ["chardet"],
    "charset-normalizer": ["charset_normalizer"],
    "certifi": ["certifi"],
    "idna": ["idna"],
    "six": ["six"],
    "more-itertools": ["more_itertools"],
    "more_itertools": ["more_itertools"],
    "wrapt": ["wrapt"],
    "deprecated": ["deprecated"],
    "cachetools": ["cachetools"],
    "exceptiongroup": ["exceptiongroup"],
    "sniffio": ["sniffio"],
    "anyio": ["anyio"],
    "trio": ["trio"],
    "curio": ["curio"],
    "twisted": ["twisted"],
    "gevent": ["gevent"],
    "greenlet": ["greenlet"],
}


def _pkg_to_import_names(pkg_name: str) -> list[str]:
    """Return candidate import names for a given package name."""
    lower = pkg_name.lower().replace("-", "_")
    if lower in _NAME_MAP:
        return _NAME_MAP[lower]
    # strip common "python-" prefix convention
    stripped = re.sub(r"^python[_-]", "", lower)
    candidates = {lower}
    if stripped != lower:
        candidates.add(stripped)
    return sorted(candidates)


# ── requirements file parsers ─────────────────────────────────────────────────

def _parse_req_line(line: str) -> str | None:
    """Return the package name from a requirements.txt line, or None to skip."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    # drop inline comments
    line = line.split("#")[0].strip()
    if not line:
        return None
    # skip options flags like -r, -c, --index-url, -e (editable)
    if line.startswith("-"):
        return None
    # strip extras [security], environment markers ; python_version >= "3.8", version specifiers
    name = re.split(r"[;,\[\s>=<!~^]", line)[0].strip()
    return name if name else None


def _parse_requirements_txt(path: Path) -> list[tuple[str, str]]:
    """Parse a requirements.txt-style file. Returns [(pkg_name, source_file)]."""
    results = []
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            name = _parse_req_line(line)
            if name:
                results.append((name, str(path)))
    except OSError:
        pass
    return results


def _parse_pyproject_toml(path: Path) -> list[tuple[str, str]]:
    """Extract dependencies from pyproject.toml (no third-party parser needed)."""
    results = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return results

    # We parse manually — stdlib only, no tomllib guaranteed on all 3.8-3.10
    # Collect lines from [project.dependencies], [tool.poetry.dependencies],
    # and [tool.poetry.dev-dependencies] sections.
    in_section = False
    section_pattern = re.compile(
        r"^\[(?:project\.dependencies|tool\.poetry(?:\.dev)?-dependencies|"
        r"project\.optional-dependencies\.\w+)\]"
    )
    end_section = re.compile(r"^\[")

    for line in text.splitlines():
        stripped = line.strip()
        if section_pattern.match(stripped):
            in_section = True
            continue
        if end_section.match(stripped) and stripped != "[":
            if in_section:
                in_section = False
            continue
        if in_section:
            # poetry: python = "^3.9"  → skip python itself
            # PEP 621: "requests>=2.0"
            name = _parse_req_line(stripped)
            if name and name.lower() != "python":
                results.append((name, str(path)))

    # Also try tomllib (Python 3.11+) or tomli as a fallback for accuracy
    try:
        try:
            import tomllib  # type: ignore
        except ImportError:
            try:
                import tomli as tomllib  # type: ignore
            except ImportError:
                tomllib = None
        if tomllib is not None:
            with open(path, "rb") as fh:
                data = tomllib.load(fh)
            deps: list[str] = []
            proj = data.get("project", {})
            deps.extend(proj.get("dependencies", []))
            for extras in proj.get("optional-dependencies", {}).values():
                deps.extend(extras)
            tool = data.get("tool", {})
            poetry = tool.get("poetry", {})
            for k in ("dependencies", "dev-dependencies", "group"):
                section = poetry.get(k, {})
                if isinstance(section, dict):
                    deps.extend(section.keys())
                elif isinstance(section, list):
                    deps.extend(section)
            # replace regex-parsed results with accurate ones
            results = []
            for dep in deps:
                name = _parse_req_line(dep) if isinstance(dep, str) else None
                if name and name.lower() != "python":
                    results.append((name, str(path)))
    except Exception:
        pass  # fall through to regex results

    return results


def _parse_setup_cfg(path: Path) -> list[tuple[str, str]]:
    """Extract install_requires and extras_require from setup.cfg."""
    import configparser
    results = []
    cfg = configparser.ConfigParser()
    try:
        cfg.read(str(path), encoding="utf-8")
    except Exception:
        return results
    for section in ("options", "options.extras_require"):
        if not cfg.has_section(section):
            continue
        for key in ("install_requires", "tests_require"):
            if cfg.has_option(section, key):
                for line in cfg.get(section, key).splitlines():
                    name = _parse_req_line(line)
                    if name:
                        results.append((name, str(path)))
        if section == "options.extras_require":
            for _key, val in cfg.items(section):
                for line in val.splitlines():
                    name = _parse_req_line(line)
                    if name:
                        results.append((name, str(path)))
    return results


def find_req_files(root: Path) -> list[Path]:
    """Find all requirements-style files under root."""
    found = []
    # common top-level names
    for name in (
        "requirements.txt",
        "requirements-dev.txt",
        "requirements-test.txt",
        "requirements-ci.txt",
        "dev-requirements.txt",
        "test-requirements.txt",
        "pyproject.toml",
        "setup.cfg",
    ):
        p = root / name
        if p.is_file():
            found.append(p)
    # requirements/ directory
    req_dir = root / "requirements"
    if req_dir.is_dir():
        for p in sorted(req_dir.glob("*.txt")):
            found.append(p)
    return found


def collect_packages(root: Path, extra_files: list[Path]) -> list[tuple[str, str]]:
    """Collect all declared packages. Returns [(pkg_name, source_path)]."""
    all_pkgs: list[tuple[str, str]] = []
    files = find_req_files(root) + extra_files
    for path in files:
        if path.suffix == ".toml":
            all_pkgs.extend(_parse_pyproject_toml(path))
        elif path.name == "setup.cfg":
            all_pkgs.extend(_parse_setup_cfg(path))
        else:
            all_pkgs.extend(_parse_requirements_txt(path))
    return all_pkgs


# ── import collector (AST) ────────────────────────────────────────────────────

def collect_imports(root: Path, exclude: list[str]) -> set[str]:
    """Walk .py files and return the set of all top-level module names imported."""
    imported: set[str] = set()
    exclude_set = {Path(e).resolve() for e in exclude}

    for py_file in root.rglob("*.py"):
        # skip excluded paths
        if any(py_file.resolve() == e or e in py_file.resolve().parents for e in exclude_set):
            continue
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(py_file))
        except (SyntaxError, OSError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.level == 0:
                    imported.add(node.module.split(".")[0])

    return imported


# ── main analysis ─────────────────────────────────────────────────────────────

def analyse(
    root: Path,
    extra_files: list[Path],
    exclude: list[str],
    all_pkgs: bool = False,
) -> dict:
    """Return analysis dict: unused, used, unknown packages."""
    packages = collect_packages(root, extra_files)
    if not packages:
        return {"packages": [], "imports": [], "unused": [], "used": [], "error": "No requirements files found"}

    imported = collect_imports(root, exclude)

    seen: set[str] = set()
    unused = []
    used = []

    for pkg_name, source in packages:
        key = pkg_name.lower().replace("-", "_")
        if key in seen:
            continue
        seen.add(key)

        candidates = _pkg_to_import_names(pkg_name)
        is_used = any(c in imported for c in candidates)

        entry = {
            "package": pkg_name,
            "source": source,
            "import_names": candidates,
            "used": is_used,
        }
        if is_used:
            used.append(entry)
        else:
            unused.append(entry)

    return {
        "packages_total": len(unused) + len(used),
        "unused": unused,
        "used": used if all_pkgs else [],
        "imports_seen": sorted(imported),
    }


# ── formatting ────────────────────────────────────────────────────────────────

_RESET = "\033[0m"
_RED = "\033[31m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_BOLD = "\033[1m"
_DIM = "\033[2m"


def _no_color() -> bool:
    return not sys.stdout.isatty() or os.environ.get("NO_COLOR") == "1"


def _c(code: str, text: str) -> str:
    if _no_color():
        return text
    return f"{code}{text}{_RESET}"


def format_text(result: dict, quiet: bool, show_all: bool) -> str:
    lines = []
    unused = result.get("unused", [])
    used = result.get("used", [])
    total = result.get("packages_total", 0)
    error = result.get("error")

    if error:
        return _c(_RED, f"Error: {error}")

    if not unused:
        lines.append(_c(_GREEN, f"✓ All {total} declared packages are imported."))
        if show_all and used:
            lines.append("")
            lines.append(_c(_DIM, f"Used ({len(used)}):"))
            for p in used:
                lines.append(f"  {p['package']}")
        return "\n".join(lines)

    lines.append(_c(_BOLD, f"Unused packages ({len(unused)} of {total}):"))
    lines.append("")

    # group by source file
    by_source: dict[str, list[dict]] = {}
    for p in unused:
        by_source.setdefault(p["source"], []).append(p)

    for src, pkgs in sorted(by_source.items()):
        if len(by_source) > 1:
            lines.append(_c(_DIM, f"  {src}"))
        for p in pkgs:
            cands = ", ".join(p["import_names"])
            lines.append(f"  {_c(_RED, p['package'])}  {_c(_DIM, f'(looked for: {cands})')}")
    lines.append("")

    if not quiet:
        lines.append(_c(_DIM, "These packages appear in your requirements files but no matching"))
        lines.append(_c(_DIM, "import statement was found in your Python source files."))
        lines.append(_c(_DIM, "They may be transitive deps, CLI tools, or extras — verify before removing."))

    if show_all and used:
        lines.append("")
        lines.append(_c(_GREEN, f"Used ({len(used)}):"))
        for p in used:
            cands = ", ".join(p["import_names"])
            lines.append(f"  {p['package']}  {_c(_DIM, f'({cands})')}")

    return "\n".join(lines)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="req-unused",
        description="Find Python packages declared in requirements files but never imported in code.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Project root to scan (default: current directory)",
    )
    parser.add_argument(
        "--req",
        action="append",
        default=[],
        metavar="FILE",
        help="Additional requirements file to include (may repeat)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATH",
        help="Exclude a path from import scanning (may repeat)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Also show packages that ARE imported",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress explanatory footer text",
    )
    args = parser.parse_args(argv)

    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"req-unused: not a directory: {root}", file=sys.stderr)
        return 2

    extra_files = [Path(f) for f in args.req]

    result = analyse(root, extra_files, args.exclude, all_pkgs=args.all)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result, quiet=args.quiet, show_all=args.all))

    if result.get("error"):
        return 2
    return 1 if result.get("unused") else 0


if __name__ == "__main__":
    sys.exit(main())
