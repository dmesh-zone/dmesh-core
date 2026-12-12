import asyncio
import re
from pathlib import Path
from typing import Any, Optional

import typer
from dmesh.cli.utils import get_service

app = typer.Typer()

TESTDATA_DIR = Path(__file__).parent / "testdata"
SPEC_FILE = TESTDATA_DIR / "testdata_finance_mermaid.md"


def get_available_files_text() -> str:
    if TESTDATA_DIR.exists():
        files = [f.name for f in TESTDATA_DIR.glob("*.md")]
        if files:
            return "Available testdata files in default directory:\n" + "\n".join(
                f"  - {f}" for f in files
            )
    return "No testdata files found in default directory."


def _strip_mermaid_markers(text: str) -> str:
    text = text.strip()
    if text.startswith("```mermaid"):
        prefix_len = len("```mermaid")
        text = text[prefix_len:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()
    return text


def get_default_spec() -> str:
    if SPEC_FILE.exists():
        return _strip_mermaid_markers(SPEC_FILE.read_text())
    return ""


def parse_mermaid_mesh(spec: str):
    # New parser following SCRATCH.md specification
    domains = set()
    dps = {}  # name -> { domain, dp_type, schemas: [], attributes: {} }
    schemas = {}  # name -> { properties: [] }
    edges = []  # (from, to, type)

    # 0. Strip comments
    lines = [line for line in spec.split("\n") if not line.strip().startswith("#")]
    spec = "\n".join(lines)

    # 1. Parse Classes
    class_pattern = re.compile(
        r"class\s+([a-zA-Z0-9_.-]+)\s*\{([\s\S]*?)\}", re.MULTILINE
    )
    for class_match in class_pattern.finditer(spec):
        class_name = class_match.group(1)
        content = class_match.group(2)

        # Identify type by stereotype
        is_domain = "<<domain>>" in content
        is_dp = "<<data-product>>" in content or "<<dp>>" in content
        is_schema = "<<data-contract-schema>>" in content or "<<dc-schema>>" in content

        # Extract attributes/properties
        attrs = {}
        props = []
        for line in content.strip().split("\n"):
            line = line.strip()
            if not line or line.startswith("<<"):
                continue

            # Match attr: value or prop: type
            match = re.match(r"([a-zA-Z0-9_.-]+)\s*:\s*(.+)", line)
            if match:
                k, v = match.group(1), match.group(2).strip()
                attrs[k] = v
                props.append({"name": k, "type": v})

        if is_domain:
            domains.add(class_name)
        elif is_dp:
            dps[class_name] = {
                "name": class_name,
                "dp_type": attrs.get("type", "sourceAligned"),
                "domain": None,
                "schemas": [],
                "attributes": attrs,
            }
        elif is_schema:
            schemas[class_name] = {"name": class_name, "properties": props}

    # 2. Parse Edges
    # from --> to : type
    edge_pattern = re.compile(
        r"([a-zA-Z0-9_.-]+)\s*(?:-->|->)\s*([a-zA-Z0-9_.-]+)\s*(?::\s*([a-zA-Z0-9_.-]+))?"
    )
    for edge_match in edge_pattern.finditer(spec):
        u, v, t = edge_match.group(1), edge_match.group(2), edge_match.group(3)
        edges.append((u, v, t))

        # Resolve relationships
        if t == "owns":
            if v in dps:
                dps[v]["domain"] = u
        elif t == "exposes":
            if u in dps and v in schemas:
                dps[u]["schemas"].append(v)
        elif t == "provides":
            # Consumption edge: u provides to v
            pass

    # Post-process: handle DPs with missing domains
    for name, info in dps.items():
        if not info["domain"]:
            info["domain"] = "default"

    return dps, schemas, edges


def _resolve_schema_ref(schema: dict, root_schema: dict) -> dict:
    while isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        if ref.startswith("#/$defs/"):
            def_name = ref.split("/")[-1]
            schema = root_schema.get("$defs", {}).get(def_name, {})
        else:
            break
    return schema


def _filter_by_schema(data: Any, schema: dict, root_schema: dict) -> Any:
    schema = _resolve_schema_ref(schema, root_schema)

    if isinstance(data, dict):
        if not isinstance(schema, dict):
            return data

        required = schema.get("required", [])
        filtered = {}
        for k, v in data.items():
            if k in required:
                prop_schema = schema.get("properties", {}).get(k, {})
                filtered[k] = _filter_by_schema(v, prop_schema, root_schema)
        return filtered
    elif isinstance(data, list):
        if isinstance(schema, dict):
            items_schema = schema.get("items", {})
            if items_schema:
                return [
                    _filter_by_schema(item, items_schema, root_schema) for item in data
                ]
        return data
    else:
        return data


async def _generate_testdata(spec: str, lean: bool = False):
    dps_info, schemas_info, edges = parse_mermaid_mesh(spec)

    root_schema = None
    if lean:
        from dmesh.sdk.config import get_settings
        from dmesh.sdk.custom_validator.validator import load_schema

        settings = get_settings()
        schema_path = getattr(
            settings.sdk, "custom_validation_data_product_schema", None
        )
        if not schema_path:
            schema_path = (
                "examples/custom-validation/schemas/custom-odps-json-schema-v1.0.0.json"
            )
        try:
            root_schema = load_schema(schema_path)
        except Exception as e:
            typer.echo(
                f"Warning: failed to load lean schema {schema_path}: {e}", err=True
            )
            root_schema = None

    async with get_service() as sdk:
        dp_id_map = {}  # name -> id
        semaphore = asyncio.Semaphore(20)

        async def create_dp(name, info):
            async with semaphore:
                typer.echo(
                    f"Creating Data Product: {info['domain']}.{name} ({info['dp_type']})"
                )

                from typing import Any

                dp_spec: dict[str, Any] = {
                    "domain": info["domain"],
                    "name": name,
                    "version": "v1",
                    "type": info["dp_type"],
                    "customProperties": [],
                    "outputPorts": [],
                }

                KNOWN_ODPS_ATTRS = {
                    "apiVersion",
                    "kind",
                    "id",
                    "name",
                    "deprecated",
                    "synonyms",
                    "version",
                    "type",
                    "status",
                    "domain",
                    "description",
                    "tags",
                    "identities",
                    "terms",
                    "customProperties",
                    "outputPorts",
                    "internalPorts",
                    "inputPorts",
                    "facilities",
                }

                for k, v in info["attributes"].items():
                    keys = k.split(".")
                    top_level_key = keys[0]

                    if top_level_key in KNOWN_ODPS_ATTRS:
                        current = dp_spec
                        for key in keys[:-1]:
                            if key not in current or not isinstance(current[key], dict):
                                current[key] = {}
                            current = current[key]
                        current[keys[-1]] = v
                    else:
                        dp_spec["customProperties"].append({"property": k, "value": v})

                if not lean:
                    for schema_name in info["schemas"]:
                        dp_spec["outputPorts"].append(
                            {"name": schema_name, "version": "v1"}
                        )

                if lean and root_schema is not None:
                    dp_spec = _filter_by_schema(dp_spec, root_schema, root_schema)

                    # Ensure only required attributes are generated for outputPorts
                    dp_spec["outputPorts"] = []
                    for schema_name in info["schemas"]:
                        dp_spec["outputPorts"].append({"name": schema_name})

                    dp_spec["_folder_name"] = name

                dp_obj = await sdk.put_data_product(
                    dp_spec, include_metadata=True, enrich=not lean, validate=not lean
                )
                dp_id_str = (
                    str(dp_obj.id)
                    if not isinstance(dp_obj, dict)
                    else str(dp_obj.get("id"))
                )

                dc_tasks = []
                if not lean and info["schemas"]:
                    schemas_to_build = (
                        [[s] for s in info["schemas"]]
                        if not sdk.single_data_contract_per_product
                        else [info["schemas"]]
                    )
                    for schema_group in schemas_to_build:
                        schema_entries = [
                            {
                                "name": s_name,
                                "physicalName": s_name,
                                "physicalType": "table",
                                "properties": [
                                    {
                                        "name": p["name"],
                                        "logicalType": p["type"],
                                        "physicalType": p["type"],
                                    }
                                    for p in schemas_info[s_name]["properties"]
                                ],
                            }
                            for s_name in schema_group
                            if s_name in schemas_info
                        ]
                        if not schema_entries:
                            continue

                        typer.echo(
                            f"  Creating Data Contract for schema: {', '.join(s['name'] for s in schema_entries)}"
                        )
                        dc_spec = {
                            "version": "v1",
                            "apiVersion": "v3.2.0",
                            "servers": [
                                {
                                    "host": (
                                        "https://my-workspace.cloud.databricks.com"
                                        f"/explore/data/{info['domain']}/{name}"
                                    ),
                                    "type": "databricks",
                                    "schema": name,
                                    "server": f"{info['domain']} workspace",
                                    "catalog": info["domain"],
                                    "environment": "dev",
                                }
                            ],
                            "roles": [
                                {
                                    "role": "ANALYST",
                                    "access": "read",
                                    "description": "Data Analyst role",
                                },
                                {
                                    "role": "ENGINEER",
                                    "access": "write",
                                    "description": "Data Engineer role",
                                },
                            ],
                            "schema": schema_entries,
                        }
                        dc_tasks.append(sdk.put_data_contract(dc_spec, dp_id=dp_id_str))

                if dc_tasks:
                    await asyncio.gather(*dc_tasks)

                return name, dp_id_str

        dp_tasks = [
            create_dp(name, info)
            for name, info in dps_info.items()
            if not (lean and info["dp_type"] == "application")
        ]
        results = await asyncio.gather(*dp_tasks)
        for res in results:
            if res is not None:
                name, dp_id = res
                dp_id_map[name] = dp_id

        async def create_edge(u, v, t):
            if lean:
                return
            if t == "provides":
                prod_id = dp_id_map.get(u)
                cons_id = dp_id_map.get(v)

                if prod_id and cons_id:
                    async with semaphore:
                        typer.echo(f"Creating edge: {u} -> {v}")
                        patch_spec = {
                            "customProperties": [
                                {
                                    "property": "dataUsageAgreements",
                                    "value": [
                                        {
                                            "info": {"active": True},
                                            "consumer": {"dataProductId": cons_id},
                                        }
                                    ],
                                }
                            ]
                        }
                        await sdk.patch_data_product(patch_spec, id=prod_id)

        edge_tasks = [create_edge(u, v, t) for u, v, t in edges]
        if edge_tasks:
            await asyncio.gather(*edge_tasks)


@app.callback(invoke_without_command=True, epilog=get_available_files_text())
def main(
    ctx: typer.Context,
    file: Optional[Path] = typer.Option(
        None,
        "--file",
        "-f",
        help="Path to a mermaid spec file. Can be a filename from the default testdata directory.",
    ),
    lean: bool = typer.Option(
        False,
        "--lean",
        "-l",
        help="Filter properties to only those required by the validation schema.",
    ),
):
    """Generate test data from a mermaid spec."""
    if ctx.invoked_subcommand:
        return

    spec = get_default_spec()
    if file:
        if not file.exists():
            testdata_file = TESTDATA_DIR / file.name
            if testdata_file.exists():
                file = testdata_file
            else:
                typer.echo(f"Error: File {file} not found.", err=True)
                raise typer.Exit(1)
        spec = _strip_mermaid_markers(file.read_text())

    try:
        import time

        start = time.perf_counter()
        asyncio.run(_generate_testdata(spec, lean=lean))
        elapsed = time.perf_counter() - start
        typer.echo(f"Test data generation complete in {elapsed:.4f} seconds.")
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        import traceback

        traceback.print_exc()
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
