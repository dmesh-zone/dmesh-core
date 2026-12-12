"""dm config subcommands — inspect and update configuration settings."""

import json
import os
from typing import Any

import typer
from dmesh.sdk.config import get_settings
from rich.console import Console

app = typer.Typer(no_args_is_help=True)
_console = Console()


def _flatten_dict(data: dict[str, Any], prefix: str = "") -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict) and value:
            items.extend(_flatten_dict(value, full_key))
        else:
            items.append((full_key, value))
    return items


def _coerce_value(raw: str, current: Any) -> Any:
    if raw.lower() in ("none", "null"):
        return None
    if isinstance(current, bool):
        lowered = raw.lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
        raise typer.BadParameter(f"Expected boolean value for '{raw}'")
    if isinstance(current, int):
        return int(raw)
    if isinstance(current, dict):
        return json.loads(raw)
    return raw


def _format_value(value: Any) -> str:
    if isinstance(value, str):
        return f'[green]"{value}"[/green]'
    if isinstance(value, bool):
        return f"[cyan]{value}[/cyan]"
    if isinstance(value, (int, float)):
        return f"[yellow]{value}[/yellow]"
    if value is None:
        return "[dim]None[/dim]"
    return f"[magenta]{value}[/magenta]"


@app.command("get")
def get_config() -> None:
    """List all configuration keys and values."""
    settings = get_settings()
    entries = _flatten_dict(settings.model_dump())
    for idx, (key, value) in enumerate(entries, start=1):
        _console.print(f"{idx}. {key} = {_format_value(value)}")


@app.command("set")
def set_config(
    key: str = typer.Argument(
        ..., help="Config number (from 'config get') or dotted key."
    ),
    value: str = typer.Argument(..., help="New value to set."),
) -> None:
    """Set a configuration property by number or dotted key."""
    settings = get_settings()
    entries = _flatten_dict(settings.model_dump())

    target_key = key
    if key.isdigit():
        idx = int(key)
        if idx < 1 or idx > len(entries):
            typer.echo(
                f"Invalid config number: {key} (valid range: 1-{len(entries)})",
                err=True,
            )
            raise typer.Exit(code=1)
        target_key = entries[idx - 1][0]

    parts = target_key.split(".", 1)
    if len(parts) != 2 or not hasattr(settings, parts[0]):
        typer.echo(f"Unknown config key: {target_key}", err=True)
        raise typer.Exit(code=1)

    section_name, field_name = parts
    section = getattr(settings, section_name)
    if not hasattr(section, field_name):
        typer.echo(f"Unknown config key: {target_key}", err=True)
        raise typer.Exit(code=1)

    current_val = getattr(section, field_name)
    coerced = _coerce_value(value, current_val)
    setattr(section, field_name, coerced)
    os.environ[f"DMESH_{section_name.upper()}__{field_name.upper()}"] = value
    typer.echo(f"Set {target_key} = {coerced}")


@app.command("set")
def set_config(
    key: str = typer.Argument(..., help="Config number (from 'config get') or dotted key."),
    value: str = typer.Argument(..., help="New value to set."),
) -> None:
    """Set a configuration property by number or dotted key."""
    settings = get_settings()
    entries = _flatten_dict(settings.model_dump())

    target_key = key
    if key.isdigit():
        idx = int(key)
        if idx < 1 or idx > len(entries):
            typer.echo(f"Invalid config number: {key} (valid range: 1-{len(entries)})", err=True)
            raise typer.Exit(code=1)
        target_key = entries[idx - 1][0]

    parts = target_key.split(".", 1)
    if len(parts) != 2 or not hasattr(settings, parts[0]):
        typer.echo(f"Unknown config key: {target_key}", err=True)
        raise typer.Exit(code=1)

    section_name, field_name = parts
    section = getattr(settings, section_name)
    if not hasattr(section, field_name):
        typer.echo(f"Unknown config key: {target_key}", err=True)
        raise typer.Exit(code=1)

    current_val = getattr(section, field_name)
    coerced = _coerce_value(value, current_val)
    setattr(section, field_name, coerced)
    os.environ[f"DMESH_{section_name.upper()}__{field_name.upper()}"] = value
    typer.echo(f"Set {target_key} = {coerced}")
