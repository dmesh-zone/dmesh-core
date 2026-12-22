import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from dmesh.sdk.models import DataContract, DataProduct
from dmesh.sdk.ports.repository import DataContractRepository, DataProductRepository
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)


class DMeshJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (UUID, datetime)):
            return str(obj)
        return super().default(obj)


def validate_schema_name(schema_name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema_name):
        raise ValueError(f"Invalid PostgreSQL schema name: {schema_name!r}")
    return schema_name


class PostgresSchema:
    # Load schema definition dynamically from unified SQL resource file
    CREATE_TABLES = (Path(__file__).parent / "init.sql").read_text(encoding="utf-8")

    @classmethod
    def create_tables_sql(cls, schema_name: str = "dmesh") -> str:
        validate_schema_name(schema_name)
        if schema_name == "dmesh":
            return cls.CREATE_TABLES
        sql = re.sub(
            r"ALTER ROLE CURRENT_USER SET search_path[^;]*;\s*",
            "",
            cls.CREATE_TABLES,
        )
        return re.sub(r"\bdmesh\b", schema_name, sql)


# --- SQL Queries ---
class DPQueries:
    GET = "SELECT id, specification, created_at, updated_at FROM {schema}.data_products WHERE id = %s"
    SAVE = """
        INSERT INTO {schema}.data_products (id, specification)
        VALUES (%s, %s)
        ON CONFLICT (id) DO UPDATE SET
            specification = EXCLUDED.specification,
            updated_at = NOW()
        RETURNING created_at, updated_at
    """
    LIST_BASE = (
        "SELECT id, specification, created_at, updated_at FROM {schema}.data_products"
    )
    DELETE = "DELETE FROM {schema}.data_products WHERE id = %s RETURNING id"


class DCQueries:
    GET = "SELECT id, data_product_id, specification, created_at, updated_at FROM {schema}.data_contracts WHERE id = %s"
    SAVE = """
        INSERT INTO {schema}.data_contracts (id, data_product_id, specification)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            specification = EXCLUDED.specification,
            updated_at = NOW()
        RETURNING created_at, updated_at
    """
    LIST_BASE = "SELECT id, data_product_id, specification, created_at, updated_at FROM {schema}.data_contracts"
    DELETE = "DELETE FROM {schema}.data_contracts WHERE id = %s RETURNING id"


# --- Mapping Mixins ---
class DPMapping:
    def _row_to_dp(self, row: dict) -> DataProduct:
        return DataProduct(
            id=row["id"],
            specification=row["specification"],
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )


class DCMapping:
    def _row_to_dc(self, row: dict) -> DataContract:
        return DataContract(
            id=row["id"],
            data_product_id=row["data_product_id"],
            specification=row["specification"],
            created_at=row.get("created_at"),
            updated_at=row.get("updated_at"),
        )


# --- ASYNC Granular Repositories ---
class PostgresDataProductRepository(DataProductRepository, DPMapping):
    def __init__(self, pool, schema_name: str = "dmesh"):
        self.pool = pool
        self.schema_name = validate_schema_name(schema_name)

    async def get(self, id: UUID) -> Optional[DataProduct]:
        logger.debug(f"get dp {id}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(DPQueries.GET.format(schema=self.schema_name), (id,))
                row = await cur.fetchone()
                return self._row_to_dp(row) if row else None

    async def save(self, product: DataProduct) -> None:
        logger.debug(f"save dp {product.id}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    DPQueries.SAVE.format(schema=self.schema_name),
                    (
                        product.id,
                        json.dumps(product.specification, cls=DMeshJSONEncoder),
                    ),
                )
                row = await cur.fetchone()
                if row:
                    product.created_at = row["created_at"]
                    product.updated_at = row["updated_at"]

    async def list(
        self, domain: Optional[str] = None, name: Optional[str] = None
    ) -> List[DataProduct]:
        logger.debug(f"list dp domain={domain} name={name}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                filters, params = [], []
                if domain:
                    filters.append("dp_domain = %s")
                    params.append(domain)
                if name:
                    filters.append("dp_name = %s")
                    params.append(name)
                where = f"WHERE {' AND '.join(filters)}" if filters else ""
                await cur.execute(
                    f"{DPQueries.LIST_BASE.format(schema=self.schema_name)} {where}",
                    params,
                )
                rows = await cur.fetchall()
                return [self._row_to_dp(row) for row in rows]

    async def delete(self, id: UUID) -> bool:
        logger.debug(f"delete dp {id}")
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    DPQueries.DELETE.format(schema=self.schema_name), (id,)
                )
                row = await cur.fetchone()
                return row is not None

    async def truncate(self) -> None:
        logger.debug("truncate dp")
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(f"TRUNCATE {self.schema_name}.data_products CASCADE")


class PostgresDataContractRepository(DataContractRepository, DCMapping):
    def __init__(self, pool, schema_name: str = "dmesh"):
        self.pool = pool
        self.schema_name = validate_schema_name(schema_name)

    async def get(self, id: UUID) -> Optional[DataContract]:
        logger.debug(f"get dc {id}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(DCQueries.GET.format(schema=self.schema_name), (id,))
                row = await cur.fetchone()
                return self._row_to_dc(row) if row else None

    async def save(self, contract: DataContract) -> None:
        logger.debug(f"save dc {contract.id}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    DCQueries.SAVE.format(schema=self.schema_name),
                    (
                        contract.id,
                        contract.data_product_id,
                        json.dumps(contract.specification, cls=DMeshJSONEncoder),
                    ),
                )
                row = await cur.fetchone()
                if row:
                    contract.created_at = row["created_at"]
                    contract.updated_at = row["updated_at"]

    async def list(self, dp_id: Optional[UUID] = None) -> List[DataContract]:
        logger.debug(f"list dc dp_id={dp_id}")
        async with self.pool.connection() as conn:
            async with conn.cursor(row_factory=dict_row) as cur:
                query, params = DCQueries.LIST_BASE.format(schema=self.schema_name), []
                if dp_id:
                    query += " WHERE data_product_id = %s"
                    params.append(dp_id)
                await cur.execute(query, params)
                rows = await cur.fetchall()
                return [self._row_to_dc(row) for row in rows]

    async def delete(self, id: UUID) -> bool:
        logger.debug(f"delete {id}")
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    DCQueries.DELETE.format(schema=self.schema_name), (id,)
                )
                row = await cur.fetchone()
                return row is not None

    async def truncate(self) -> None:
        logger.debug("truncate dc")
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(f"TRUNCATE {self.schema_name}.data_contracts CASCADE")
