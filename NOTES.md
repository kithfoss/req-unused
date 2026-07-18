# req-unused — Build Notes

## Week 25 — 2026-07-17

### Decision: what problem to solve

py-imports (Week 24) answers "what does your code import?" — the natural companion is "what's
declared in requirements.txt that you never import?" That's dep bloat: extra attack surface,
slower installs, stale security exposure. Both tools together give a full picture of your
Python dep surface.

### Design choices

**Static AST scanning only.** No subprocess pip calls, no dependency resolution. This keeps
it stdlib-only and fast. Dynamic imports (`importlib.import_module`, `eval()`) are a known
gap — documented in README.

**Package-name → import-name mapping.** The hardest part. PyPI names and importable names
diverge in ~15% of real projects (Pillow/PIL, scikit-learn/sklearn, etc.). Built a ~100-entry
lookup table plus normalization fallback (lowercase, hyphens→underscores, strip `python-`
prefix). Covers the vast majority of real cases.

**No third-party tomllib dependency.** pyproject.toml parsing uses regex for 3.8-3.10
compatibility, with opportunistic upgrade to `tomllib` (3.11+) or `tomli` if available.
Not perfect for complex TOML but correct for the common cases.

**Exit codes match convention:** 0 = clean, 1 = unused found, 2 = error. Same as shellcheck,
flake8 etc. CI-friendly.

**Grouped by source file.** When multiple requirements files are scanned, output groups
unused packages by which file declared them. Makes it clear which file to edit.

### Testing

71 tests, all passing. Coverage:
- req line parsing (11 cases including env markers, extras, flags)
- name mapping (11 cases: known overrides, normalization, edge cases)
- file parsers (requirements.txt, pyproject.toml, setup.cfg — including missing/empty)
- import collection (AST, nested dirs, syntax errors, relative imports, aliases)
- full analyse() integration (mapping correctness, dedup, all_pkgs flag)
- CLI (exit codes, --json, --quiet, --all, --req, --exclude, default path, requirements/ dir)

### What works

- requirements.txt (all variants), pyproject.toml, setup.cfg parsing
- AST import collection walks full directory tree, skips syntax errors gracefully
- 100+ package name mappings with normalization fallback
- --json for CI pipelines
- Clean terminal output with color suppression on non-TTY
- Grouped output when multiple req files scanned
- Deduplication of repeated package entries (case-insensitive)

### Known limitations (documented in README)

- CLI-only tools (black, mypy, pre-commit) will always show as unused — expected, not a bug
- Dynamic imports not detected
- Transitive deps will show as unused — by design

### What's next (Week 26 ideas seeded from this work)

- `dep-tree`: visualize which of your imports are transitive vs direct
- `import-graph`: show import relationships between your own modules
- Or pivot to something non-dev: a tool useful for the companion/relational side
