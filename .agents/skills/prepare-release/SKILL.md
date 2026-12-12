---
name: prepare-release
description: Run pre-release checks (linters, tests, vulnerability scan), bump major/minor/patch version in sync, and update RELEASE_NOTES.md. Triggered when the user asks to "prepare release with major/minor/patch version bump".
---

# Prepare Release

When the user asks to prepare a release (with a `major`, `minor`, or `patch` version bump), follow these steps in order:

## 1. Run Linters
Run all project linters and ensure they pass:
```bash
.venv/bin/black --check . --extend-exclude "tests/|packages/dmesh-sdk/.test_venv/|scratch/"
.venv/bin/isort --check-only . --profile black --filter-files --extend-skip tests/ --extend-skip .venv/ --extend-skip packages/dmesh-sdk/.test_venv/ --extend-skip scratch/
.venv/bin/flake8 .
.venv/bin/pylint . --max-line-length=120 --ignore-paths .venv/,tests/,packages/dmesh-sdk/.test_venv/,scratch/
.venv/bin/yamllint .
```

## 2. Run Tests
```bash
.venv/bin/pytest tests/unit/
```

## 3. Run Vulnerability Scan
Run Snyk (matching `.github/workflows/snyk.yml`):
```bash
uv export --frozen --format requirements-txt > requirements.txt
snyk test --file=requirements.txt --command=.venv/bin/python --severity-threshold=high
rm -f requirements.txt
```
If `snyk` is not installed or authenticated, **stop and report that Snyk could not run** (do not silently treat `pip-audit` as equivalent, as Snyk's database may report additional findings). Report any high/critical vulnerabilities before proceeding.

## 4. Bump Version
Increment the requested version component (`major`, `minor`, or `patch`) in **both** files so they always stay in sync:
- `pyproject.toml` (`dmesh-core`)
- `packages/dmesh-sdk/pyproject.toml` (`dmesh-sdk`)

## 5. Update `RELEASE_NOTES.md`
Add a new dated section at the top of `RELEASE_NOTES.md`:
```markdown
## 🚀 [vX.Y.Z] - YYYY-MM-DD
```
Summarize all notable changes since the previous release (grouped by category such as Features, Bug Fixes, Packaging, Linting, Security & Dependencies).
