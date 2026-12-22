import logging
from typing import Optional, Protocol

from dmesh.sdk.persistency.memory import (
    AsyncInMemoryDataContractRepository,
    AsyncInMemoryDataProductRepository,
)
from dmesh.sdk.ports.repository import DataContractRepository, DataProductRepository

logger = logging.getLogger(__name__)


class RepositoryFactoryProtocol(Protocol):
    def get_data_product_repository(self) -> DataProductRepository: ...
    def get_data_contract_repository(self) -> DataContractRepository: ...


class InMemoryRepositoryFactory:
    def __init__(self):
        self._dp_repo = AsyncInMemoryDataProductRepository()
        self._dc_repo = AsyncInMemoryDataContractRepository()

    def get_data_product_repository(self) -> DataProductRepository:
        return self._dp_repo

    def get_data_contract_repository(self) -> DataContractRepository:
        return self._dc_repo


class FilesystemRepositoryFactory:
    def __init__(self, root_dir: str, extra_path: Optional[str] = None):
        from dmesh.sdk.persistency.filesystem import (
            AsyncFilesystemDataContractRepository,
            AsyncFilesystemDataProductRepository,
        )

        self._dp_repo = AsyncFilesystemDataProductRepository(root_dir, extra_path)
        self._dc_repo = AsyncFilesystemDataContractRepository(root_dir, extra_path)

    def get_data_product_repository(self) -> DataProductRepository:
        return self._dp_repo

    def get_data_contract_repository(self) -> DataContractRepository:
        return self._dc_repo


class PostgresRepositoryFactory:
    def __init__(self, pool, schema_name: str = "dmesh"):
        from dmesh.sdk.persistency.postgres import (
            PostgresDataContractRepository,
            PostgresDataProductRepository,
        )

        self.pool = pool
        self.schema_name = schema_name
        self._dp_repo = PostgresDataProductRepository(
            self.pool, schema_name=schema_name
        )
        self._dc_repo = PostgresDataContractRepository(
            self.pool, schema_name=schema_name
        )

    @property
    def is_open(self) -> bool:
        # Psycopg pool doesn't have a simple 'is_open' but we can check if it's not closed
        # and has been initialized.
        return (
            hasattr(self, "pool")
            and self.pool
            and not getattr(self.pool, "_closed", True)
        )

    async def open(self):
        from dmesh.sdk.persistency.postgres import PostgresSchema

        try:
            await self.pool.open()
            async with self.pool.connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        PostgresSchema.create_tables_sql(self.schema_name)
                    )
        except Exception:
            raise

    async def close(self):
        await self.pool.close()

    def get_data_product_repository(self) -> DataProductRepository:
        return self._dp_repo

    def get_data_contract_repository(self) -> DataContractRepository:
        return self._dc_repo


class RepositoryFactory:
    def create_from_settings(
        self, settings, db_type: str = "postgres"
    ) -> RepositoryFactoryProtocol:
        """
        Creates a repository factory using a Settings object from dmesh.sdk.config.
        """
        if getattr(settings.sdk, "in_memory_persistency", False):
            logger.info("Using in_memory persistency")
            return InMemoryRepositoryFactory()

        if getattr(settings.sdk, "filesystem_persistency", False):
            logger.info("Using filesystem persistency")
            root_dir = (
                getattr(settings.sdk, "data_products_filesystem_root", None)
                or "tmp/data_products_filesystem_root"
            )
            extra_path = getattr(
                settings.sdk, "data_products_filesystem_extra_path", None
            )
            return FilesystemRepositoryFactory(root_dir, extra_path)

        if getattr(settings.sdk, "rest_persistency_proxy", False):
            from dmesh.sdk.persistency.rest import HttpRepositoryFactory

            logger.info("Using rest persistency")
            base_path = getattr(settings.api, "base_path", "dmesh").strip("/")
            api_url = getattr(
                settings.sdk, "rest_persistency_proxy_url", "http://localhost:8000"
            ).rstrip("/")
            use_m2m = getattr(
                settings.sdk, "rest_persistency_proxy_uses_databricks_m2m", False
            )
            ssl_verify = getattr(
                settings.sdk, "rest_persistency_proxy_ssl_verify", False
            )
            if base_path:
                api_url = f"{api_url}/{base_path}"
            return HttpRepositoryFactory(
                api_url, use_m2m=use_m2m, ssl_verify=ssl_verify
            )

        return self.create(
            db_type=db_type,
            pg_host=settings.db.host,
            pg_port=settings.db.port,
            pg_user=settings.db.user,
            pg_password=settings.db.password,
            pg_db=settings.db.name,
            pg_schema=getattr(settings.db, "schema_name", "dmesh"),
        )

    def create(
        self,
        db_type: str = "postgres",
        pg_host: Optional[str] = None,
        pg_port: Optional[int] = None,
        pg_user: Optional[str] = None,
        pg_password: Optional[str] = None,
        pg_db: Optional[str] = None,
        pg_schema: str = "dmesh",
    ) -> RepositoryFactoryProtocol:
        logger.info(f"Using {db_type} persistency")
        if db_type == "memory":
            return InMemoryRepositoryFactory()
        elif db_type == "filesystem":
            return FilesystemRepositoryFactory("tmp/data_products_filesystem_root")
        elif db_type == "postgres":
            if not all([pg_host, pg_user, pg_password, pg_db]):
                raise ValueError("Postgres connection parameters required")
            import psycopg_pool
            from dmesh.sdk.persistency.postgres import validate_schema_name

            validate_schema_name(pg_schema)
            conn_str = (
                f"host={pg_host} port={pg_port or 5432} user={pg_user} "
                f"password={pg_password} dbname={pg_db} "
                f"connect_timeout=10 options=-csearch_path={pg_schema},public"
            )
            pool = psycopg_pool.AsyncConnectionPool(
                conninfo=conn_str, min_size=1, max_size=20, open=False
            )
            return PostgresRepositoryFactory(pool, schema_name=pg_schema)
        else:
            raise ValueError(f"Unsupported db_type: {db_type}")
