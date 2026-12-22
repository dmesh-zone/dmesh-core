import asyncio
import hashlib
import json
from typing import Any

import httpx
from dmesh.api.dependencies import get_dc_repo, get_dp_repo
from dmesh.sdk import discover
from dmesh.sdk.config import get_settings
from dmesh.sdk.ports.repository import DataContractRepository, DataProductRepository
from fastapi import APIRouter, Depends, Query, Request, Response

discover_router = APIRouter(tags=["Discovery"])


def _etag_response(data: Any, request: Request) -> Response:
    body = json.dumps(data, separators=(",", ":"), sort_keys=True, default=str).encode(
        "utf-8"
    )
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    return Response(
        content=b"" if request.method == "HEAD" else body,
        media_type="application/json",
        headers={"ETag": etag, "Content-Length": str(len(body))},
    )


@discover_router.api_route("/discover", methods=["GET", "HEAD"])
async def get_discover(
    request: Request,
    domain: str = Query(None),
    name: str = Query(None),
    dp_id: str = Query(None),
    dp_repo: DataProductRepository = Depends(get_dp_repo),
    dc_repo: DataContractRepository = Depends(get_dc_repo),
):
    """
    Discover Data Products and their associated Data Contracts.
    Can filter by domain and name, or by a specific Data Product ID.
    """
    data = await discover(
        dp_repo=dp_repo, dc_repo=dc_repo, domain=domain, name=name, dp_id=dp_id
    )
    return _etag_response(data, request)


@discover_router.api_route("/discover-multi-environment", methods=["GET", "HEAD"])
async def get_discover_multi_environment(
    request: Request,
    domain: str = Query(None),
    name: str = Query(None),
    dp_id: str = Query(None),
):
    """
    Discover Data Products and their associated Data Contracts across multiple environments.
    """
    settings = get_settings()
    environments = settings.api.environments

    if not environments:
        return _etag_response([], request)

    async def fetch_env(env_name: str, url: str) -> dict:
        params = {}
        if domain:
            params["domain"] = domain
        if name:
            params["name"] = name
        if dp_id:
            params["dp_id"] = dp_id

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, params=params, timeout=10.0)
                if response.status_code == 200:
                    return {"env": env_name, "data": response.json()}
                else:
                    return {
                        "env": env_name,
                        "data": [],
                        "errorMessage": f"HTTP code {response.status_code}",
                    }
        except Exception as e:
            return {"env": env_name, "data": [], "errorMessage": str(e)}

    tasks = [fetch_env(env, url) for env, url in environments.items()]
    results = await asyncio.gather(*tasks)

    return _etag_response(results, request)
