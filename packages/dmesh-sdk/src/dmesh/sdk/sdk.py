from __future__ import annotations

import copy
from typing import Any, List, Optional, Union
from uuid import UUID

import jsonschema.exceptions
from dmesh.sdk.core.enricher import enrich_dc_spec, enrich_dp_spec
from dmesh.sdk.core.id_generator import IDGenerator, get_generator
from dmesh.sdk.core.validator import validate_spec
from dmesh.sdk.models import (
    DataContract,
    DataContractValidationError,
    DataProduct,
    DataProductValidationError,
    DataProductValidity,
)


class _RepoWrapper:
    """Internal helper to satisfy factory-based init from individual repos."""

    def __init__(self, dp_repo=None, dc_repo=None):
        self._dp = dp_repo
        self._dc = dc_repo

    def get_data_product_repository(self):
        return self._dp

    def get_data_contract_repository(self):
        return self._dc


class AsyncSDK:
    """Asynchronous SDK for Data Mesh operations."""

    def __init__(
        self,
        factory: Any,
        settings: Optional[Any] = None,
        id_generator: Optional[IDGenerator] = None,
    ):
        self.factory = factory
        self.settings = settings
        self.dp_repo = factory.get_data_product_repository()
        self.dc_repo = factory.get_data_contract_repository()
        self.id_generator = id_generator or get_generator()

        # Initialize configuration options
        self.single_data_contract_per_product = True
        self.dua_start_date_default = "2026-01-01"
        self.dua_purpose_default = "Unknown purpose"
        self.data_product_status_default = "active"
        self.data_contract_status_default = "active"
        self.expand_port_adapters = True
        self.enrich_output_ports = True
        self.auto_data_source_dp_creation_upon_source_aligned_dp_creation = True
        self.auto_data_product_id_in_data_contract = True
        if settings:
            sdk_settings = getattr(settings, "sdk", settings)
            self.single_data_contract_per_product = getattr(
                sdk_settings,
                "single_data_contract_per_product",
                self.single_data_contract_per_product,
            )
            self.dua_start_date_default = getattr(
                sdk_settings, "dua_start_date_default", self.dua_start_date_default
            )
            self.dua_purpose_default = getattr(
                sdk_settings, "dua_purpose_default", self.dua_purpose_default
            )
            self.data_product_status_default = getattr(
                sdk_settings,
                "data_product_status_default",
                self.data_product_status_default,
            )
            self.data_contract_status_default = getattr(
                sdk_settings,
                "data_contract_status_default",
                self.data_contract_status_default,
            )
            self.expand_port_adapters = getattr(
                sdk_settings, "expand_port_adapters", self.expand_port_adapters
            )
            self.enrich_output_ports = getattr(
                sdk_settings, "enrich_output_ports", self.enrich_output_ports
            )
            self.auto_data_source_dp_creation_upon_source_aligned_dp_creation = getattr(
                sdk_settings,
                "auto_data_source_dp_creation_upon_source_aligned_dp_creation",
                self.auto_data_source_dp_creation_upon_source_aligned_dp_creation,
            )
            self.auto_data_product_id_in_data_contract = getattr(
                sdk_settings,
                "auto_data_product_id_in_data_contract",
                self.auto_data_product_id_in_data_contract,
            )

    async def __aenter__(self):
        if hasattr(self.factory, "open") and callable(getattr(self.factory, "open")):
            await self.factory.open()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if hasattr(self.factory, "close") and callable(getattr(self.factory, "close")):
            await self.factory.close()

    def _prepare_dp_spec(
        self,
        spec: dict[str, Any],
        dp_id: Optional[Union[str, UUID]] = None,
        validate: bool = True,
        enrich: bool = True,
    ) -> dict[str, Any]:
        """Enrich and validate data product specification."""
        try:
            merged_spec = copy.deepcopy(spec)

            if enrich:
                # 1. Expand port adapters if present
                self._expand_port_adapters(merged_spec)

                # 2. Basic enrichment (defaults, ID)
                enriched = enrich_dp_spec(
                    merged_spec,
                    id_generator=self.id_generator,
                    status_default=self.data_product_status_default,
                )

                # 3. Enrich output ports (contractId, etc.)
                self._enrich_output_ports(enriched)
                if dp_id:
                    enriched["id"] = str(dp_id)
            else:
                enriched = merged_spec
                # DO NOT inject ID if enrich is False.

            if validate:
                validate_spec(enriched)
            return enriched
        except jsonschema.exceptions.ValidationError as e:
            raise DataProductValidationError(
                f"Invalid Data Product specification: {e.message}"
            ) from e

    def _expand_port_adapters(self, spec: dict[str, Any]) -> None:
        """Expand output ports based on portAdapters custom property on ports."""
        if not self.expand_port_adapters:
            return

        if "outputPorts" not in spec or not isinstance(spec["outputPorts"], list):
            return

        expanded_ports = []
        for port in spec["outputPorts"]:
            if not isinstance(port, dict):
                expanded_ports.append(port)
                continue

            adapters = None
            custom_props = port.get("customProperties", [])
            for prop in custom_props:
                if prop.get("property") == "portAdapters":
                    adapters = prop.get("value")
                    break

            if adapters and isinstance(adapters, list):
                # Remove portAdapters from the original port as well
                port["customProperties"] = [
                    p for p in custom_props if p.get("property") != "portAdapters"
                ]
                expanded_ports.append(port)

                for adapter in adapters:
                    new_port = copy.deepcopy(port)
                    original_name = port.get("name", "unknown")
                    new_port["name"] = f"{original_name}_{adapter}"

                    # Add adaptedFrom to customProperties instead of top-level
                    if "customProperties" not in new_port:
                        new_port["customProperties"] = []

                    # Remove portAdapters (already removed in original, but good to be sure)
                    new_port["customProperties"] = [
                        p
                        for p in new_port["customProperties"]
                        if p.get("property") != "portAdapters"
                    ]
                    new_port["customProperties"].append(
                        {"property": "adaptedFrom", "value": original_name}
                    )

                    expanded_ports.append(new_port)
            else:
                expanded_ports.append(port)

        spec["outputPorts"] = expanded_ports

    def _enrich_output_ports(self, spec: dict[str, Any]) -> None:
        """Populate missing fields in output ports."""
        if not self.enrich_output_ports:
            return

        if "outputPorts" not in spec or not isinstance(spec["outputPorts"], list):
            return

        # Predict contract ID
        shared_dc_id = None
        for port in spec["outputPorts"]:
            if not isinstance(port, dict):
                continue

            # Default version to "v1" if missing
            if "version" not in port:
                port["version"] = "v1"

            # contractId enrichment
            if "contractId" not in port:
                port_name = port.get("name", "")
                port_version = port["version"]
                dc_name = f"{port_name}_{port_version}" if port_name else ""
                id_spec = {
                    **({"name": dc_name} if dc_name else {}),
                    "customProperties": [
                        {"property": "dataProductId", "value": spec.get("id")}
                    ],
                    "_dc_index": 0,
                }
                predicted = str(self.id_generator.make_dc_id(id_spec))
                if self.single_data_contract_per_product:
                    if shared_dc_id is None:
                        shared_dc_id = predicted
                    port["contractId"] = shared_dc_id
                else:
                    port["contractId"] = predicted

    def _prepare_dc_spec(
        self,
        spec: dict[str, Any],
        dc_id: Union[str, UUID],
        dp_spec: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Enrich and validate data contract specification."""
        try:
            enriched_dc = enrich_dc_spec(
                {**spec, "id": str(dc_id)},
                dp_spec=dp_spec,
                status_default=self.data_contract_status_default,
            )

            if self.single_data_contract_per_product and not enriched_dc.get("name"):
                schema = enriched_dc.get("schema")
                version = enriched_dc.get("version")
                if (
                    isinstance(schema, list)
                    and len(schema) >= 1
                    and isinstance(schema[0], dict)
                    and schema[0].get("name")
                    and version
                ):
                    enriched_dc["name"] = f"{schema[0]['name']}_{version}"

            if (
                self.auto_data_product_id_in_data_contract
                and dp_spec
                and "id" in dp_spec
            ):
                if "customProperties" not in enriched_dc:
                    enriched_dc["customProperties"] = []

                # Check if it already exists to avoid duplicates
                has_prop = any(
                    p.get("property") == "dataProductId"
                    for p in enriched_dc["customProperties"]
                )
                if not has_prop:
                    enriched_dc["customProperties"].append(
                        {"property": "dataProductId", "value": dp_spec["id"]}
                    )

            validate_spec(enriched_dc)
            return enriched_dc
        except jsonschema.exceptions.ValidationError as e:
            raise DataContractValidationError(
                f"Invalid Data Contract specification: {e.message}"
            ) from e

    def _apply_patch(self, current_spec: dict, patch_spec: dict) -> dict:
        """Apply patch to specification, merging customProperties."""
        updated = current_spec.copy()
        for key, value in patch_spec.items():
            if key == "customProperties" and key in updated:
                updated[key] = updated[key] + value
            else:
                updated[key] = value
        return updated

    async def _create_data_product(
        self, enriched_spec: dict[str, Any], include_metadata: bool = False
    ) -> Union[dict, DataProduct]:
        dp_id_str = enriched_spec.get("id")
        if not dp_id_str:
            dp_id_str = str(self.id_generator.make_dp_id(enriched_spec))
        dp = DataProduct(id=UUID(dp_id_str), specification=enriched_spec)
        await self.dp_repo.save(dp)
        return (
            dp
            if include_metadata
            else dp.specification if isinstance(dp, DataProduct) else dp
        )

    async def get_data_product(
        self, id: Union[str, UUID], include_metadata: bool = False
    ) -> Optional[Union[dict, DataProduct]]:
        if isinstance(id, str):
            id = UUID(id)
        try:
            dp = await self.dp_repo.get(id)
            if dp:
                return (
                    dp
                    if include_metadata
                    else dp.specification if isinstance(dp, DataProduct) else dp
                )
            return None
        except (ValueError, AttributeError):
            return None

    async def list_data_products(
        self,
        domain: Optional[str] = None,
        name: Optional[str] = None,
        include_metadata: bool = False,
    ) -> List[Union[dict, DataProduct]]:
        results = await self.dp_repo.list(domain=domain, name=name)
        if include_metadata:
            return results
        return [
            dp.specification if isinstance(dp, DataProduct) else dp for dp in results
        ]

    async def validate_data_products(
        self, domain: Optional[str] = None, name: Optional[str] = None
    ) -> List["DataProductValidity"]:
        if hasattr(self.dp_repo, "validate"):
            return await self.dp_repo.validate(domain=domain, name=name)

        from dmesh.sdk.config import get_settings
        from dmesh.sdk.custom_validator.validator import Validator
        from dmesh.sdk.models.core import DataProduct, DataProductValidity
        from jsonschema.exceptions import ValidationError

        dps = await self.list_data_products(
            domain=domain, name=name, include_metadata=True
        )

        settings = self.settings or get_settings()

        schema_path = (
            getattr(settings.sdk, "custom_validation_data_product_schema", None)
            if settings and hasattr(settings, "sdk")
            else None
        )
        custom_props_dir = (
            getattr(settings.sdk, "custom_validation_properties_path", None)
            if settings and hasattr(settings, "sdk")
            else None
        )

        kwargs = {}
        if schema_path:
            kwargs["schema_path"] = schema_path
        if custom_props_dir:
            kwargs["custom_properties_dir"] = custom_props_dir

        validator = Validator(**kwargs)

        results = []
        for dp in dps:
            # Type guard for pyright
            if not isinstance(dp, DataProduct):
                continue

            dp_name = dp.name
            dp_domain = dp.domain
            try:
                validator.validate_data(dp.specification)
                results.append(
                    DataProductValidity(
                        id=dp.id, name=dp_name, domain=dp_domain, valid=True, error=None
                    )
                )
            except ValidationError as e:
                path_list = list(e.absolute_path)
                is_custom_property = False
                msg = None

                if "customProperties" in path_list:
                    idx = path_list.index("customProperties")
                    if len(path_list) > idx + 1 and isinstance(path_list[idx + 1], int):
                        curr: Any = dp.specification
                        try:
                            for p in path_list[: idx + 2]:
                                curr = curr[p]
                            property_name = curr.get("property", "unknown")

                            path_list[idx + 1] = property_name
                            json_path = " -> ".join(str(p) for p in path_list)

                            if e.validator == "enum":
                                field_name = path_list[-1]
                                invalid_val = e.instance
                                if isinstance(e.validator_value, (list, tuple)):
                                    supported_vals = ", ".join(
                                        str(v) for v in e.validator_value
                                    )
                                else:
                                    supported_vals = str(e.validator_value)
                                msg = (
                                    f"ERROR: Specification for data product {dp_name} "
                                    f"customProperty {property_name} {field_name} has an invalid "
                                    f"value ({invalid_val}) supported values are ({supported_vals}). "
                                    f"Please correct: {json_path}"
                                )
                                is_custom_property = True
                            else:
                                msg = (
                                    f"ERROR: Specification for data product {dp_name} "
                                    f"customProperty {property_name} error: {e.message}. "
                                    f"Please correct: {json_path}"
                                )
                                is_custom_property = True
                        except Exception:
                            pass

                if not is_custom_property or not msg:
                    # Truncate the instance representation if it's too long
                    if (
                        len(e.message) > 200
                        and "is not valid under any of the given schemas" in e.message
                    ):
                        err_msg = "Object is not valid under any of the given schemas"
                    else:
                        err_msg = e.message
                    msg = f"Message: {err_msg} Path: {' -> '.join(str(p) for p in e.absolute_path)}"
                    if getattr(e, "context", None):
                        context_msgs = "\n      ".join(
                            f"- {sub_e.message} (Path: {' -> '.join(str(p) for p in sub_e.absolute_path)})"
                            for sub_e in e.context
                        )
                        msg += f"\n   Underlying errors:\n      {context_msgs}"

                results.append(
                    DataProductValidity(
                        id=dp.id, name=dp_name, domain=dp_domain, valid=False, error=msg
                    )
                )
            except Exception as e:
                results.append(
                    DataProductValidity(
                        id=dp.id,
                        name=dp_name,
                        domain=dp_domain,
                        valid=False,
                        error=str(e),
                    )
                )

        return results

    async def _update_data_product(
        self,
        id: Union[str, UUID],
        enriched_spec: dict[str, Any],
        include_metadata: bool = False,
    ) -> Union[dict, DataProduct]:
        if isinstance(id, str):
            id = UUID(id)
        dp = DataProduct(id=id, specification=enriched_spec)
        await self.dp_repo.save(dp)
        return (
            dp
            if include_metadata
            else dp.specification if isinstance(dp, DataProduct) else dp
        )

    async def delete_data_product(self, id: Union[str, UUID]) -> bool:
        if isinstance(id, str):
            id = UUID(id)
        try:
            return await self.dp_repo.delete(id)
        except ValueError:
            return False

    async def enrich_data_product_spec(
        self, spec: dict[str, Any], validate: bool = False
    ) -> dict[str, Any]:
        """Enrich data product spec with defaults and ID. Does not save to repo."""
        return self._prepare_dp_spec(spec, validate=validate)

    async def enrich_data_contract_spec(
        self, spec: dict[str, Any], dp_id: Optional[Union[str, UUID]] = None
    ) -> dict[str, Any]:
        """Enrich data contract spec with defaults and ID. Does not save to repo."""
        return await self.enrich_data_contract(spec, dp_id=dp_id)

    async def enrich_data_contract(
        self,
        spec: Optional[dict[str, Any]] = None,
        dp_id: Optional[Union[str, UUID]] = None,
        dp_spec: Optional[dict] = None,
    ) -> dict[str, Any]:
        if dp_id and isinstance(dp_id, str):
            dp_id = UUID(dp_id)
        """Enrich a Data Contract specification. Does NOT save to repo."""
        merged_spec = copy.deepcopy(spec) if spec else {}

        # 1. Resolve parent DP context
        if not dp_spec and dp_id:
            dp = await self.get_data_product(dp_id, include_metadata=True)
            if not dp:
                raise ValueError(f"Parent Data Product {dp_id} not found")
            dp_spec = (
                dp.specification
                if isinstance(dp, DataProduct)
                else dp if isinstance(dp, DataProduct) else dp.get("specification", dp)
            )

        # 2. Determine ID (must know index)
        # We need to know if we are in single mode or not
        if self.single_data_contract_per_product:
            dc_index = 0
        else:
            # Determine existing count for this DP
            target_dp_id = dp_id or (dp_spec.get("id") if dp_spec else None)
            if target_dp_id:
                existing_dcs = await self.dc_repo.list(dp_id=target_dp_id)
                dc_index = len(existing_dcs)
            else:
                dc_index = 0

        # Preserve existing customProperties while appending dataProductId
        existing_cp = merged_spec.get("customProperties", [])
        if dp_spec:
            dp_id = dp_spec.get("id", "")
            if not any(p.get("property") == "dataProductId" for p in existing_cp):
                existing_cp = existing_cp + [
                    {"property": "dataProductId", "value": dp_id}
                ]

        id_spec = {
            **merged_spec,
            "customProperties": existing_cp,
            "_dc_index": dc_index,
        }
        dc_id = self.id_generator.make_dc_id(id_spec)

        return self._prepare_dc_spec(merged_spec, dc_id, dp_spec=dp_spec)

    async def put_data_product(
        self,
        spec: dict[str, Any],
        domain: Optional[str] = None,
        name: Optional[str] = None,
        include_metadata: bool = False,
        enrich: bool = True,
        validate: bool = True,
    ) -> Union[dict, DataProduct]:
        merged_spec = {**spec}
        if domain:
            merged_spec["domain"] = domain
        if name:
            merged_spec["name"] = name

        enriched = self._prepare_dp_spec(merged_spec, validate=validate, enrich=enrich)

        dp_id_str = enriched.get("id")
        if not dp_id_str:
            dp_id_str = str(self.id_generator.make_dp_id(merged_spec))
        dp_id = UUID(dp_id_str)

        existing = await self.get_data_product(dp_id, include_metadata=True)
        if existing:
            if (
                existing.specification
                if isinstance(existing, DataProduct)
                else existing
            ) == enriched:
                res = (
                    existing
                    if include_metadata
                    else (
                        existing.specification
                        if isinstance(existing, DataProduct)
                        else existing
                    )
                )
            else:
                res = await self._update_data_product(
                    dp_id, enriched, include_metadata=include_metadata
                )
        else:
            res = await self._create_data_product(
                enriched, include_metadata=include_metadata
            )

        # Handle auto-creation logic
        await self._auto_create_data_source_dp(
            res.specification if isinstance(res, DataProduct) else res
        )

        return res

    async def _auto_create_data_source_dp(self, dp_spec: dict[str, Any]) -> None:
        """Auto-creates a data source DP if the current DP is sourceAligned."""
        if not self.auto_data_source_dp_creation_upon_source_aligned_dp_creation:
            return

        dp_type = dp_spec.get("type")
        if dp_type != "sourceAligned":
            return

        suppressed = self.get_custom_property_value(
            dp_spec, "dataSourceSupressed"
        ) or self.get_custom_property_value(dp_spec, "dataSourceSuppressed")
        if suppressed in ("true", True) or (
            isinstance(suppressed, str) and suppressed.lower() == "true"
        ):
            return

        # Create Data Source DP
        source_dp_name = dp_spec["name"] + "_data_source"
        custom_properties = [
            {
                "property": "dataUsageAgreements",
                "value": [
                    {
                        "info": {"active": True, "purpose": "Data Source replication"},
                        "consumer": {"dataProductId": dp_spec["id"]},
                    }
                ],
            }
        ]

        tech = self.get_custom_property_value(dp_spec, "dataSourceTechnology")
        if tech:
            custom_properties.append({"property": "technology", "value": tech})
        business_name = self.get_custom_property_value(
            dp_spec, "dataProductBusinessName"
        )
        if business_name:
            custom_properties.append(
                {
                    "property": "dataProductBusinessName",
                    "value": business_name + " data source",
                }
            )

        source_dp_spec = {
            "domain": dp_spec["domain"],
            "name": source_dp_name,
            "type": "dataSource",
            "customProperties": custom_properties,
        }
        await self.put_data_product(source_dp_spec)

    async def patch_data_product(
        self,
        spec: dict[str, Any],
        id: Optional[Union[str, UUID]] = None,
        include_metadata: bool = False,
        enrich: bool = True,
        validate: bool = True,
    ) -> Union[dict, DataProduct]:
        id_val = id or spec.get("id")
        if id_val and isinstance(id_val, str):
            id_val = UUID(id_val)

        if not id_val:
            # Try to derive ID if domain/name are provided in spec
            if spec.get("domain") and spec.get("name"):
                id_val = self.id_generator.make_dp_id(spec)
            else:
                raise ValueError("id must be provided or present in spec for patch")

        existing = await self.get_data_product(id_val, include_metadata=True)
        if not existing:
            raise ValueError(f"Data product {id_val} not found")

        updated_spec = self._apply_patch(
            existing.specification if isinstance(existing, DataProduct) else existing,
            spec,
        )
        # We use put_data_product to ensure full enrichment/validation of the patched spec
        return await self.put_data_product(
            updated_spec,
            include_metadata=include_metadata,
            enrich=enrich,
            validate=validate,
        )

    async def _create_data_contract(
        self,
        dp_id: Union[str, UUID],
        spec: dict[str, Any],
        include_metadata: bool = False,
    ) -> Union[dict, DataContract]:
        if isinstance(dp_id, str):
            dp_id = UUID(dp_id)
        dp = await self.get_data_product(dp_id, include_metadata=True)
        if not dp:
            raise ValueError(f"Parent Data Product {dp_id} not found")

        if self.single_data_contract_per_product:
            dc_index = 0
        else:
            existing_dcs = await self.dc_repo.list(dp_id=dp_id)
            dc_index = len(existing_dcs)

        # Generate ID based on spec (including parent context)
        dp_id = dp.id if isinstance(dp, DataProduct) else dp.get("id", "")

        existing_cp = spec.get("customProperties", [])
        if not any(p.get("property") == "dataProductId" for p in existing_cp):
            existing_cp = existing_cp + [{"property": "dataProductId", "value": dp_id}]

        dc_name = spec.get("name")
        if not dc_name:
            schema = spec.get("schema")
            version = spec.get("version")
            if (
                isinstance(schema, list)
                and len(schema) >= 1
                and isinstance(schema[0], dict)
                and schema[0].get("name")
                and version
            ):
                dc_name = f"{schema[0]['name']}_{version}"

        id_spec = {
            **spec,
            **({"name": dc_name} if dc_name else {}),
            "customProperties": existing_cp,
            "_dc_index": dc_index,
        }
        dc_id = self.id_generator.make_dc_id(id_spec)

        enriched_dc = self._prepare_dc_spec(
            spec, dc_id, dp_spec=dp.specification if isinstance(dp, DataProduct) else dp
        )
        extracted_dp_id = dp.id if isinstance(dp, DataProduct) else dp.get("id")
        parsed_dp_id = (
            UUID(extracted_dp_id)
            if isinstance(extracted_dp_id, str)
            else extracted_dp_id
        )
        assert parsed_dp_id is not None
        dc = DataContract(
            id=dc_id, data_product_id=parsed_dp_id, specification=enriched_dc
        )
        await self.dc_repo.save(dc)
        return dc if include_metadata else dc.specification

    async def get_data_contract(
        self, id: Union[str, UUID], include_metadata: bool = False
    ) -> Optional[Union[dict, DataContract]]:
        if isinstance(id, str):
            id = UUID(id)
        try:
            dc = await self.dc_repo.get(id)
            if dc:
                return dc if include_metadata else dc.specification
            return None
        except (ValueError, AttributeError):
            return None

    async def list_data_contracts(
        self, dp_id: Optional[Union[str, UUID]] = None, include_metadata: bool = False
    ) -> List[Union[dict, DataContract]]:
        results = await self.dc_repo.list(dp_id=dp_id)
        if include_metadata:
            return results
        return [dc.specification for dc in results]

    async def _update_data_contract(
        self, id: Union[str, UUID], spec: dict[str, Any], include_metadata: bool = False
    ) -> Union[dict, DataContract]:
        if isinstance(id, str):
            id = UUID(id)
        existing = await self.get_data_contract(str(id), include_metadata=True)
        if not existing:
            raise ValueError(f"Data contract {id} not found")

        existing_dp_id = (
            existing.data_product_id
            if isinstance(existing, DataContract)
            else existing.get("data_product_id")
        )
        parsed_existing_dp_id = (
            UUID(existing_dp_id) if isinstance(existing_dp_id, str) else existing_dp_id
        )
        dp = (
            await self.get_data_product(parsed_existing_dp_id, include_metadata=True)
            if parsed_existing_dp_id
            else None
        )
        dp_spec = (
            dp.specification
            if isinstance(dp, DataProduct)
            else (dp.get("specification", dp) if dp else None)
        )

        assert parsed_existing_dp_id is not None
        enriched_dc = self._prepare_dc_spec(spec, id, dp_spec=dp_spec)
        dc = DataContract(
            id=id, data_product_id=parsed_existing_dp_id, specification=enriched_dc
        )
        await self.dc_repo.save(dc)
        return dc if include_metadata else dc.specification

    async def patch_data_contract(
        self,
        spec: dict[str, Any],
        id: Optional[Union[str, UUID]] = None,
        include_metadata: bool = False,
    ) -> Union[dict, DataContract]:
        actual_id = id or spec.get("id")
        if actual_id and isinstance(actual_id, str):
            actual_id = UUID(actual_id)

        if not actual_id:
            raise ValueError("id must be provided or present in spec for patch")

        existing = await self.get_data_contract(actual_id, include_metadata=True)
        if not existing:
            raise ValueError(f"Data contract {actual_id} not found")

        updated_spec = self._apply_patch(
            existing.specification if isinstance(existing, DataContract) else existing,
            spec,
        )
        return await self._update_data_contract(
            actual_id, updated_spec, include_metadata=include_metadata
        )

    async def put_data_contract(
        self,
        spec: dict[str, Any],
        dp_id: Optional[Union[str, UUID]] = None,
        include_metadata: bool = False,
    ) -> Union[dict, DataContract]:
        actual_id = spec.get("id")
        if actual_id and isinstance(actual_id, str):
            actual_id = UUID(actual_id)

        actual_dp_id = dp_id
        if actual_dp_id and isinstance(actual_dp_id, str):
            actual_dp_id = UUID(actual_dp_id)

        # Resolve parent DP if we need it for ID or enrichment
        dp = None
        if actual_dp_id:
            dp = await self.get_data_product(actual_dp_id, include_metadata=True)
            if not dp:
                raise ValueError(f"Parent Data Product {actual_dp_id} not found")

        # If no ID is provided but we are in single mode, we can determine what the ID should be
        if not actual_id and dp and self.single_data_contract_per_product:
            actual_id = self.id_generator.make_dc_id(
                {
                    **spec,
                    "customProperties": [
                        {
                            "property": "dataProductId",
                            "value": (
                                dp.id
                                if isinstance(dp, DataProduct)
                                else dp.get("id", "")
                            ),
                        }
                    ],
                    "_dc_index": 0,
                }
            )

        existing = (
            await self.get_data_contract(actual_id, include_metadata=True)
            if actual_id
            else None
        )

        if existing:
            assert actual_id is not None
            # For enrichment, use the DP associated with the existing contract if parent not provided
            if not dp:
                existing_dp_id = (
                    existing.data_product_id
                    if isinstance(existing, DataContract)
                    else existing.get("data_product_id")
                )
                parsed_existing_dp_id = (
                    UUID(existing_dp_id)
                    if isinstance(existing_dp_id, str)
                    else existing_dp_id
                )
                dp = (
                    await self.get_data_product(
                        parsed_existing_dp_id, include_metadata=True
                    )
                    if parsed_existing_dp_id
                    else None
                )

            # Check for changes
            enriched = self._prepare_dc_spec(
                spec,
                actual_id,
                dp_spec=(
                    dp.specification
                    if isinstance(dp, DataProduct)
                    else dp if dp else None
                ),
            )
            if (
                existing.specification
                if isinstance(existing, DataContract)
                else existing
            ) == enriched:
                return (
                    existing
                    if include_metadata
                    else (
                        existing.specification
                        if isinstance(existing, DataContract)
                        else existing
                    )
                )
            return await self._update_data_contract(
                actual_id, spec, include_metadata=include_metadata
            )
        else:
            if not actual_dp_id:
                raise ValueError("dp_id is required to create a new data contract")
            return await self._create_data_contract(
                actual_dp_id, spec, include_metadata=include_metadata
            )

    async def delete_data_contract(self, id: Union[str, UUID]) -> bool:
        if isinstance(id, str):
            id = UUID(id)
        try:
            return await self.dc_repo.delete(id)
        except ValueError:
            return False

    async def discover(
        self,
        dp_id: Optional[Union[str, UUID]] = None,
        domain: Optional[str] = None,
        name: Optional[str] = None,
        include_metadata: bool = False,
    ) -> List[Union[dict, DataProduct, DataContract]]:
        if dp_id and isinstance(dp_id, str):
            dp_id = UUID(dp_id)
        results = []
        dps = []

        if dp_id:
            dp = await self.dp_repo.get(dp_id)
            if dp:
                dps.append(dp)
        elif domain and name:
            dps = await self.dp_repo.list(domain=domain, name=name)
        elif domain:
            dps = await self.dp_repo.list(domain=domain)
        else:
            dps = await self.dp_repo.list()

        # Keep track of DPs for expansion (id -> domain)
        dp_map = {
            dp.id if isinstance(dp, DataProduct) else dp.get("id"): (
                dp.domain if isinstance(dp, DataProduct) else dp.get("domain", "")
            )
            for dp in dps
        }

        # Collect all contracts and products to check for agreements
        to_check = []  # List of (spec, parent_dp_id, parent_dp_domain)

        for dp in dps:
            results.append(
                dp
                if include_metadata
                else dp.specification if isinstance(dp, DataProduct) else dp
            )
            to_check.append(
                (
                    dp.specification if isinstance(dp, DataProduct) else dp,
                    dp.id if isinstance(dp, DataProduct) else dp.get("id"),
                    dp.domain if isinstance(dp, DataProduct) else dp.get("domain", ""),
                )
            )

            dcs = await self.dc_repo.list(
                dp_id=dp.id if isinstance(dp, DataProduct) else dp.get("id")
            )
            if include_metadata:
                results.extend(dcs)
            else:
                results.extend([dc.specification for dc in dcs])

            for dc in dcs:
                to_check.append(
                    (
                        dc.specification,
                        dp.id if isinstance(dp, DataProduct) else dp.get("id"),
                        (
                            dp.domain
                            if isinstance(dp, DataProduct)
                            else dp.get("domain", "")
                        ),
                    )
                )

        # Expansion logic for Data Usage Agreements
        expanded_duas = []
        for spec, parent_id, parent_domain in to_check:
            custom_props = spec.get("customProperties", [])
            for prop in custom_props:
                if prop.get("property") == "dataUsageAgreements":
                    agreements = prop.get("value", [])
                    for ag in agreements:
                        consumer_id = ag.get("consumer", {}).get("dataProductId")
                        if consumer_id and isinstance(consumer_id, str):
                            consumer_id = UUID(consumer_id)

                        # Resolve consumer domain
                        consumer_domain = dp_map.get(consumer_id)
                        if not consumer_domain and consumer_id:
                            cons_dp = await self.get_data_product(consumer_id)
                            if cons_dp:
                                consumer_domain = (
                                    cons_dp.domain
                                    if isinstance(cons_dp, DataProduct)
                                    else cons_dp.get("domain")
                                )
                                dp_map[consumer_id] = consumer_domain

                        dua = {
                            "dataUsageAgreementSpecification": "0.0.1",
                            "info": {
                                "active": True,
                                "status": "approved",
                                "startDate": self.dua_start_date_default,
                                "purpose": self.dua_purpose_default,
                                **ag.get("info", {}),
                            },
                            "provider": {
                                "teamId": parent_domain,
                                "outputPortId": "*",
                                "dataProductId": str(parent_id),
                            },
                            "consumer": {
                                "teamId": consumer_domain,
                                "dataProductId": str(consumer_id),
                            },
                        }
                        dua["id"] = str(self.id_generator.make_dua_id(dua))
                        expanded_duas.append(dua)

        results.extend(expanded_duas)
        return results

    async def flush(self) -> None:
        if hasattr(self.dp_repo, "flush") and callable(getattr(self.dp_repo, "flush")):
            await self.dp_repo.flush()

    async def clean(self) -> None:
        """Truncate all repositories."""
        await self.dp_repo.truncate()
        await self.dc_repo.truncate()

    @staticmethod
    def get_custom_property_value(
        spec_or_list: Union[dict, List[dict]], property: str
    ) -> Any:
        """Retrieve a value from custom properties.
        Input can be either a full specification dict or a list of custom property objects.
        """
        props = (
            spec_or_list.get("customProperties", [])
            if isinstance(spec_or_list, dict)
            else spec_or_list
        )
        if not isinstance(props, list):
            return None

        for prop in props:
            if prop.get("property") == property:
                return prop.get("value")
        return None

    @staticmethod
    def set_custom_property_value(
        spec_or_list: Union[dict, List[dict]], property: str, value: Any
    ) -> Union[dict, List[dict]]:
        """Set a value in custom properties.
        Modifies the input object in place and returns it.
        """
        if isinstance(spec_or_list, dict):
            if "customProperties" not in spec_or_list:
                spec_or_list["customProperties"] = []
            props = spec_or_list["customProperties"]
        else:
            props = spec_or_list

        if not isinstance(props, list):
            raise ValueError(
                "Input must be a dict with 'customProperties' or a list of properties."
            )

        # Try to update existing
        for prop in props:
            if prop.get("property") == property:
                prop["value"] = value
                return spec_or_list

        # Add new
        props.append({"property": property, "value": value})
        return spec_or_list


# end of file
