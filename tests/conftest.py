import pytest

from mirante.__main__ import build_catalog


@pytest.fixture
def catalog():
    return build_catalog("models/sales.yaml", "dashboards", source="sample")
