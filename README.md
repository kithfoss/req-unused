# req-unused

Find Python packages declared in requirements files that are never imported in your code.

```
req-unused [PATH] [OPTIONS]
```

## What it does

Scans your requirements files (`requirements.txt`, `pyproject.toml`, `setup.cfg`, etc.) and compares them against every `import` statement found in your Python source files. Reports packages that appear declared but have no matching import anywhere in the codebase.

**One sentence:** Find Python packages you declared but never import.

## Usage

```bash
# Check the current directory
req-unused

# Check a specific project
req-unused /path/to/project

# Include an additional requirements file
req-unused --req requirements-dev.txt

# Show both unused and used packages
req-unused --all

# Machine-readable output
req-unused --json

# Suppress the explanatory footer
req-unused --quiet

# Exclude a directory from import scanning
req-unused --exclude tests/
```

## Exit codes

| Code | Meaning |
|------|---------|
| 0    | All declared packages are imported |
| 1    | One or more packages appear unused |
| 2    | Error (no requirements files found, bad path) |

## Requirements files it reads

- `requirements.txt`
- `requirements-dev.txt`, `requirements-test.txt`, `requirements-ci.txt`
- `dev-requirements.txt`, `test-requirements.txt`
- `requirements/*.txt` (any `.txt` in a `requirements/` directory)
- `pyproject.toml` (`[project.dependencies]`, `[tool.poetry.dependencies]`)
- `setup.cfg` (`install_requires`)

Add extra files with `--req FILE` (may repeat).

## Name mapping

PyPI package names don't always match import names (`Pillow` → `PIL`, `scikit-learn` → `sklearn`, `PyYAML` → `yaml`). The tool maintains a mapping table for ~100 common packages and falls back to normalizing hyphens to underscores and stripping `python-` prefixes.

## Limitations

- Static analysis only — dynamic imports (`importlib.import_module`, `__import__`) are not detected.
- Transitive dependencies (packages your dependencies depend on, not you directly) will appear as unused. That's usually correct.
- CLI-only tools (`black`, `mypy`, `pre-commit`) will appear unused because they're never imported. This is expected — verify before removing.
- The package-name → import-name mapping is heuristic. If a package is missing from the built-in map, `req-unused` applies a normalized fallback that covers most common cases. Contributions to the map are welcome.

## Install

No dependencies. Python 3.9+ required (stdlib only).

```bash
# Symlink to somewhere on your PATH
ln -s /path/to/req_unused.py ~/.local/bin/req-unused
chmod +x req_unused.py
```

## License

MIT
