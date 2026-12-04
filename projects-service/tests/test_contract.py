"""Every path+method of contracts/projects.openapi.yaml must exist in the app, with the same operationId."""

from pathlib import Path

import pytest
import yaml

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "projects.openapi.yaml"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def contract_operations() -> dict[tuple[str, str], dict]:
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return {
        (path, method): operation
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if method in HTTP_METHODS
    }


def test_contract_file_exists():
    assert CONTRACT.is_file(), f"missing contract: {CONTRACT}"


def test_app_serves_nothing_outside_the_contract(app):
    served = {(path, method) for path, item in app.openapi()["paths"].items() for method in item}
    assert served == set(contract_operations())


@pytest.mark.parametrize("path,method", sorted(contract_operations()))
def test_operation_exists(app, path, method):
    app_paths = app.openapi()["paths"]
    assert path in app_paths, f"{path} not served by the app"
    assert method in app_paths[path], f"{method.upper()} {path} not served by the app"
    expected_id = contract_operations()[(path, method)].get("operationId")
    assert app_paths[path][method].get("operationId") == expected_id
