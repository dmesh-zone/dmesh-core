# Linting & Formatting Strategy

Before finishing any code change or releasing code, run the project linters and ensure they pass:

```bash
black --check . --extend-exclude "tests/|packages/dmesh-sdk/.test_venv/|scratch/"
isort --check-only . --profile black --filter-files --extend-skip tests/ --extend-skip .venv/ --extend-skip packages/dmesh-sdk/.test_venv/ --extend-skip scratch/
flake8 . --exclude tests/,.venv/,packages/dmesh-sdk/.test_venv/,scratch/ --max-line-length=120
pylint . --max-line-length=120 --ignore-paths .venv/,tests/,packages/dmesh-sdk/.test_venv/,scratch/
yamllint -d "{extends: default, ignore: [.venv/, tests/, packages/dmesh-sdk/.test_venv/, scratch/], rules: {line-length: {max: 120}}}" .
```

To auto-format Python files before checking:

```bash
black . --extend-exclude "tests/|packages/dmesh-sdk/.test_venv/|scratch/"
isort . --profile black --filter-files --extend-skip tests/ --extend-skip .venv/ --extend-skip packages/dmesh-sdk/.test_venv/ --extend-skip scratch/
```
