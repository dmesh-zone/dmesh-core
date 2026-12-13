"""Integration test asserting DP outputPorts.dataContractId matches DC.id."""

import subprocess

import httpx
import pytest


@pytest.mark.parametrize("single_dc", [False, True])
def test_dp_output_ports_must_match_dc_ids(single_dc: bool):
    commands = (
        "\n".join(
            [
                "clean",
                f"config set sdk.single_data_contract_per_product {single_dc}",
                "testdata",
                "exit",
            ]
        )
        + "\n"
    )
    result = subprocess.run(
        ["uv", "run", "--no-sync", "dmesh", "-i"],
        input=commands,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr

    dps_resp = httpx.get("http://localhost:8000/dmesh/dps", timeout=10.0)
    dcs_resp = httpx.get("http://localhost:8000/dmesh/dcs", timeout=10.0)
    assert dps_resp.status_code == 200
    assert dcs_resp.status_code == 200

    dps = dps_resp.json()
    dcs = dcs_resp.json()
    dc_ids = {dc["id"] for dc in dcs if "id" in dc}

    dps_with_ports = [
        dp
        for dp in dps
        if dp.get("outputPorts")
        and any(p.get("contractId") or p.get("dataContractId") for p in dp["outputPorts"])
    ]
    assert len(dps_with_ports) > 0, "Expected Data Products with outputPorts"

    for dp in dps_with_ports:
        for port in dp["outputPorts"]:
            dc_id = port.get("contractId") or port.get("dataContractId")
            if dc_id:
                assert dc_id in dc_ids, (
                    f"Data product '{dp.get('name')}' output port '{port.get('name')}' "
                    f"contractId '{dc_id}' did not match any data contract id in /dmesh/dcs ({dc_ids})"
                )
