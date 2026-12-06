"""dm get command group."""

import asyncio
import uuid
from pathlib import Path
from typing import Optional

import typer
import yaml
from dmesh.cli.put.history import last_dc, last_dp
from dmesh.cli.utils import get_service

app = typer.Typer(no_args_is_help=True)

DEFAULT_VERSION = "v1.0.0"


def _write_spec(spec: dict, filename: Path) -> Path:
    with filename.open("w") as f:
        yaml.dump(spec, f, default_flow_style=False, allow_unicode=True)
    return filename


def _handle_output(spec: dict, format: str, filename: Path) -> None:
    import json

    from rich.console import Console
    from rich.syntax import Syntax

    console = Console()

    if format == "json":
        json_str = json.dumps(spec, indent=2)
        console.print(Syntax(json_str, "json", theme="ansi_dark", word_wrap=True))
    elif format == "yaml":
        yaml_str = yaml.dump(spec, default_flow_style=False, allow_unicode=True)
        console.print(Syntax(yaml_str, "yaml", theme="ansi_dark", word_wrap=True))
    elif format == "file":
        _write_spec(spec, filename)
        typer.echo(str(filename))
    else:
        raise typer.BadParameter(f"Unsupported format: {format}")


async def _get_dp(
    path: Optional[str] = None,
    domain: Optional[str] = None,
    name: Optional[str] = None,
    version: Optional[str] = None,
    output: str = "yaml",
):
    async with get_service() as service:
        if domain and name:
            ver = version or DEFAULT_VERSION
            results = await service.list_data_products(domain=domain, name=name)
            results = [
                r
                for r in results
                if (r.get("version") if isinstance(r, dict) else r.version) == ver
            ]
            if not results:
                raise ValueError(
                    f"No data product found for domain={domain} name={name} version={ver}"
                )

            first = results[0]
            spec = first if isinstance(first, dict) else first.specification
            _handle_output(spec, output, Path(f"{domain}_{name}_{ver}.yaml"))
            return

        if path is not None:
            is_uuid = False
            try:
                uuid.UUID(path)
                is_uuid = True
            except ValueError:
                pass

            if is_uuid:
                dp_obj = await service.get_data_product(path, include_metadata=True)
                if not dp_obj:
                    raise ValueError(f"Data product {path} not found.")
                if isinstance(dp_obj, dict):
                    spec = dp_obj.get("specification", dp_obj)
                    domain_str = dp_obj.get("domain", "unknown")
                    name_str = dp_obj.get("name", "unknown")
                    version_str = dp_obj.get("version", "v1.0.0")
                else:
                    spec = dp_obj.specification
                    domain_str = dp_obj.domain
                    name_str = dp_obj.name
                    version_str = dp_obj.version

                _handle_output(
                    spec, output, Path(f"{domain_str}_{name_str}_{version_str}.yaml")
                )
                return
            else:
                p = Path(path)
                if not p.exists():
                    # Try finding by name
                    results = await service.list_data_products(name=path)
                    if results:
                        first = results[0]
                        spec = first if isinstance(first, dict) else first.specification
                        domain_str = (
                            first.get("domain", "unknown")
                            if isinstance(first, dict)
                            else first.domain
                        )
                        name_str = (
                            first.get("name", "unknown")
                            if isinstance(first, dict)
                            else first.name
                        )
                        version_str = (
                            first.get("version", "v1.0.0")
                            if isinstance(first, dict)
                            else first.version
                        )

                        _handle_output(
                            spec,
                            output,
                            Path(f"{domain_str}_{name_str}_{version_str}.yaml"),
                        )
                        return
                    else:
                        raise ValueError(f"File or Data Product name not found: {path}")

                existing = yaml.safe_load(p.read_text()) or {}
                d = existing.get("domain", "")
                n = existing.get("name", "")
                ver = existing.get("version", DEFAULT_VERSION)
                if not d or not n:
                    raise ValueError(
                        "YAML file must contain 'domain' and 'name' fields."
                    )

                results = await service.list_data_products(domain=d, name=n)
                # results are specs if include_metadata=False
                results = [
                    r
                    for r in results
                    if (r.get("version") if isinstance(r, dict) else r.version) == ver
                ]
                if not results:
                    raise ValueError(
                        f"No data product found for domain={d} name={n} version={ver}"
                    )

                first = results[0]
                spec = first if isinstance(first, dict) else first.specification

                if output == "file":
                    _write_spec(spec, p)
                    typer.echo(str(p))
                else:
                    _handle_output(spec, output, p)
                return

        entry = last_dp()
        if not entry:
            raise ValueError(
                "No history found. Run 'dm put dp' first or provide --domain/--name."
            )

        dp_id = entry["id"]
        dp_obj = await service.get_data_product(dp_id, include_metadata=True)
        if not dp_obj:
            raise ValueError(f"Data product {dp_id} not found in repository.")

        if isinstance(dp_obj, dict):
            spec = dp_obj.get("specification", dp_obj)
            domain_str = dp_obj.get("domain", "unknown")
            name_str = dp_obj.get("name", "unknown")
            version_str = dp_obj.get("version", "v1.0.0")
        else:
            spec = dp_obj.specification
            domain_str = dp_obj.domain
            name_str = dp_obj.name
            version_str = dp_obj.version

        _handle_output(
            spec, output, Path(f"{domain_str}_{name_str}_{version_str}.yaml")
        )


@app.command("dp")
def dp(
    path: Optional[str] = typer.Argument(
        None, help="Path to an existing ODPS YAML file to refresh OR a Data Product ID."
    ),
    domain: Optional[str] = typer.Option(None, "--domain", help="Data product domain."),
    name: Optional[str] = typer.Option(None, "--name", help="Data product name."),
    version: Optional[str] = typer.Option(
        None, "--version", help="Data product version (default: v1.0.0)."
    ),
    output: str = typer.Option(
        "yaml", "--output", "-o", help="Output format: yaml, json, file."
    ),
) -> None:
    """Fetch a data product from the data mesh."""
    try:
        asyncio.run(_get_dp(path, domain, name, version, output))
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1)


async def _get_dc(dc_id: Optional[str], output: str):
    async with get_service() as service:
        if dc_id is None:
            entry = last_dc()
            if not entry:
                raise ValueError(
                    "No history found. Provide a DC_ID or run 'dmesh put dc' first."
                )
            dc_id = entry["id"]

        dc_obj = await service.get_data_contract(dc_id, include_metadata=True)
        if not dc_obj:
            raise ValueError(f"Data contract {dc_id} not found.")

        dc_dp_id = (
            dc_obj.get("data_product_id")
            if isinstance(dc_obj, dict)
            else dc_obj.data_product_id
        )
        parent_dp = await service.get_data_product(
            str(dc_dp_id) if dc_dp_id else "", include_metadata=True
        )

        if isinstance(parent_dp, dict):
            domain = parent_dp.get("domain", "unknown")
            dp_name = parent_dp.get("name", "unknown")
        elif parent_dp:
            domain = parent_dp.domain
            dp_name = parent_dp.name
        else:
            domain = "unknown"
            dp_name = "unknown"

        filename = Path(f"{domain}_{dp_name}_{dc_id}.yaml")

        spec = (
            dc_obj.get("specification", dc_obj)
            if isinstance(dc_obj, dict)
            else dc_obj.specification
        )
        _handle_output(spec, output, filename)


@app.command("dc")
def dc(
    dc_id: Optional[str] = typer.Argument(None, help="Data contract ID."),
    output: str = typer.Option(
        "yaml", "--output", "-o", help="Output format: yaml, json, file."
    ),
) -> None:
    """Fetch a data contract by ID."""
    try:
        asyncio.run(_get_dc(dc_id, output))
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1)
