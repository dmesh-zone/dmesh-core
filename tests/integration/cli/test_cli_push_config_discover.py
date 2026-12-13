"""Integration test verifying CLI startup pushes api.environments to the API."""

import subprocess

import httpx


def test_cli_startup_pushes_environments_to_api():
    commands = "\n".join(["setup -t docker-postgres -r", "exit"]) + "\n"
    result = subprocess.run(
        ["uv", "run", "--no-sync", "dmesh", "-i"],
        cwd="packages/dmesh-sdk",
        input=commands,
        text=True,
        capture_output=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr

    resp = httpx.get(
        "http://localhost:8000/dmesh/discover-multi-environment", timeout=10.0
    )
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list) and len(data) > 0, (
        f"Expected non-empty discover-multi-environment response, got: {data}\n"
        f"CLI stdout:\n{result.stdout}"
    )
    envs = {item.get("env") for item in data}
    assert {"Dev", "QA", "Prod"}.issubset(envs), f"Missing expected envs in {data}"
