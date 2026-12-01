"""Smoke test: the package imports."""

import analyst


def test_package_imports() -> None:
    assert analyst.__version__ == "0.1.0"
