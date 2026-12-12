"""Integration test for overriding sdk.single_data_contract_per_product via CLI interactive mode."""

import subprocess


def test_cli_interactive_config_set_single_dc_false_testdata():
    commands = "\n".join(
        [
            "clean",
            "config set sdk.single_data_contract_per_product False",
            "testdata",
            "list dcs",
            "exit",
        ]
    ) + "\n"

    result = subprocess.run(
        ["uv", "run", "--no-sync", "dmesh", "-i"],
        input=commands,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    # With single_data_contract_per_product=False, sap_fi should have 1 Data Contract
    # containing both schemas rather than 2 separate Data Contracts.
    sap_fi_lines = [
        line for line in result.stdout.splitlines() if "sap_fi" in line and "ACTIVE" in line
    ]
    assert len(sap_fi_lines) == 2, (
        f"Expected 2 Data Contract for sap_fi, got {len(sap_fi_lines)}:\n{result.stdout}"
    )

def test_cli_interactive_config_set_single_dc_true_testdata():
    commands = "\n".join(
        [
            "clean",
            "config set sdk.single_data_contract_per_product True",
            "testdata",
            "list dcs",
            "exit",
        ]
    ) + "\n"

    result = subprocess.run(
        ["uv", "run", "--no-sync", "dmesh", "-i"],
        input=commands,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    # With single_data_contract_per_product=True, sap_fi should have 1 Data Contract
    sap_fi_lines = [
        line for line in result.stdout.splitlines() if "sap_fi" in line and "ACTIVE" in line
    ]
    assert len(sap_fi_lines) == 1, (
        f"Expected 1 Data Contract for sap_fi, got {len(sap_fi_lines)}:\n{result.stdout}"
    )
