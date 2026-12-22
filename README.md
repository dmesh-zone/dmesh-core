# dmesh-core

[![Test Suite](https://github.com/dmesh-zone/dmesh-core/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/dmesh-zone/dmesh-core/actions/workflows/tests.yml)
[![CodeQL](https://github.com/dmesh-zone/dmesh-core/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/dmesh-zone/dmesh-core/actions/workflows/codeql.yml)
[![Snyk Security Scan](https://github.com/dmesh-zone/dmesh-core/actions/workflows/snyk.yml/badge.svg?branch=main)](https://github.com/dmesh-zone/dmesh-core/actions/workflows/snyk.yml)


A modern, high-performance toolkit for managing **Open Data Mesh** specifications, focusing on Data Products and Data Contracts. This repository provides a unified `uv` workspace for the core SDK, REST API, and CLI components.

## 🏗️ Architecture Overview

The project is structured as a modular Python workspace with a clear separation of concerns:

-   **`dmesh-sdk`**: The core logic layer, built upon Python. Provides put, patch, get and delete operations for Open Data Product and Open Data Contract specifications through a repository factory pattern that supports in-memory (for testing) and PostgreSQL (for production-like) persistency. It is available in PyPI as [dmesh-sdk](https://pypi.org/project/dmesh-sdk) package.
-   **`dmesh-cli`**: A Typer-powered command-line interface for local-first development. It allows users to setup a local environment, and manage data product and data contract specifications stored in a PostgreSQL backend.
-   **`dmesh-api`**: A FastAPI backend. It provides a RESTful interface to allow visual discovery of Data Mesh using [DMesh viewer](https://github.com/dm3-org/dmesh-viewer), and allows external integrations. It uses `psycopg3` for robust, async PostgreSQL persistence.

```mermaid
graph TD
    User([User])
    Client([Python Client])
    Viewer([DMesh Viewer])
    
    subgraph Workspace [uv Workspace]
        direction TB
        CLI[dmesh-cli]
        API[dmesh-api]
        SDK[dmesh-sdk]
        
        subgraph SDK_Internals [SDK Internals]
            Factory["Repository Factory<br><small>optional rest proxy using dmesh-api<br>rest_persistency_proxy=True"] 
        end
        
        CLI --> SDK
        API --> SDK
        SDK --> Factory
    end
    
    User --> CLI
    User --> API
    Client --> SDK
    Viewer --> API
    
    Factory -- "db_type=postgres" --> PG[(PostgreSQL)]
    Factory -- "in_memory_persistency=True" --> MEM[(In-Memory)]
    Factory -- "filesystem_persistency=True" --> FS[(Filesystem)]

```
For integration with Databricks Apps see dmesh-api [DATABRICKS.md](./packages/dmesh-api/DATABRICKS.md)

---

## 🛠️ SDK Usage

The `dmesh-sdk` is built natively for asynchronous operations, supporting in-memory storage for testing and PostgreSQL for production.

#### Usage Example (PostgreSQL)

Before running it, run the PostgreSQL docker with following command:
```bash
docker-compose up -d
```

Also ensure your environment variables are set (either in a `.env` file or exported in your shell):

```env
DMESH_DB__HOST=localhost
DMESH_DB__PORT=5432
DMESH_DB__USER=postgres
DMESH_DB__PASSWORD=postgres
DMESH_DB__NAME=postgres
DMESH_DB__SCHEMA_NAME=dmesh
```

Run the code shown below as follows:

```shell
uv run python packages/dmesh-sdk/quickstart_postgres.py
```

```python
import asyncio
import selectors
from dmesh.sdk import AsyncSDK, RepositoryFactory, get_settings

async def main():
    # Load settings from config service
    settings = get_settings()

    # Initialize a PostgreSQL repository using settings
    factory = RepositoryFactory().create_from_settings(settings, db_type="postgres")
    
    # Use the SDK as an asynchronous context manager
    async with AsyncSDK(factory) as sdk:
        # Register a data product (idempotent)
        dp_spec = {
            "domain": "finance",
            "name": "ledger"
        }

        dp = await sdk.put_data_product(dp_spec)
        stored_dp = await sdk.get_data_product(dp['id'])
        print(f"Registered Data Product ID: {stored_dp['id']}")
        print(f"Data Product: {stored_dp}")
        dc_spec = {}
        dc = await sdk.put_data_contract(dc_spec, stored_dp['id'])
        stored_dc = await sdk.get_data_contract(dc['id'])
        print(f"Registered Data Contract ID: {stored_dc['id']}")
        print(f"Data Contract: {stored_dc}")

if __name__ == "__main__":
    # Ensure correct loop factory for Windows if needed, though run() usually handles it
    asyncio.run(main(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
```

---


## 💻 CLI Usage

The `dmesh` CLI provides a set of tools to manage your Data Mesh environment.

---

## 🐳 Docker Development Sandbox

For a consistent development environment, you can use the included Docker configuration. This starts the PostgreSQL database, the REST API, and a dedicated CLI.

### 🚀 Starting the Environment

This section shows the docker building blocks for illustration purposes, however, it is recommended to use dmesh-cli `setup` and `teardown` commands to start and stop the docker environment (more on that below).

> [!IMPORTANT]
> When using for the first time or when rebuilding after changes (if you modify source code, you must rebuild the Docker images for the changes to take effect:
> ```bash
> docker-compose up --build -d
> ```

```bash
# Start all services (db, api, and cli)
docker-compose up -d
```


### 🛠️ Using the CLI

The `cli` container comes pre-configured with all dependencies and the `dmesh` command installed globally.

```bash
# Enter the CLI
docker-compose exec cli bash

# Run dmesh commands directly (no 'uv run' needed inside)
dmesh --help
dmesh setup
dmesh list dps
```

The sandbox mounts your local directory, so any code changes you make in your IDE are immediately reflected inside the container.

---

## 💻 Local CLI Usage

### Installation & Setup

Ensure you have [uv](https://github.com/astral-sh/uv) installed, then sync the workspace:

```bash
uv sync
```

### Quick start

Easiest way to start is to use the CLI in interactive mode
> Docker needs to be running to setup the local environment

Start CLI in interactive mode
```shell
uv run dmesh -i
```

Run required docker containers: 
```shell
dmesh> setup
Initializing local data mesh environment...
Starting infrastructure via docker-compose...
...
Data mesh initialised and ready (Postgres mode).
```

```shell
dmesh> testdata
Creating Data Product: finance.sap_fi (sourceAligned)
  Creating Data Contract for schema: accounting_document_line_items
Creating Data Product: finance.account_receivables_ledger (curated)
  Creating Data Contract for schema: customer_open_items
Creating Data Product: finance.360_finance (consumerAligned)
  Creating Data Contract for schema: financial_overview_report
Creating Data Product: finance.360_finance_application (application)
Creating edge: sap_fi -> account_receivables_ledger
Creating edge: account_receivables_ledger -> 360_finance
Creating edge: 360_finance -> 360_finance_application
Test data generation complete.
```

```shell
dmesh> list dps
ID                                    DOMAIN                NAME                            VERSION       STATUS
----------------------------------------------------------------------------------------------------------------------
50ac0fd8-0c42-5bb4-94be-09cb3324e951  finance               360_finance                     v1.0.0        ACTIVE
05167ad3-b99a-52f3-8806-faa1bef615da  finance               360_finance_application         v1.0.0        ACTIVE
172f12b3-bc54-5d75-95e7-a241182f8cda  finance               account_receivables_ledger      v1.0.0        ACTIVE
0a9a3c38-38ac-585c-9712-55649082db66  finance               sap_fi                          v1.0.0        ACTIVE
86970a19-3490-5cdd-bfe9-de71394a85f1  finance               sap_fi data source              v1.0.0        ACTIVE
```

### Common Commands

**Setup the local environment (starts infrastructure):**
```bash
uv run dmesh setup
```

You can optionally specify a topology when setting up the environment. For example, to connect to a remote Databricks App backend using M2M authentication:
```bash
uv run dmesh setup --topology databricks-rest-pxy
```

**Force a clean environment (teardown + setup):**
```bash
uv run dmesh reset
```

**Tear down the environment (stops infrastructure):**
```bash
uv run dmesh teardown --full
```

**Generate Test Data:**
```bash
uv run dmesh testdata
```

**List Data Products:**
```bash
uv run dmesh list dps
```

**Delete data:**
```bash
uv run dmesh clean
``` 

**Manage Data Products:**
```bash
# Register a Data Product from a YAML specification
uv run dmesh put dp path/to/spec.yaml

# List all registered Data Products
uv run dmesh list dps

# Get specific Data Product spec
uv run dmesh get dp <id>
```

**Manage Data Contracts:**
```bash
# Register a Data Contract for a parent Data Product
uv run dmesh put dc path/to/contract.yaml --dp <dp-id>

# List Data Contracts for a product
uv run dmesh list dcs --dp <dp-id>

# Get specific Data Contract spec
uv run dmesh get dc <id>
```

### Launching the API

Start the backend server locally using Uvicorn:

```bash
uv run uvicorn dmesh.api.main:app --reload
```

If you are running the API via **Docker**, remember to rebuild after making changes:
```bash
docker-compose up --build api
```

### 🌐 API Documentation

Once the server is running, you can explore and interact with the **interactive OpenAPI (Swagger) documentation**:

-   **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
-   **Redoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

All endpoints are consistently namespaced (default: `/dmesh/`) and support full aliasing (e.g., `/dmesh/dp`, `/dmesh/dps`, or `/dmesh/data-product` are all valid).

### 🔍 Discovery APIs
- `GET /dmesh/discover`: Discover all data products and their data contracts in the current environment.
- `GET /dmesh/discover-multi-environment`: Discover data products and data contracts across multiple configured environments (e.g. Dev, QA, Prod). Target environments are configured via the `api.environments` dictionary in `base.toml` or via environment variables (e.g., `DMESH_API__ENVIRONMENTS__DEV="http://..."`).

---

## 🧪 Testing

Run the full unified test suite from the repository root:

```bash
### Run unit tests (logic & models)
uv run pytest tests/unit

### Run integration tests
uv run pytest tests/integration
```

### ⚡ Performance Testing

Heavy performance integration tests are **skipped by default** to keep the development loop fast. You can explicitly opt-in to running performance checks by appending the `--run-perf` flag:

```bash
### Run integration tests including performance suites
uv run pytest tests/integration --run-perf
```

---

## ⚙️ Configuration Management

`dmesh-core` uses a hierarchical configuration system powered by `pydantic-settings`. It supports profiles, environment variable overrides, and `.env` files for secrets management.

### 📜 Configuration Directory
All base and profile-specific configurations reside in the `config/` directory:
- `config/base.toml`: Shared defaults for all environments.
- `config/{profile}.toml`: Overrides for a specific profile (e.g., `development.toml`, `docker.toml`).

> see examples/config/base.toml, examples/config/local_docker.toml for examples of config files.

### 🌍 Environment Selection
The active profile is selected using the `APP_ENV` environment variable:
```bash
# Select the 'local_docker' profile (will load config/local_docker.toml)
export APP_ENV="local_docker"
```

### 🔐 Secrets and .env Files
Secrets should be stored in `.env` files at the project root. The system loads them in the following order:
1. `.env.{APP_ENV}`: Profile-specific secrets (e.g., `.env.production`).
2. `.env`: Base/local secrets.

> see examples/.env.local_docker for an example of a .env file.

> [!IMPORTANT]
> `.env` and profile-specific `.env.*` files are gitignored by default to prevent accidental secret leakage, except for `.env.development`.

### 🔝 Priority Stack
Configuration is resolved using the following priority (highest to lowest):
1. **CLI Flags / Runtime Args**: Passed directly to the settings constructor.
2. **Environment Variables**: Prefixed with `DMESH_` (e.g., `DMESH_DB__PORT="5433"`).
3. **`.env.{profile}` file**
4. **`.env` file**
5. **`config/{profile}.toml`**
6. **`config/base.toml`**
7. **Code Defaults**

### 🛠️ Overriding via Environment Variables
You can override any setting using environment variables with the `DMESH_` prefix. For nested settings, use double underscores `__`:
```bash
export DMESH_DB__HOST="localhost"
export DMESH_DB__PORT="5432"
...
```

### 🐍 Usage in Code
The settings are validated at startup. Missing required secrets will cause the application to exit with an error.

```python
from dmesh.sdk.config import get_settings

# This will validate the full config and exit if secrets are missing
settings = get_settings()

print(f"Connecting to {settings.db.host}:{settings.db.port}")
```

---

### ⚙️ Supported Configuration Options

| Option | Environment Variable | Default | Description |
|--------|----------------------|---------|-------------|
| **Database (`db`)** | | | |
| `host` | `DMESH_DB__HOST` | `"localhost"` | PostgreSQL host |
| `port` | `DMESH_DB__PORT` | `5432` | PostgreSQL port |
| `user` | `DMESH_DB__USER` | `"postgres"` | PostgreSQL user |
| `password` | `DMESH_DB__PASSWORD` | `"postgres"` | PostgreSQL password |
| `name` | `DMESH_DB__NAME` | `"postgres"` | PostgreSQL database name |
| `schema_name` | `DMESH_DB__SCHEMA_NAME` | `"dmesh"` | PostgreSQL schema name for dmesh tables |
| **API (`api`)** | | | |
| `host` | `DMESH_API__HOST` | `"0.0.0.0"` | API server host |
| `port` | `DMESH_API__PORT` | `8000` | API server port |
| `debug` | `DMESH_API__DEBUG` | `false` | Enable API debug mode |
| `base_path` | `DMESH_API__BASE_PATH` | `"dmesh"` | Base path for API routing |
| `environments` | `DMESH_API__ENVIRONMENTS` | `{}` | Dictionary of target environments for multi-environment discovery |
| **SDK (`sdk`)** | | | |
| `in_memory_persistency` | `DMESH_SDK__IN_MEMORY_PERSISTENCY` | `false` | Enable in-memory persistency instead of PostgreSQL |
| `rest_persistency_proxy` | `DMESH_SDK__REST_PERSISTENCY_PROXY` | `false` | Toggle to use the API as a backend instead of direct DB access |
| `rest_persistency_proxy_url` | `DMESH_SDK__REST_PERSISTENCY_PROXY_URL` | `"http://localhost:8000"` | Base URL of the API for SDK interactions |
| `rest_persistency_proxy_uses_databricks_m2m` | `DMESH_SDK__REST_PERSISTENCY_PROXY_USES_DATABRICKS_M2M` | `false` | Enable Databricks M2M token generation for the REST persistency proxy requests. Requires standard Databricks env vars (e.g., `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET`). |
| `rest_persistency_proxy_ssl_verify` | `DMESH_SDK__REST_PERSISTENCY_PROXY_SSL_VERIFY` | `false` | Enable SSL certificate verification for REST proxy requests |
| `single_data_contract_per_product` | `DMESH_SDK__SINGLE_DATA_CONTRACT_PER_PRODUCT` | `true` | Restrict to one data contract per data product |
| `dua_start_date_default` | `DMESH_SDK__DUA_START_DATE_DEFAULT` | `"2026-01-01"` | Default start date for Data Usage Agreements |
| `dua_purpose_default` | `DMESH_SDK__DUA_PURPOSE_DEFAULT` | `"Unknown purpose"` | Default purpose for Data Usage Agreements |
| `data_product_status_default` | `DMESH_SDK__DATA_PRODUCT_STATUS_DEFAULT` | `"active"` | Default status for new Data Products |
| `data_contract_status_default` | `DMESH_SDK__DATA_CONTRACT_STATUS_DEFAULT` | `"active"` | Default status for new Data Contracts |
| `expand_port_adapters` | `DMESH_SDK__EXPAND_PORT_ADAPTERS` | `true` | Enable automated port adapter expansion |
| `enrich_output_ports` | `DMESH_SDK__ENRICH_OUTPUT_PORTS` | `true` | Enable enrichment of output ports |
| `auto_data_source_dp_creation_upon_source_aligned_dp_creation` | `DMESH_SDK__AUTO_DATA_SOURCE_DP_CREATION_UPON_SOURCE_ALIGNED_DP_CREATION` | `true` | Auto-create Data Source DP for Source Aligned DPs |
| `auto_data_product_id_in_data_contract` | `DMESH_SDK__AUTO_DATA_PRODUCT_ID_IN_DATA_CONTRACT` | `true` | Automatically assign data product IDs to new data contracts |
| `filesystem_persistency` | `DMESH_SDK__FILESYSTEM_PERSISTENCY` | `true` | Enable filesystem persistency instead of PostgreSQL |
| `data_products_filesystem_root` | `DMESH_SDK__DATA_PRODUCTS_FILESYSTEM_ROOT` | `"tmp/data_products_filesystem_root"` | Root directory path for filesystem persistency |
| `data_products_filesystem_extra_path` | `DMESH_SDK__DATA_PRODUCTS_FILESYSTEM_EXTRA_PATH` | `null` | Intermediate path appended between root and data product spec files |
| `custom_validation_data_product_schema` | `DMESH_SDK__CUSTOM_VALIDATION_DATA_PRODUCT_SCHEMA` | `"examples/custom-validation/schemas/custom-odps-json-schema-v1.0.0.json"` | JSON schema used for data product validation |
| `custom_validation_properties_path` | `DMESH_SDK__CUSTOM_VALIDATION_PROPERTIES_PATH` | `"examples/custom-validation/schemas/custom-properties"` | Path to the custom properties schema definitions |
---

### VSCode Setup

The project includes VSCode configuration (`.vscode/settings.json`) that automatically detects uv's virtual environment:

- **Linux/macOS**: Uses `.venv/bin/python`
- **Windows**: VSCode auto-detects `.venv\Scripts\python.exe`

**For Windows users**: If VSCode doesn't automatically detect the correct interpreter, update `.vscode/settings.json`:
```json
"python.defaultInterpreterPath": "${workspaceFolder}/.venv/Scripts/python.exe",
"python.testing.pytestPath": "${workspaceFolder}/.venv/Scripts/pytest.exe"
```

VSCode will automatically discover and run tests from the Testing panel once the workspace is opened.