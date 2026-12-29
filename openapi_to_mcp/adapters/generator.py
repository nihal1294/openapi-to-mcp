"""Adapter for generating MCP server files from templates."""

import logging
from pathlib import Path
from typing import Any

import jinja2

from openapi_to_mcp.common.exceptions import GenerationError

logger = logging.getLogger(__name__)

RUNTIME_TEMPLATE_NAMES = (
    "audit",
    "request_context",
    "auth",
    "basic_auth",
    "cache",
    "catalog",
    "catalog_entries",
    "catalog_pagination",
    "catalog_hints",
    "circuit_breaker",
    "config",
    "errors",
    "interaction",
    "interaction_state",
    "subscriptions",
    "executor",
    "executor_support",
    "generated",
    "form_media",
    "multipart",
    "request_media",
    "xml_codec",
    "response_codec",
    "content_blocks",
    "http_transport",
    "limiter",
    "observability",
    "performance_preset",
    "query",
    "rate_limit",
    "resilience",
    "retry",
    "request",
    "redaction",
    "response",
    "response_body",
    "serialization",
    "servers",
    "tool_access",
    "validation",
)
HTTP_RUNTIME_TEMPLATE_NAMES = ("health",)
CUSTOM_TEMPLATE_NAMES = ("tools", "catalog")


class Generator:
    """Handles rendering templates and writing MCP server files."""

    def __init__(self, output_dir: str, context: dict[str, Any]) -> None:
        """
        Initialize the generator.

        Args:
            output_dir: The target directory for generated files.
            context: Data for template rendering (server_name, tools, etc.).
        """
        self.output_path = Path(output_dir)
        self.context = context
        # Template directory is relative to this file's parent's parent
        # This ensures it works with the new directory structure
        self.template_dir = Path(__file__).parent.parent / "templates"
        self.env: jinja2.Environment | None = None

    def generate_files(self) -> None:
        """
        Generate all necessary MCP server files from templates.

        Raises:
            GenerationError: If template rendering or file writing fails.
        """
        self._setup_environment()
        if not self.env:
            err_msg = "Internal error: Jinja2 environment not initialized."
            raise GenerationError(err_msg)

        self._check_telemetry_collision()
        self._ensure_output_directories()
        self._generate_static_files()
        self._generate_transport_file()

    def _setup_environment(self) -> None:
        """
        Initialize the Jinja2 template environment.

        Raises:
            GenerationError: If the template directory is not found.
        """
        if not self.template_dir.is_dir():
            err_msg = f"Template directory not found at {self.template_dir}"
            raise GenerationError(err_msg)

        self.env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(self.template_dir),
            autoescape=jinja2.select_autoescape(["html", "xml", "j2"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def _check_telemetry_collision(self) -> None:
        """Protect unowned runtime source before writing any generated files."""
        if self.context.get("telemetry") != "opentelemetry":
            return
        target = self.output_path / "src" / "runtime" / "telemetry.ts"
        try:
            if target.is_symlink() or (
                target.exists()
                and not target.read_bytes().startswith(
                    b"// Generated runtime telemetry module.\n"
                )
            ):
                raise GenerationError(
                    "Cannot generate telemetry: src/runtime/telemetry.ts already "
                    "exists and is not a generated telemetry module."
                )
        except OSError as error:
            raise GenerationError(
                "Cannot inspect existing src/runtime/telemetry.ts."
            ) from error

    def _ensure_output_directories(self) -> None:
        """
        Create the output directory and src subdirectory.

        Raises:
            GenerationError: If directory creation fails.
        """
        try:
            self.output_path.mkdir(parents=True, exist_ok=True)
            src_path = self.output_path / "src"
            src_path.mkdir(exist_ok=True)
            runtime_path = src_path / "runtime"
            runtime_path.mkdir(exist_ok=True)
            custom_path = src_path / "custom"
            custom_path.mkdir(exist_ok=True)
        except OSError as e:
            err_msg = (
                f"Failed to create output directories in '{self.output_path}': {e}"
            )
            raise GenerationError(err_msg) from e

    def _generate_static_files(self) -> None:
        """
        Generate overwriteable templates and preserved customization templates.

        Raises:
            GenerationError: If template rendering or file writing fails.
        """
        self._remove_unused_http_runtime_files()
        if self.context.get("telemetry", "off") == "off":
            telemetry = self.output_path / "src" / "runtime" / "telemetry.ts"
            if telemetry.exists() and telemetry.read_bytes().startswith(
                b"// Generated runtime telemetry module.\n"
            ):
                telemetry.unlink()
        generated_templates = {
            "package.json.j2": self.output_path / "package.json",
            "tsconfig.json.j2": self.output_path / "tsconfig.json",
            "src/server.ts.j2": self.output_path / "src" / "server.ts",
            "README.md.j2": self.output_path / "README.md",
            ".env.example.j2": self.output_path / ".env.example",
            "src/index.ts.j2": self.output_path / "src" / "index.ts",
        }
        generated_templates.update(self._runtime_templates())

        for template_name, output_file in generated_templates.items():
            self._render_and_write(template_name, output_file)
        for template_name, output_file in self._custom_templates().items():
            self._render_if_missing(template_name, output_file)

    def _remove_unused_http_runtime_files(self) -> None:
        """Remove generated HTTP-only runtime files before a stdio regeneration."""
        if self.context.get("transport") == "streamable-http":
            return
        runtime_output = self.output_path / "src" / "runtime"
        try:
            for name in HTTP_RUNTIME_TEMPLATE_NAMES:
                (runtime_output / f"{name}.ts").unlink(missing_ok=True)
        except OSError as e:
            err_msg = f"Failed to remove unused HTTP runtime files: {e}"
            raise GenerationError(err_msg) from e

    def _runtime_templates(self) -> dict[str, Path]:
        runtime_output = self.output_path / "src" / "runtime"
        template_names = RUNTIME_TEMPLATE_NAMES
        if self.context.get("transport") == "streamable-http":
            template_names += HTTP_RUNTIME_TEMPLATE_NAMES
        if self.context.get("telemetry") == "opentelemetry":
            template_names += ("telemetry",)
        return {
            f"src/runtime/{name}.ts.j2": runtime_output / f"{name}.ts"
            for name in template_names
        }

    def _custom_templates(self) -> dict[str, Path]:
        custom_output = self.output_path / "src" / "custom"
        return {
            f"src/custom/{name}.ts.j2": custom_output / f"{name}.ts"
            for name in CUSTOM_TEMPLATE_NAMES
        }

    def _generate_transport_file(self) -> None:
        """
        Generate the appropriate transport file based on context.

        Raises:
            GenerationError: If template rendering or file writing fails.
        """
        transport_output_file = self.output_path / "src" / "transport.ts"

        if self.context.get("transport") == "streamable-http":
            transport_template_name = "src/transport_streamable_http.ts.j2"
            logger.info(
                "Rendering streamable-http transport template to src/transport.ts"
            )
        else:
            transport_template_name = "src/transport_stdio.ts.j2"
            logger.info("Rendering STDIO transport template to src/transport.ts")

        self._render_and_write(transport_template_name, transport_output_file)

    def _render_and_write(self, template_name: str, output_file: Path) -> None:
        """
        Render a single template and write it to the output file.

        Args:
            template_name: The name of the template file.
            output_file: The output file path.

        Raises:
            GenerationError: If template rendering or file writing fails.
        """
        if not self.env:
            err_msg = "Internal error: Jinja2 environment not initialized."
            raise GenerationError(err_msg)

        try:
            template = self.env.get_template(template_name)
            rendered_content = template.render(self.context)

            with output_file.open("w", encoding="utf-8") as f:
                f.write(rendered_content)

        except jinja2.TemplateNotFound as e:
            err_msg = (
                f"Required template '{template_name}' not found in {self.template_dir}."
            )
            raise GenerationError(err_msg) from e
        except Exception as e:
            err_msg = f"Error rendering or writing template '{template_name}' to '{output_file}': {e}"
            raise GenerationError(err_msg) from e

    def _render_if_missing(self, template_name: str, output_file: Path) -> None:
        """Render a template only when the target file does not already exist."""
        if output_file.exists():
            logger.info("Preserving existing customization file: %s", output_file)
            return
        self._render_and_write(template_name, output_file)
