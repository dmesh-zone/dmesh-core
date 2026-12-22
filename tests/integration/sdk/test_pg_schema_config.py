"""Integration test for custom PostgreSQL schema_name configuration."""

import psycopg
import pytest
from dmesh.sdk import AsyncSDK
from dmesh.sdk.config import DatabaseSettings, SdkSettings, Settings
from dmesh.sdk.persistency.factory import RepositoryFactory


@pytest.mark.asyncio
async def test_custom_postgres_schema_name(postgres_container):
    custom_schema = "custom_dmesh_test"
    settings = Settings(
        db=DatabaseSettings(
            host=postgres_container.get_container_host_ip(),
            port=int(postgres_container.get_exposed_port(5432)),
            user=postgres_container.username,
            password=postgres_container.password,
            name=postgres_container.dbname,
            schema_name=custom_schema,
        ),
        sdk=SdkSettings(in_memory_persistency=False, filesystem_persistency=False),
    )
    direct_conn_str = (
        f"host={settings.db.host} port={settings.db.port} "
        f"user={settings.db.user} password={settings.db.password} "
        f"dbname={settings.db.name}"
    )

    factory = RepositoryFactory().create_from_settings(settings, db_type="postgres")
    try:
        async with AsyncSDK(factory, settings=settings) as sdk:
            dp = await sdk.put_data_product({"domain": "finance", "name": "ledger"})
            assert isinstance(dp, dict)
            fetched_dp = await sdk.get_data_product(dp["id"])
            assert isinstance(fetched_dp, dict)
            assert fetched_dp["id"] == dp["id"]
            dps = await sdk.list_data_products()
            assert len(dps) == 1

            dc = await sdk.put_data_contract(
                {"version": "v1", "schema": [{"name": "items", "properties": []}]},
                dp_id=dp["id"],
            )
            assert isinstance(dc, dict)
            fetched_dc = await sdk.get_data_contract(dc["id"])
            assert isinstance(fetched_dc, dict)
            assert fetched_dc["id"] == dc["id"]
            dcs = await sdk.list_data_contracts()
            assert len(dcs) == 1

        async with await psycopg.AsyncConnection.connect(direct_conn_str) as conn:
            cur = await conn.execute(
                f"SELECT count(*) FROM {custom_schema}.data_products"
            )
            assert (await cur.fetchone())[0] == 1
            cur = await conn.execute(
                f"SELECT count(*) FROM {custom_schema}.data_contracts"
            )
            assert (await cur.fetchone())[0] == 1
            cur = await conn.execute("SELECT count(*) FROM dmesh.data_products")
            assert (await cur.fetchone())[0] == 0
            cur = await conn.execute("SELECT count(*) FROM dmesh.data_contracts")
            assert (await cur.fetchone())[0] == 0
    finally:
        async with await psycopg.AsyncConnection.connect(direct_conn_str) as conn:
            await conn.execute(f"DROP SCHEMA IF EXISTS {custom_schema} CASCADE")
            await conn.commit()


def test_invalid_postgres_schema_name_rejected():
    with pytest.raises(ValueError, match="Invalid PostgreSQL schema name"):
        RepositoryFactory().create(
            db_type="postgres",
            pg_host="localhost",
            pg_user="u",
            pg_password="p",
            pg_db="db",
            pg_schema="bad; DROP TABLE x",
        )
