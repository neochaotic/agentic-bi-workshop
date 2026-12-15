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


def test_pages_become_tabs_and_list_every_chart(catalog):
    d = catalog.dashboards["sales"]
    assert [p.id for p in d.pages] == ["overview", "categories", "stores", "customers"]
    assert [c.id for c in d.charts] == [c.id for p in d.pages for c in p.charts]
    assert d.chart("nps_by_month") is not None


@pytest.mark.parametrize(
    ("pages", "expected"),
    [
        ([{"title": "A", "charts": []}], "at least one chart"),
        (
            [
                {"title": "Same", "charts": [{"id": "a", "type": "kpi", "metrics": ["orders"]}]},
                {"title": "Same", "charts": [{"id": "b", "type": "kpi", "metrics": ["orders"]}]},
            ],
            "unique",
        ),
    ],
)
def test_pages_are_checked(catalog, pages, expected):
    d = Dashboard.model_validate({"id": "x", "title": "x", "model": "sales", "pages": pages})
    with pytest.raises(ValueError, match=expected):
        d.validate_against(catalog.models)


def test_charts_and_pages_together_are_refused():
    chart = {"id": "a", "type": "kpi", "metrics": ["orders"]}
    with pytest.raises(ValueError, match="not both"):
        Dashboard.model_validate(
            {
                "title": "x",
                "model": "sales",
                "charts": [chart],
                "pages": [{"title": "P", "charts": [chart | {"id": "b"}]}],
            }
        )
