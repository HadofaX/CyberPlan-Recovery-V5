"""Verify that the installed distribution exposes the reserved package boundaries."""

from importlib import import_module
from importlib.metadata import version


def test_installed_package_imports() -> None:
    assert version("hadofax-sentinel")

    for component in (
        "domain",
        "planning",
        "validation",
        "execution",
        "recovery",
        "evaluation",
        "experiments",
        "visualization",
    ):
        module_name = f"sentinel.{component}"
        assert import_module(module_name).__name__ == module_name
