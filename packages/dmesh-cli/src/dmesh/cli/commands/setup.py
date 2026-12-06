from enum import Enum
from typing import Optional

import typer
from dmesh.cli.setup.errors import (
    ConfigWriteError,
    ContainerStartError,
    DockerNotAvailableError,
    HealthCheckTimeoutError,
    ImageBuildError,
    ImagePullError,
)
from dmesh.cli.setup.feedback import ConsoleFeedback
from dmesh.cli.setup.orchestrator import SetupOrchestrator


class TopologyChoice(str, Enum):
    docker_postgres = "docker-postgres"
    docker_rest_pxy_postgres = "docker-rest-pxy-postgres"
    docker_rest_pxy_mem = "docker-rest-pxy-mem"
    docker_rest_pxy_filesystem = "docker-rest-pxy-filesystem"
    databricks_rest_pxy = "databricks-rest-pxy"
    filesystem = "filesystem"


app = typer.Typer()


@app.command()
def setup(
    flush: bool = typer.Option(
        False, "--flush", help="Delete all data products after initialisation."
    ),
    rebuild: bool = typer.Option(
        False, "-r", "--rebuild/--no-rebuild", help="Rebuild docker-compose."
    ),
    topology: TopologyChoice = typer.Option(
        TopologyChoice.docker_postgres,
        "-t",
        "--topology",
        help="Setup topology to use.",
    ),
    spec_extra_path: Optional[str] = typer.Option(
        None,
        "--spec-extra-path",
        help="Intermediate path appended to filesystem root (e.g. foo/bar).",
    ),
) -> None:
    """Setup the data mesh environment."""
    feedback = ConsoleFeedback()
    import asyncio

    try:
        asyncio.run(
            SetupOrchestrator(feedback).run(
                flush=flush,
                rebuild=rebuild,
                topology=topology.value,
                spec_extra_path=spec_extra_path,
            )
        )
    except DockerNotAvailableError as e:
        feedback.error(str(e))
        raise typer.Exit(code=1)
    except (
        ImagePullError,
        ImageBuildError,
        ContainerStartError,
        HealthCheckTimeoutError,
        ConfigWriteError,
    ) as e:
        feedback.error(str(e))
        raise typer.Exit(code=1)
