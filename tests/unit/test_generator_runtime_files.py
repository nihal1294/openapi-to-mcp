from pathlib import Path
from unittest.mock import MagicMock

import jinja2

from openapi_to_mcp.adapters.generator import Generator
from tests.utils import setup_path_mocks

_RUNTIME_FILES = (
    "audit",
    "auth",
    "basic_auth",
    "cache",
    "catalog",
    "catalog_entries",
    "catalog_hints",
    "catalog_pagination",
    "circuit_breaker",
    "config",
    "errors",
    "executor",
    "executor_support",
    "form_media",
    "generated",
    "http_transport",
    "interaction",
    "interaction_state",
    "limiter",
    "observability",
    "performance_preset",
    "query",
    "rate_limit",
    "redaction",
    "request",
    "request_context",
    "resilience",
    "response",
    "response_body",
    "retry",
    "serialization",
    "subscriptions",
    "tool_access",
    "validation",
)


def test_generator_generate_files_success(mocker: MagicMock) -> None:
    output_dir = "fake/output"
    context = {"server_name": "test-server", "tools": [], "transport": "stdio"}
    path_mocks = setup_path_mocks(mocker, output_dir)

    def path_side_effect(arg: str) -> MagicMock:
        if arg == output_dir:
            return path_mocks["output_path"]
        if arg == __file__ or "generator.py" in str(arg):
            return path_mocks["file_path"]
        return MagicMock(spec=Path)

    path_mocks["path_class"].side_effect = path_side_effect
    mock_parent_parent = MagicMock(spec=Path, name="mock_parent_parent")
    path_mocks["file_path"].parent.parent = mock_parent_parent
    mock_parent_parent.__truediv__.return_value = path_mocks["template_dir"]

    gen = Generator(output_dir=output_dir, context=context)
    mock_env = MagicMock(spec=jinja2.Environment)
    mocker.patch.object(
        gen, "_setup_environment", side_effect=lambda: setattr(gen, "env", mock_env)
    )
    mocker.patch.object(gen, "_ensure_output_directories")
    mock_render = mocker.patch.object(gen, "_render_and_write")
    mock_render_if_missing = mocker.patch.object(gen, "_render_if_missing")

    output_files = _output_files()
    path_mocks["output_path"].__truediv__.side_effect = lambda arg: output_files.get(
        arg, MagicMock(spec=Path)
    )
    output_files["src"].__truediv__.side_effect = lambda arg: output_files.get(
        f"src/{arg}", MagicMock(spec=Path)
    )
    output_files["src/runtime"].__truediv__.side_effect = lambda arg: output_files.get(
        f"src/runtime/{arg}", MagicMock(spec=Path)
    )
    output_files["src/custom"].__truediv__.side_effect = lambda arg: output_files.get(
        f"src/custom/{arg}", MagicMock(spec=Path)
    )

    gen.generate_files()

    expected_calls = [
        ("package.json.j2", output_files["package.json"]),
        ("tsconfig.json.j2", output_files["tsconfig.json"]),
        ("src/server.ts.j2", output_files["src/server.ts"]),
        ("README.md.j2", output_files["README.md"]),
        (".env.example.j2", output_files[".env.example"]),
        ("src/index.ts.j2", output_files["src/index.ts"]),
        *(
            (f"src/runtime/{name}.ts.j2", output_files[f"src/runtime/{name}.ts"])
            for name in _RUNTIME_FILES
        ),
        ("src/transport_stdio.ts.j2", output_files["src/transport.ts"]),
    ]
    assert mock_render.call_count == len(expected_calls)
    mock_render.assert_has_calls(
        [mocker.call(name, path) for name, path in expected_calls], any_order=True
    )
    assert mock_render_if_missing.call_args_list == [
        mocker.call(f"src/custom/{name}.ts.j2", output_files[f"src/custom/{name}.ts"])
        for name in ("tools", "catalog")
    ]


def _output_files() -> dict[str, MagicMock]:
    return {
        "src": MagicMock(spec=Path, name="src"),
        "src/runtime": MagicMock(spec=Path, name="runtime_dir"),
        "src/custom": MagicMock(spec=Path, name="custom_dir"),
        "package.json": MagicMock(spec=Path, name="package_json"),
        "tsconfig.json": MagicMock(spec=Path, name="tsconfig"),
        "README.md": MagicMock(spec=Path, name="readme"),
        ".env.example": MagicMock(spec=Path, name="env_example"),
        "src/index.ts": MagicMock(spec=Path, name="index_ts"),
        "src/server.ts": MagicMock(spec=Path, name="server_ts"),
        "src/transport.ts": MagicMock(spec=Path, name="transport_ts"),
        "src/custom/catalog.ts": MagicMock(spec=Path, name="custom_catalog"),
        "src/custom/tools.ts": MagicMock(spec=Path, name="custom_tools"),
        **{
            f"src/runtime/{name}.ts": MagicMock(spec=Path, name=name)
            for name in _RUNTIME_FILES
        },
    }
