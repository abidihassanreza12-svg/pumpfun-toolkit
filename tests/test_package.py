"""Package-level guarantees: public API, read-only design, no stray dependencies."""

import ast
from pathlib import Path

import pumpfun_toolkit

SOURCE = Path(pumpfun_toolkit.__file__).parent


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_public_api_is_importable() -> None:
    for name in pumpfun_toolkit.__all__:
        assert hasattr(pumpfun_toolkit, name), name
    assert pumpfun_toolkit.__version__ == "0.1.1"


def test_only_declared_third_party_dependencies_are_used() -> None:
    allowed_roots = {"pumpfun_toolkit", "solders", "httpx"}
    stdlib = {
        "asyncio",
        "ast",
        "base64",
        "dataclasses",
        "decimal",
        "hashlib",
        "logging",
        "math",
        "statistics",
        "struct",
        "threading",
        "time",
        "types",
        "typing",
    }
    for path in SOURCE.glob("*.py"):
        for name in _imports(path):
            root = name.split(".")[0]
            assert root in allowed_roots | stdlib, f"{path.name} imports {name}"


def test_library_cannot_sign_or_send() -> None:
    """The toolkit is read-only: no key handling, no signing, no sending."""
    forbidden = ("solders.keypair", "solders.signature", "solders.transaction")
    for path in SOURCE.glob("*.py"):
        imports = _imports(path)
        assert not [i for i in imports if i.startswith(forbidden)], path.name
        source = path.read_text(encoding="utf-8")
        for word in ("Keypair", "send_transaction", "sign_message", "private_key"):
            assert word not in source, f"{path.name} mentions {word}"


def test_package_ships_type_information() -> None:
    assert (SOURCE / "py.typed").exists()
