import argparse
import importlib.resources
import json
import logging
import pathlib
import sys
import urllib.request
from pathlib import Path

import jsonschema
import referencing
import referencing.exceptions
import yaml
from jsonschema import ValidationError, validate

logger = logging.getLogger(__name__)


def load_data(file_path):
    with open(file_path, "r") as f:
        if file_path.endswith(".yaml") or file_path.endswith(".yml"):
            data = yaml.safe_load(f)
            return {} if data is None else data
        elif file_path.endswith(".json"):
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return {}
        else:
            raise ValueError(
                "Unsupported file format. Please use .json, .yaml, or .yml"
            )


def load_schema(schema_path):
    with open(schema_path, "r") as f:
        return json.load(f)


def retrieve_from_filesystem(uri: str):
    if uri.startswith("file://"):
        req = urllib.request.Request(uri)
        with urllib.request.urlopen(req) as response:
            return referencing.Resource.from_contents(
                json.loads(response.read().decode("utf-8"))
            )
    raise referencing.exceptions.NoSuchResource(ref=uri)  # type: ignore


_SCHEMA_PKG = "dmesh.sdk.custom_validator.schemas"


def resolve_schema_path(value: str) -> str:
    """Resolve a schema path, falling back to packaged resources."""
    path = Path(value)
    if path.exists():
        return str(path)
    packaged = importlib.resources.files(_SCHEMA_PKG) / path.name
    if packaged.is_file() or packaged.is_dir():
        return str(packaged)
    return str(path)


class Validator:
    def __init__(
        self,
        schema_path="examples/custom-validation/schemas/custom-odps-json-schema-v1.1.0.json",
        custom_properties_dir="examples/custom-validation/schemas/custom-properties",
    ):
        self.schema_path = resolve_schema_path(schema_path)
        self.custom_properties_dir = resolve_schema_path(custom_properties_dir)
        self.schema = load_schema(self.schema_path)
        self.schema["$id"] = pathlib.Path(self.schema_path).absolute().as_uri()
        self.registry = referencing.Registry(retrieve=retrieve_from_filesystem)  # type: ignore

    def validate_data(self, data):
        """
        Validates a python dictionary against the schema.
        Raises jsonschema.exceptions.ValidationError if invalid.
        Returns the preprocessed data.
        """
        if data is None:
            data = {}
        from dmesh.sdk.custom_validator.preprocessor import preprocess

        processed_data = preprocess(data, schema_dir=self.custom_properties_dir)
        validate(instance=processed_data, schema=self.schema, registry=self.registry)
        return processed_data


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Validate JSON/YAML data against a JSON Schema."
    )
    parser.add_argument(
        "data_file", help="Path to the JSON or YAML data file to validate."
    )
    parser.add_argument(
        "--schema",
        default="examples/custom-validation/schemas/custom-odps-json-schema-v1.1.0.json",
        help=(
            "Path to the JSON schema file "
            "(default: examples/custom-validation/schemas/custom-odps-json-schema-v1.1.0.json)."
        ),
    )
    parser.add_argument(
        "--custom-properties-dir",
        default="examples/custom-validation/schemas/custom-properties",
        help="Path to the directory containing custom properties schemas.",
    )

    args = parser.parse_args()

    try:
        validator = Validator(
            schema_path=args.schema, custom_properties_dir=args.custom_properties_dir
        )
        data = load_data(args.data_file)
        if data is None:
            data = {}
    except Exception as e:
        logger.error(f"Error loading files: {e}")
        sys.exit(1)

    try:
        validator.validate_data(data)
        logger.info(
            f"✅ Validation successful! '{args.data_file}' is valid against '{args.schema}'."
        )
        sys.exit(0)
    except ValidationError as e:
        path_list = list(e.absolute_path)
        is_custom_property = False

        if "customProperties" in path_list:
            idx = path_list.index("customProperties")
            if len(path_list) > idx + 1 and isinstance(path_list[idx + 1], int):
                curr = data
                try:
                    for p in path_list[: idx + 2]:
                        curr = curr[p]
                    property_name = curr.get("property", "unknown")

                    # Replace the numeric index with the property name for better readability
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
                            f"Specification {args.data_file} customProperty {property_name} "
                            f"{field_name} has an invalid value ({invalid_val}) supported values "
                            f"are ({supported_vals}). Please correct: {json_path}"
                        )
                        logger.error(msg)
                        is_custom_property = True
                    else:

                        def format_validation_error(err):
                            if err.context:
                                sub_errors = []
                                for sub_err in err.context:
                                    sub_errors.append(format_validation_error(sub_err))
                                sub_errors = list(dict.fromkeys(sub_errors))
                                if len(sub_errors) == 1:
                                    return sub_errors[0]
                                return " or ".join(f"({e})" for e in sub_errors)
                            if err.validator == "required":
                                reqs = err.validator_value
                                if isinstance(reqs, list):
                                    reqs_str = ", ".join(f"'{r}'" for r in reqs)
                                else:
                                    reqs_str = f"'{reqs}'"
                                return f"missing required property {reqs_str}"
                            return err.message

                        custom_msg = format_validation_error(e)
                        msg = (
                            f"Specification {args.data_file} customProperty {property_name} "
                            f"error: {custom_msg}. Please correct: {json_path}"
                        )
                        logger.error(msg)
                        is_custom_property = True
                except Exception:
                    pass

        if not is_custom_property:

            def format_validation_error(err):
                if err.context:
                    sub_errors = []
                    for sub_err in err.context:
                        sub_errors.append(format_validation_error(sub_err))
                    sub_errors = list(dict.fromkeys(sub_errors))
                    if len(sub_errors) == 1:
                        return sub_errors[0]
                    return " or ".join(f"({e})" for e in sub_errors)
                if err.validator == "required":
                    reqs = err.validator_value
                    if isinstance(reqs, list):
                        reqs_str = ", ".join(f"'{r}'" for r in reqs)
                    else:
                        reqs_str = f"'{reqs}'"
                    return f"missing required property {reqs_str}"
                return err.message

            logger.error("❌ Validation failed!")
            logger.error(f"Message: {format_validation_error(e)}")
            logger.error(f"Path: {' -> '.join(str(p) for p in e.absolute_path)}")

        sys.exit(1)
    except jsonschema.exceptions.SchemaError as e:
        logger.error("❌ Schema error! The provided schema is invalid.")
        logger.error(f"Message: {e.message}")
        sys.exit(1)


if __name__ == "__main__":
    main()
