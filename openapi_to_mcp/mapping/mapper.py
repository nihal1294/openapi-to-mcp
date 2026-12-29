"""Maps OpenAPI operations to MCP tool definitions."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from openapi_to_mcp.common import MappingError, SchemaError
from openapi_to_mcp.common.error_policy import ErrorMode, resolve_error_mode
from openapi_to_mcp.common.exceptions import PolicyConfigError
from openapi_to_mcp.common.form_media import (
    normalize_form_media,
    resolve_local,
    schema_kind,
)
from openapi_to_mcp.common.openapi_compatibility import (
    format_openapi_finding,
    openapi_operation_findings,
)
from openapi_to_mcp.common.operations import PathItemError, iter_operation_results
from openapi_to_mcp.common.spec_compatibility import (
    format_swagger_finding,
    swagger_operation_findings,
)
from openapi_to_mcp.mapping.annotations import derive_tool_annotations
from openapi_to_mcp.mapping.output_schema import extract_output_schema
from openapi_to_mcp.mapping.security import (
    operation_security,
    operation_security_schemes,
)
from openapi_to_mcp.mapping.servers import select_server
from openapi_to_mcp.mapping.tool_description import build_tool_description
from openapi_to_mcp.mapping.tool_examples import (
    add_media_example,
    add_parameter_example,
    build_input_examples,
)
from openapi_to_mcp.mapping.utils import generate_tool_name, next_available_tool_name
from openapi_to_mcp.policy.applier import selection_decision
from openapi_to_mcp.policy.openapi import is_openapi_operation_selected
from openapi_to_mcp.policy.swagger import effective_swagger_findings
from openapi_to_mcp.schema.converter import (
    SchemaConverter,
    openapi_schema_to_json_schema,
)
from openapi_to_mcp.schema.handlers.reference import ReferenceHandler
from openapi_to_mcp.schema.registry import SchemaRegistry

if TYPE_CHECKING:
    from openapi_to_mcp.common.operations import OperationRef
    from openapi_to_mcp.policy.models import PolicyConfig

logger = logging.getLogger(__name__)


class Mapper:
    """Maps OpenAPI operations to MCP tool definitions."""

    def __init__(  # noqa: PLR0913
        self,
        spec: dict[str, Any],
        *,
        strict: bool = True,
        on_mapping_error: ErrorMode | None = None,
        on_schema_error: ErrorMode | None = None,
        policy_config: PolicyConfig | None = None,
        trace: list[dict[str, Any]] | None = None,
        document_url: str | None = None,
    ) -> None:
        """
        Initialize the mapper with the loaded OpenAPI spec.

        Args:
            spec: The complete OpenAPI specification document.
            strict: Fail mapping on unsupported/invalid operation behavior.

        Raises:
            MappingError: If the provided spec is not a dictionary.
        """
        if not isinstance(spec, dict):
            err_msg = "Invalid OpenAPI specification provided to Mapper."
            raise MappingError(err_msg)
        self.document_url = document_url
        self.trace = trace
        self._trace_row: dict[str, Any] | None = None
        self.spec = spec
        self.strict = strict
        self.policy_config = policy_config
        self.on_mapping_error = resolve_error_mode(on_mapping_error, strict=strict)
        self.on_schema_error = resolve_error_mode(on_schema_error, strict=strict)
        self.mcp_tools: list[dict[str, Any]] = []
        self._diagnostics: list[str] = []
        self._skipped_operations: list[dict[str, str]] = []
        self._tool_name_counts: dict[str, int] = {}
        self._used_tool_names: set[str] = set()

    def map_tools(self) -> list[dict[str, Any]]:  # noqa: C901, PLR0912, PLR0915
        """
        Iterate through the OpenAPI spec and generate MCP tool definitions.

        Returns:
            A list of dictionaries, each representing an MCP tool definition.

        Raises:
            MappingError: If the 'paths' object in the spec is invalid.
        """
        self.mcp_tools = []
        self._diagnostics = []
        self._skipped_operations = []
        self._tool_name_counts = {}
        self._used_tool_names = set()

        paths = self.spec.get("paths", {})
        if not isinstance(paths, dict):
            err_msg = "Invalid 'paths' object in OpenAPI spec."
            raise MappingError(err_msg)

        for operation_ref in iter_operation_results(self.spec):
            if isinstance(operation_ref, PathItemError):
                self._trace_row = None
                if self.trace is not None:
                    self._trace_row = {
                        "method": "PATH",
                        "path": operation_ref.path,
                        "source_location": f"paths.{operation_ref.path}",
                        "provisional_name": None,
                        "final_name": None,
                        "status": "skipped",
                        "decisions": [],
                    }
                    self.trace.append(self._trace_row)
                self._handle_mapping_error(
                    "PATH", operation_ref.path, operation_ref.error
                )
                continue
            path = operation_ref.path
            path_item = operation_ref.path_item
            method = operation_ref.method
            operation = operation_ref.operation
            row = None
            if self.trace is not None:
                row = {
                    "method": method.upper(),
                    "path": path,
                    "source_location": operation_ref.location,
                    "provisional_name": None,
                    "final_name": None,
                    "status": "skipped",
                    "decisions": [],
                }
                self.trace.append(row)
            self._trace_row = row
            path_level_parameters = path_item.get("parameters", [])
            if not isinstance(path_level_parameters, list):
                path_level_parameters = []

            try:
                if openapi_operation_findings(self.spec, operation_ref):
                    if not is_openapi_operation_selected(
                        operation_ref, self.policy_config
                    ):
                        if row is not None:
                            row["provisional_name"] = operation.get(
                                "operationId"
                            ) or generate_tool_name(method, path)
                            row["status"] = "excluded_before_mapping"
                            _, decision = selection_decision(
                                {
                                    "name": row["provisional_name"],
                                    "_original_method": method,
                                    "_original_path": path,
                                },
                                self.policy_config,
                            )
                            row["decisions"].append(decision)
                            row["decisions"].append(
                                {"kind": "unsupported_openapi_exclusion"}
                            )
                        continue
                    self._raise_if_unsupported_openapi(operation_ref)
                merged_parameters = self._merge_parameters(
                    path_level_parameters,
                    operation.get("parameters", []),
                )
                tool_definition = self._map_operation_to_tool(
                    method,
                    path,
                    operation,
                    merged_parameters,
                )
                try:
                    server = select_server(
                        self.spec, path_item, operation, document_url=self.document_url
                    )
                except MappingError, ValueError:
                    selected, _ = selection_decision(
                        tool_definition, self.policy_config
                    )
                    if selected:
                        raise
                else:
                    if server is not None:
                        tool_definition["_original_server"] = server
                if row is not None:
                    row["provisional_name"] = tool_definition["name"]
                self._raise_if_unsupported_swagger(
                    path_item, operation, tool_definition
                )
                self._register_tool_name(
                    operation.get("operationId") or generate_tool_name(method, path),
                    tool_definition["name"],
                )
                self.mcp_tools.append(tool_definition)
                if row is not None:
                    row["status"] = "selected"
                    row["final_name"] = tool_definition["name"]
                    tool_definition["_trace_index"] = len(self.trace) - 1
            except SchemaError as exc:
                self._handle_schema_error(method, path, exc)
            except PolicyConfigError:
                raise
            except Exception as exc:  # noqa: BLE001
                self._handle_mapping_error(method, path, exc)

        return self.mcp_tools

    def _raise_if_unsupported_swagger(
        self,
        path_item: dict[str, Any],
        operation: dict[str, Any],
        tool: dict[str, Any],
    ) -> None:
        """Raise when this operation needs unsupported Swagger 2 behavior."""
        findings = swagger_operation_findings(
            self.spec,
            tool["_original_method"],
            tool["_original_path"],
            path_item,
            operation,
        )
        findings = effective_swagger_findings(findings, tool, self.policy_config)
        if findings:
            raise MappingError(format_swagger_finding(findings[0]))

    def _raise_if_unsupported_openapi(self, operation_ref: OperationRef) -> None:
        """Raise when this operation needs OpenAPI behavior the mapper cannot run."""
        findings = openapi_operation_findings(self.spec, operation_ref)
        if findings:
            raise MappingError(format_openapi_finding(findings[0]))

    def get_report(self) -> dict[str, Any]:
        """Get mapper warnings and skipped operations for generation report."""
        return {
            "mapped_tools": len(self.mcp_tools),
            "on_mapping_error": self.on_mapping_error,
            "on_schema_error": self.on_schema_error,
            "warnings": self._diagnostics,
            "skipped_operations": self._skipped_operations,
        }

    def _handle_mapping_error(self, method: str, path: str, exc: Exception) -> None:
        """Handle non-schema mapping failures according to the configured policy."""
        message = f"Failed to map operation {method} {path}: {exc}"
        if self.on_mapping_error == "fail":
            raise MappingError(message) from exc
        self._record_skipped_operation(method, path, str(exc), message)

    def _handle_schema_error(self, method: str, path: str, exc: SchemaError) -> None:
        """Handle schema-conversion failures according to the configured policy."""
        message = f"Schema error while mapping operation {method.upper()} {path}: {exc}"
        if self.on_schema_error == "fail":
            raise SchemaError(message) from exc
        self._record_skipped_operation(method, path, str(exc), message)

    def _record_skipped_operation(
        self, method: str, path: str, reason: str, message: str
    ) -> None:
        """Record a skipped operation and its diagnostic message."""
        if self._trace_row is not None:
            self._trace_row["skip_reason"] = reason
        logger.warning(message)
        self._diagnostics.append(message)
        self._skipped_operations.append(
            {
                "method": method,
                "path": path,
                "reason": reason,
            }
        )

    def _resolve_ref(self, ref: str) -> dict[str, Any]:
        """
        Resolve a reference using a converter dedicated to ref traversal.

        Args:
            ref: The reference string to resolve.

        Returns:
            The resolved schema dictionary.
        """
        ref_handler = ReferenceHandler(SchemaConverter(self.spec))
        return ref_handler.resolve_ref(ref)

    def _get_operation_security(
        self, operation: dict[str, Any]
    ) -> list[dict[str, Any]] | None:
        """Return operation-level security, else global security requirements."""
        return operation_security(self.spec, operation)

    def _build_security_schemes_for_operation(
        self, security_requirements: list[dict[str, Any]] | None
    ) -> dict[str, dict[str, Any]]:
        """Build scheme metadata map for schemes referenced by operation security."""
        return operation_security_schemes(self.spec, security_requirements)

    def _merge_parameters(
        self,
        path_parameters_maybe: object,
        operation_parameters_maybe: object,
    ) -> list[dict[str, Any]]:
        """
        Merge path-level and operation-level parameters.

        Operation-level parameters override path-level parameters with same
        (name, in) pair per OpenAPI rules.
        """
        path_parameters = (
            path_parameters_maybe if isinstance(path_parameters_maybe, list) else []
        )
        operation_parameters = (
            operation_parameters_maybe
            if isinstance(operation_parameters_maybe, list)
            else []
        )

        merged: list[dict[str, Any]] = []
        index_by_key: dict[tuple[str, str], int] = {}

        for candidate in path_parameters:
            if not isinstance(candidate, dict):
                continue
            key = self._parameter_key(candidate)
            if key is None:
                continue
            index_by_key[key] = len(merged)
            merged.append(candidate)

        for candidate in operation_parameters:
            if not isinstance(candidate, dict):
                continue
            key = self._parameter_key(candidate)
            if key is None:
                merged.append(candidate)
                continue
            if key in index_by_key:
                merged[index_by_key[key]] = candidate
            else:
                index_by_key[key] = len(merged)
                merged.append(candidate)

        return merged

    def _parameter_key(self, parameter: dict[str, Any]) -> tuple[str, str] | None:
        """Build (name, in) key for parameter object or $ref parameter."""
        resolved = parameter
        if "$ref" in resolved:
            ref_path = resolved.get("$ref")
            if not isinstance(ref_path, str):
                return None
            resolved = (
                self._resolve_ref(ref_path)
                if "swagger" in self.spec
                else resolve_local(self.spec, resolved)
            )
            if not isinstance(resolved, dict):
                return None

        name = resolved.get("name")
        location = resolved.get("in")
        if not isinstance(name, str) or not isinstance(location, str):
            return None

        return (name, location)

    def _resolve_unique_tool_name(self, candidate_name: str) -> str:
        """Return a unique tool name without reserving it."""
        if candidate_name not in self._used_tool_names:
            if self._trace_row is not None:
                self._trace_row["provisional_name"] = candidate_name
            return candidate_name

        if self.on_mapping_error == "fail":
            err_msg = f"Duplicate tool name detected: {candidate_name}"
            raise MappingError(err_msg)

        name = next_available_tool_name(
            candidate_name, self._used_tool_names, self._tool_name_counts
        )
        if self._trace_row is not None:
            self._trace_row["provisional_name"] = name
        return name

    def _register_tool_name(
        self,
        candidate_name: str,
        tool_name: str,
    ) -> None:
        """Reserve a tool name after the operation has been accepted."""
        self._used_tool_names.add(tool_name)
        if tool_name == candidate_name:
            self._tool_name_counts[candidate_name] = max(
                self._tool_name_counts.get(candidate_name, 0), 1
            )
            return

        suffix = tool_name.removeprefix(f"{candidate_name}_")
        self._tool_name_counts[candidate_name] = int(suffix)
        self._diagnostics.append(
            f"Duplicate tool name '{candidate_name}' deduped to '{tool_name}'."
        )

    def _process_parameters(  # noqa: C901
        self,
        parameters: list[dict[str, Any]],
        input_schema: dict[str, Any],
        registry: SchemaRegistry | None = None,
    ) -> list[dict[str, Any]]:
        """
        Process OpenAPI parameters and update the input schema.

        Args:
            parameters: List of parameter objects from the OpenAPI spec.
            input_schema: The JSON Schema being built, to be modified in place.

        Returns:
            List of processed parameter metadata.
        """
        from openapi_to_mcp.mapping.parameters import (  # noqa: PLC0415
            apply_bracket_form_profile,
            validate_parameter,
        )

        processed_params: list[dict[str, Any]] = []
        if not isinstance(parameters, list):
            return processed_params

        for param_maybe_ref in parameters:
            param = param_maybe_ref
            if not isinstance(param, dict):
                continue
            if "$ref" in param:
                param = (
                    self._resolve_ref(param["$ref"])
                    if "swagger" in self.spec
                    else resolve_local(self.spec, param)
                )

            param_name = param.get("name")
            param_in = param.get("in")
            if not param_name or param_in not in [
                "path",
                "query",
                "querystring",
                "header",
                "cookie",
            ]:
                continue

            media_type = None
            form_metadata = None
            if "swagger" not in self.spec:
                validate_parameter(param, openapi_version=self.spec.get("openapi"))
            if param_in == "querystring" or "content" in param:
                media_type, media = next(iter(param["content"].items()))
                media = resolve_local(self.spec, media)
                param_schema_openapi = media.get("schema", {})
                if media_type == "application/x-www-form-urlencoded":
                    form_metadata = normalize_form_media(self.spec, media)
            else:
                param_schema_openapi = param.get("schema", {})
            param_schema_json = (
                registry.convert(param_schema_openapi)
                if registry is not None
                else openapi_schema_to_json_schema(
                    param_schema_openapi, self.spec, raise_on_error=True
                )
            )

            if "description" in param:
                param_schema_json["description"] = param["description"]
            add_parameter_example(param, param_schema_json, self._resolve_ref)

            input_schema["properties"][param_name] = param_schema_json
            if param.get("required", False):
                input_schema["required"].append(param_name)

            processed_params.append(
                {
                    "name": param_name,
                    "in": param_in,
                    "required": param.get("required", False),
                    "style": param.get("style"),
                    "explode": param.get("explode"),
                    "allow_reserved": param.get("allowReserved"),
                    "_schema_type": schema_kind(param_schema_json),
                    **(
                        {"content_type": media_type, "form": form_metadata}
                        if param_in == "querystring"
                        else {"content_type": media_type}
                        if media_type
                        else {}
                    ),
                }
            )
        apply_bracket_form_profile(processed_params)
        return processed_params

    def _process_request_body(  # noqa: C901
        self,
        request_body_maybe_ref: dict[str, Any] | None,
        input_schema: dict[str, Any],
        registry: SchemaRegistry | None = None,
    ) -> dict[str, Any] | None:
        """
        Process the OpenAPI requestBody and update the input schema.

        Args:
            request_body_maybe_ref: The requestBody object from the OpenAPI spec.
            input_schema: The JSON Schema being built, to be modified in place.

        Returns:
            Dictionary with processed requestBody metadata or None if not applicable.
        """
        if not isinstance(request_body_maybe_ref, dict):
            return None

        request_body = request_body_maybe_ref
        if "$ref" in request_body:
            request_body = resolve_local(self.spec, request_body)
            if not isinstance(request_body, dict):
                return None

        processed_request_body: dict[str, Any] | None = None
        content = request_body.get("content", {})
        if not isinstance(content, dict):
            return None

        primary_content_type: str | None = None
        body_schema_openapi: dict[str, Any] | bool | None = None
        primary_media: dict[str, Any] | None = None

        if "application/json" in content and isinstance(
            content["application/json"], dict
        ):
            primary_content_type = "application/json"
            primary_media = resolve_local(self.spec, content["application/json"])
            body_schema_openapi = primary_media.get("schema")
        elif content:
            first_type = next(iter(content))
            if isinstance(content[first_type], dict):
                primary_content_type = first_type
                primary_media = resolve_local(self.spec, content[first_type])
                body_schema_openapi = primary_media.get("schema")
                logger.info(
                    "Using '%s' as primary content type for request body (application/json not found).",
                    primary_content_type,
                )

        if primary_content_type and isinstance(body_schema_openapi, (bool, dict)):
            body_schema_json = (
                registry.convert(body_schema_openapi)
                if registry is not None
                else openapi_schema_to_json_schema(
                    body_schema_openapi, self.spec, raise_on_error=True
                )
            )
            if isinstance(primary_media, dict):
                add_media_example(primary_media, body_schema_json, self._resolve_ref)
            input_schema["properties"]["requestBody"] = body_schema_json
            if request_body.get("required", False):
                input_schema["required"].append("requestBody")
            processed_request_body = {
                "required": request_body.get("required", False),
                "content_type": primary_content_type,
                **(
                    {"form": normalize_form_media(self.spec, primary_media)}
                    if primary_content_type == "application/x-www-form-urlencoded"
                    else {}
                ),
            }
        elif request_body.get("required", False):
            logger.warning(
                "Required requestBody defined but no valid schema found under 'content'. Input schema may be incomplete."
            )
            processed_request_body = {"required": True, "content_type": None}

        return processed_request_body

    def _extract_operation_tags(self, operation: dict[str, Any]) -> list[str]:
        """Return the operation tags as a normalized string list."""
        tags = operation.get("tags", [])
        if not isinstance(tags, list):
            return []
        return [tag for tag in tags if isinstance(tag, str) and tag.strip()]

    def _map_operation_to_tool(
        self,
        method: str,
        path: str,
        operation: dict[str, Any],
        parameters: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Map a single OpenAPI operation to an MCP tool dictionary.

        Args:
            method: The HTTP method of the operation.
            path: The URL path of the operation.
            operation: The operation object from the OpenAPI spec.
            parameters: Merged operation parameters.

        Returns:
            Dictionary representing an MCP tool definition.
        """
        candidate_name = operation.get("operationId") or generate_tool_name(
            method, path
        )
        tool_name = self._resolve_unique_tool_name(candidate_name)
        description = build_tool_description(method, path, operation)

        input_schema: dict[str, Any] = {
            "type": "object",
            "properties": {},
            "required": [],
        }

        registry = SchemaRegistry(self.spec)
        processed_params = self._process_parameters(parameters, input_schema, registry)

        request_body_maybe_ref = operation.get("requestBody")
        processed_request_body = self._process_request_body(
            request_body_maybe_ref, input_schema, registry
        )
        registry.attach(input_schema)

        security_requirements = self._get_operation_security(operation)
        security_schemes = self._build_security_schemes_for_operation(
            security_requirements
        )

        if "required" in input_schema:
            input_schema["required"] = sorted(set(input_schema["required"]))
        input_examples = build_input_examples(input_schema)
        if input_examples:
            input_schema["examples"] = input_examples

        tool_definition = {
            "name": tool_name,
            "description": description,
            "inputSchema": input_schema,
            "_original_name": tool_name,
            "_original_method": method.upper(),
            "_original_path": path,
            "_original_tags": self._extract_operation_tags(operation),
            "_original_parameters": processed_params,
            "_original_request_body": processed_request_body,
            "_original_security": security_requirements,
            "_original_security_schemes": security_schemes,
        }
        from openapi_to_mcp.mapping.tool_headers import apply_tool_headers  # noqa: PLC0415

        try:
            apply_tool_headers(
                input_schema,
                operation.get("x-mcp-headers"),
                processed_params,
                security_schemes,
            )
        except MappingError:
            selected, _ = selection_decision(tool_definition, self.policy_config)
            if selected:
                raise
        annotations = derive_tool_annotations(method)
        if annotations:
            tool_definition["annotations"] = annotations
        if method.lower() != "head":
            output_schema = extract_output_schema(
                operation, self.spec, self._resolve_ref
            )
            if output_schema:
                tool_definition["outputSchema"] = output_schema
        return tool_definition
