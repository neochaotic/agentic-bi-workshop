import pytest

from mirante.dashboard import Chart, Dashboard, Filter


def test_shipped_dashboards_are_valid(catalog):
    d = catalog.dashboards["sales"]
    assert d.filters[0].label == "Year"  # defaults to the dimension label


@pytest.mark.parametrize(
    "d",
    [
        Dashboard(title="x", model="sales", charts=[Chart(id="a", type="kpi", metrics=["profit"])]),
        Dashboard(title="x", model="sales", charts=[Chart(id="a", type="bar", metrics=["net_revenue"])]),
        Dashboard(
            title="x",
            model="sales",
            charts=[
                Chart(id="a", type="kpi", metrics=["net_revenue"]),
                Chart(id="a", type="kpi", metrics=["orders"]),
            ],
        ),
        Dashboard(title="x", model="sales", filters=[Filter(dimension="planet")]),
    ],
)
def test_validate_catches_bad_dashboards(catalog, d):
    with pytest.raises(ValueError):
        d.validate_against(catalog.models)


def test_filters_on_missing_dimensions_are_dropped(catalog):
    chart = catalog.dashboards["sales"].chart("stockouts_by_store")
    r = chart.request({"year": ["2026"], "channel": ["Store"]}, catalog.model(chart.model))
    assert r.filters == {"year": ["2026"]}
