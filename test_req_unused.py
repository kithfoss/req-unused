#!/usr/bin/env python3
"""Tests for req-unused."""

import json
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from req_unused import (
    _parse_req_line,
    _pkg_to_import_names,
    _parse_requirements_txt,
    _parse_pyproject_toml,
    _parse_setup_cfg,
    collect_imports,
    collect_packages,
    analyse,
    main,
)


# ── _parse_req_line ───────────────────────────────────────────────────────────

class TestParseReqLine:
    def test_simple(self):
        assert _parse_req_line("requests") == "requests"

    def test_with_version(self):
        assert _parse_req_line("requests>=2.0") == "requests"

    def test_with_version_range(self):
        assert _parse_req_line("flask>=1.0,<3.0") == "flask"

    def test_with_extras(self):
        assert _parse_req_line("uvicorn[standard]>=0.17") == "uvicorn"

    def test_with_env_marker(self):
        assert _parse_req_line('tomli; python_version < "3.11"') == "tomli"

    def test_comment_line(self):
        assert _parse_req_line("# this is a comment") is None

    def test_empty_line(self):
        assert _parse_req_line("") is None

    def test_whitespace(self):
        assert _parse_req_line("   ") is None

    def test_option_flag(self):
        assert _parse_req_line("-r base.txt") is None
        assert _parse_req_line("--index-url https://pypi.org") is None
        assert _parse_req_line("-e .") is None

    def test_inline_comment(self):
        assert _parse_req_line("requests  # HTTP client") == "requests"

    def test_hyphenated(self):
        assert _parse_req_line("python-dateutil==2.8.2") == "python-dateutil"

    def test_tilde_eq(self):
        assert _parse_req_line("flask~=2.0") == "flask"

    def test_compatible_release(self):
        assert _parse_req_line("Django~=4.2") == "Django"


# ── _pkg_to_import_names ─────────────────────────────────────────────────────

class TestPkgToImportNames:
    def test_known_pillow(self):
        assert "PIL" in _pkg_to_import_names("pillow")

    def test_known_sklearn(self):
        assert "sklearn" in _pkg_to_import_names("scikit-learn")

    def test_known_yaml(self):
        assert "yaml" in _pkg_to_import_names("pyyaml")

    def test_known_bs4(self):
        assert "bs4" in _pkg_to_import_names("beautifulsoup4")

    def test_known_cv2(self):
        assert "cv2" in _pkg_to_import_names("opencv-python")

    def test_known_dateutil(self):
        assert "dateutil" in _pkg_to_import_names("python-dateutil")

    def test_known_typing_extensions(self):
        assert "typing_extensions" in _pkg_to_import_names("typing-extensions")

    def test_simple_passthrough(self):
        assert "requests" in _pkg_to_import_names("requests")

    def test_hyphen_to_underscore_fallback(self):
        # unknown package: hyphen → underscore normalization
        names = _pkg_to_import_names("my-package")
        assert "my_package" in names

    def test_python_prefix_stripped(self):
        names = _pkg_to_import_names("python-foo")
        assert "foo" in names

    def test_case_insensitive(self):
        assert "yaml" in _pkg_to_import_names("PyYAML")


# ── requirements file parsing ─────────────────────────────────────────────────

class TestParseRequirementsTxt:
    def test_simple_file(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\nflask>=1.0\n")
        result = _parse_requirements_txt(tmp_path / "requirements.txt")
        names = [r[0] for r in result]
        assert "requests" in names
        assert "flask" in names

    def test_skips_comments(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("# comment\nrequests\n")
        result = _parse_requirements_txt(tmp_path / "requirements.txt")
        names = [r[0] for r in result]
        assert "requests" in names
        assert len(names) == 1

    def test_skips_flags(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("-r base.txt\nrequests\n")
        result = _parse_requirements_txt(tmp_path / "requirements.txt")
        names = [r[0] for r in result]
        assert names == ["requests"]

    def test_source_path_recorded(self, tmp_path):
        p = tmp_path / "requirements.txt"
        p.write_text("requests\n")
        result = _parse_requirements_txt(p)
        assert result[0][1] == str(p)

    def test_empty_file(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("")
        result = _parse_requirements_txt(tmp_path / "requirements.txt")
        assert result == []

    def test_missing_file(self, tmp_path):
        result = _parse_requirements_txt(tmp_path / "nonexistent.txt")
        assert result == []

    def test_with_extras_and_markers(self, tmp_path):
        content = textwrap.dedent("""\
            uvicorn[standard]>=0.17
            tomli; python_version < "3.11"
        """)
        p = tmp_path / "requirements.txt"
        p.write_text(content)
        result = _parse_requirements_txt(p)
        names = [r[0] for r in result]
        assert "uvicorn" in names
        assert "tomli" in names


class TestParsePyprojectToml:
    def test_pep621(self, tmp_path):
        content = textwrap.dedent("""\
            [project]
            name = "myapp"
            dependencies = [
                "requests>=2.0",
                "flask",
            ]
        """)
        p = tmp_path / "pyproject.toml"
        p.write_text(content)
        result = _parse_pyproject_toml(p)
        names = [r[0] for r in result]
        assert "requests" in names
        assert "flask" in names

    def test_skips_python_itself(self, tmp_path):
        content = textwrap.dedent("""\
            [tool.poetry.dependencies]
            python = "^3.9"
            requests = "^2.0"
        """)
        p = tmp_path / "pyproject.toml"
        p.write_text(content)
        result = _parse_pyproject_toml(p)
        names = [r[0].lower() for r in result]
        assert "python" not in names
        assert "requests" in names

    def test_missing_file(self, tmp_path):
        result = _parse_pyproject_toml(tmp_path / "nonexistent.toml")
        assert result == []

    def test_empty_file(self, tmp_path):
        p = tmp_path / "pyproject.toml"
        p.write_text("")
        result = _parse_pyproject_toml(p)
        assert result == []


class TestParseSetupCfg:
    def test_install_requires(self, tmp_path):
        content = textwrap.dedent("""\
            [options]
            install_requires =
                requests>=2.0
                flask
        """)
        p = tmp_path / "setup.cfg"
        p.write_text(content)
        result = _parse_setup_cfg(p)
        names = [r[0] for r in result]
        assert "requests" in names
        assert "flask" in names

    def test_missing_file(self, tmp_path):
        result = _parse_setup_cfg(tmp_path / "nonexistent.cfg")
        assert result == []


# ── collect_imports ───────────────────────────────────────────────────────────

class TestCollectImports:
    def _write(self, tmp_path, name, content):
        p = tmp_path / name
        p.write_text(content)
        return p

    def test_simple_import(self, tmp_path):
        self._write(tmp_path, "app.py", "import requests\n")
        result = collect_imports(tmp_path, [])
        assert "requests" in result

    def test_from_import(self, tmp_path):
        self._write(tmp_path, "app.py", "from flask import Flask\n")
        result = collect_imports(tmp_path, [])
        assert "flask" in result

    def test_deep_from_import(self, tmp_path):
        self._write(tmp_path, "app.py", "from os.path import join\n")
        result = collect_imports(tmp_path, [])
        assert "os" in result

    def test_multiple_files(self, tmp_path):
        self._write(tmp_path, "a.py", "import requests\n")
        self._write(tmp_path, "b.py", "import flask\n")
        result = collect_imports(tmp_path, [])
        assert "requests" in result
        assert "flask" in result

    def test_nested_directory(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "utils.py").write_text("import yaml\n")
        result = collect_imports(tmp_path, [])
        assert "yaml" in result

    def test_syntax_error_skipped(self, tmp_path):
        self._write(tmp_path, "bad.py", "this is not valid python @@##")
        self._write(tmp_path, "good.py", "import requests\n")
        result = collect_imports(tmp_path, [])
        assert "requests" in result

    def test_exclude_path(self, tmp_path):
        self._write(tmp_path, "app.py", "import requests\n")
        result = collect_imports(tmp_path, [str(tmp_path / "app.py")])
        assert "requests" not in result

    def test_no_python_files(self, tmp_path):
        (tmp_path / "README.md").write_text("# hello")
        result = collect_imports(tmp_path, [])
        assert result == set()

    def test_relative_import_ignored(self, tmp_path):
        self._write(tmp_path, "app.py", "from . import utils\n")
        result = collect_imports(tmp_path, [])
        # relative imports (level != 0) should not add anything
        assert "utils" not in result

    def test_import_alias(self, tmp_path):
        self._write(tmp_path, "app.py", "import numpy as np\n")
        result = collect_imports(tmp_path, [])
        assert "numpy" in result

    def test_conditional_import(self, tmp_path):
        code = textwrap.dedent("""\
            try:
                import tomllib
            except ImportError:
                import tomli as tomllib
        """)
        self._write(tmp_path, "app.py", code)
        result = collect_imports(tmp_path, [])
        assert "tomllib" in result
        assert "tomli" in result


# ── analyse ───────────────────────────────────────────────────────────────────

class TestAnalyse:
    def _setup(self, tmp_path, req_content: str, py_content: str):
        (tmp_path / "requirements.txt").write_text(req_content)
        (tmp_path / "app.py").write_text(py_content)
        return analyse(tmp_path, [], [])

    def test_all_used(self, tmp_path):
        result = self._setup(tmp_path, "requests\n", "import requests\n")
        assert result["unused"] == []
        assert len(result["used"]) == 0  # all_pkgs=False by default

    def test_one_unused(self, tmp_path):
        result = self._setup(tmp_path, "requests\nflask\n", "import requests\n")
        unused_names = [u["package"] for u in result["unused"]]
        assert "flask" in unused_names
        assert "requests" not in unused_names

    def test_all_unused(self, tmp_path):
        result = self._setup(tmp_path, "requests\nflask\n", "# no imports\n")
        unused_names = [u["package"] for u in result["unused"]]
        assert "requests" in unused_names
        assert "flask" in unused_names

    def test_pillow_mapping(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("Pillow\n")
        (tmp_path / "app.py").write_text("from PIL import Image\n")
        result = analyse(tmp_path, [], [])
        assert result["unused"] == []

    def test_sklearn_mapping(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("scikit-learn\n")
        (tmp_path / "app.py").write_text("import sklearn\n")
        result = analyse(tmp_path, [], [])
        assert result["unused"] == []

    def test_pyyaml_mapping(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("PyYAML\n")
        (tmp_path / "app.py").write_text("import yaml\n")
        result = analyse(tmp_path, [], [])
        assert result["unused"] == []

    def test_no_req_files(self, tmp_path):
        (tmp_path / "app.py").write_text("import requests\n")
        result = analyse(tmp_path, [], [])
        assert result.get("error") is not None

    def test_all_pkgs_flag(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\nflask\n")
        (tmp_path / "app.py").write_text("import requests\n")
        result = analyse(tmp_path, [], [], all_pkgs=True)
        used_names = [u["package"] for u in result["used"]]
        assert "requests" in used_names

    def test_deduplication(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\nRequests\n")
        (tmp_path / "app.py").write_text("import requests\n")
        result = analyse(tmp_path, [], [], all_pkgs=True)
        # deduplicated — should appear once across both buckets
        all_pkgs = result["unused"] + result["used"]
        count = sum(1 for p in all_pkgs if p["package"].lower() == "requests")
        assert count == 1

    def test_packages_total(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\nflask\ndjango\n")
        (tmp_path / "app.py").write_text("import requests\n")
        result = analyse(tmp_path, [], [])
        assert result["packages_total"] == 3

    def test_extra_req_file(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\n")
        extra = tmp_path / "dev-requirements.txt"
        extra.write_text("pytest\n")
        (tmp_path / "app.py").write_text("import requests\n")
        result = analyse(tmp_path, [extra], [])
        unused_names = [u["package"] for u in result["unused"]]
        assert "pytest" in unused_names


# ── CLI (main) ────────────────────────────────────────────────────────────────

class TestMain:
    def test_exits_0_when_no_unused(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\n")
        (tmp_path / "app.py").write_text("import requests\n")
        rc = main([str(tmp_path)])
        assert rc == 0

    def test_exits_1_when_unused(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\nflask\n")
        (tmp_path / "app.py").write_text("import requests\n")
        rc = main([str(tmp_path)])
        assert rc == 1

    def test_exits_2_on_no_req_files(self, tmp_path):
        (tmp_path / "app.py").write_text("import requests\n")
        rc = main([str(tmp_path)])
        assert rc == 2

    def test_exits_2_on_bad_path(self, tmp_path):
        rc = main([str(tmp_path / "nonexistent")])
        assert rc == 2

    def test_json_output(self, tmp_path, capsys):
        (tmp_path / "requirements.txt").write_text("requests\nflask\n")
        (tmp_path / "app.py").write_text("import requests\n")
        main([str(tmp_path), "--json"])
        out = capsys.readouterr().out
        data = json.loads(out)
        assert "unused" in data
        unused_names = [u["package"] for u in data["unused"]]
        assert "flask" in unused_names

    def test_quiet_flag(self, tmp_path, capsys):
        (tmp_path / "requirements.txt").write_text("flask\n")
        (tmp_path / "app.py").write_text("# no imports\n")
        main([str(tmp_path), "--quiet"])
        out = capsys.readouterr().out
        assert "verify before removing" not in out

    def test_all_flag_shows_used(self, tmp_path, capsys):
        (tmp_path / "requirements.txt").write_text("requests\nflask\n")
        (tmp_path / "app.py").write_text("import requests\n")
        main([str(tmp_path), "--all"])
        out = capsys.readouterr().out
        assert "requests" in out

    def test_req_flag_extra_file(self, tmp_path, capsys):
        (tmp_path / "requirements.txt").write_text("requests\n")
        extra = tmp_path / "dev.txt"
        extra.write_text("pytest\n")
        (tmp_path / "app.py").write_text("import requests\n")
        main([str(tmp_path), "--req", str(extra)])
        out = capsys.readouterr().out
        assert "pytest" in out

    def test_exclude_flag(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("flask\n")
        (tmp_path / "app.py").write_text("import flask\n")
        # exclude the only python file → flask becomes unused
        rc = main([str(tmp_path), "--exclude", str(tmp_path / "app.py")])
        assert rc == 1

    def test_default_path_is_cwd(self, tmp_path, monkeypatch):
        (tmp_path / "requirements.txt").write_text("requests\n")
        (tmp_path / "app.py").write_text("import requests\n")
        monkeypatch.chdir(tmp_path)
        rc = main([])
        assert rc == 0

    def test_requirements_dir(self, tmp_path):
        req_dir = tmp_path / "requirements"
        req_dir.mkdir()
        (req_dir / "base.txt").write_text("requests\n")
        (req_dir / "dev.txt").write_text("pytest\n")
        (tmp_path / "app.py").write_text("import requests\n")
        rc = main([str(tmp_path)])
        # pytest unused → exit 1
        assert rc == 1

    def test_clean_project(self, tmp_path, capsys):
        (tmp_path / "requirements.txt").write_text("requests\n")
        (tmp_path / "app.py").write_text("import requests\n")
        main([str(tmp_path)])
        out = capsys.readouterr().out
        assert "All" in out and "imported" in out
