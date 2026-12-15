import pytest
from fastapi.testclient import TestClient

from mirante.app import create_app
from mirante.designer import DraftError, Drafts, check, pages_without_a_chart

GOOD = """
title: Returns
model: sales
filters:
  - dimension: year
    default: ["2026"]
charts:
  - id: headline
    type: kpi
    metrics: [return_rate, refunds]
  - id: by_category
    type: bar
    metrics: [return_rate]
    dimensions: [category]
    order_by: -return_rate
  - id: stockouts
    model: inventory
    type: table
    metrics: [stockout_rate]
    dimensions: [store]
"""


@pytest.fixture
def drafts(catalog, tmp_path):
    return Drafts(catalog, tmp_path, tmp_path / "drafts")


def test_check_accepts_a_good_dashboard(catalog):
    d, errors = check(GOOD, catalog)
    assert errors == [] and [c.model for c in d.charts] == ["sales", "sales", "inventory"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("title: [", "not valid YAML"),
        (GOOD.replace("type: bar", "type: pie"), "charts[1].type"),
        (GOOD.replace("[return_rate]", "[profit]"), "chart 'by_category'"),
        (GOOD.replace("dimensions: [category]", "dimensions: []"), "exactly one dimension"),
        (GOOD.replace("dimension: year", "dimension: planet"), "unknown dimension"),
    ],
)
def test_check_names_what_is_wrong(catalog, text, expected):
    d, errors = check(text, catalog)
    assert d is None and expected in errors[0]


def test_draft_is_saved_then_published(catalog, drafts, tmp_path):
    d, errors = drafts.save("returns_overview", GOOD)
    assert errors == [] and d.draft and (tmp_path / "drafts" / "returns_overview.yaml").exists()
    drafts.publish("returns_overview")
    assert (tmp_path / "returns_overview.yaml").exists() and not catalog.dashboards["returns_overview"].draft
    with pytest.raises(DraftError):
        drafts.publish("returns_overview")  # already published


def test_drafts_never_replace_a_published_dashboard(drafts):
    assert drafts.save("sales", GOOD)[1][0].startswith("'sales' is a published")
    assert "snake_case" in drafts.save("../etc", GOOD)[1][0]


def test_drafts_load_again_at_start(catalog, drafts):
    drafts.save("returns_overview", GOOD)
    del catalog.dashboards["returns_overview"]
    drafts.load()
    assert catalog.dashboards["returns_overview"].draft


def test_api_lists_publishes_and_discards_drafts(catalog, drafts):
    drafts.save("returns_overview", GOOD)
    drafts.save("returns_two", GOOD)
    with TestClient(
        create_app(catalog, None, None, drafts), base_url="http://localhost:8080", headers={"X-Mirante": "1"}
    ) as c:
        listed = c.get("/api/dashboards").json()
        assert listed[0] == {"id": "sales", "title": "Maré retail", "draft": False}  # published first
        assert c.get("/api/dashboards/returns_overview").json()["draft"] is True
        assert c.post("/api/dashboards/returns_overview/publish").status_code == 200
        assert c.delete("/api/dashboards/returns_two").status_code == 200
        assert c.delete("/api/dashboards/sales").status_code == 409  # only drafts can be discarded
        ids = {d["id"] for d in c.get("/api/dashboards").json()}
        assert {
            "sales",
            "returns_overview",
        } <= ids and "returns_two" not in ids  # other published files may exist


def test_one_axis_charts_need_one_format(catalog):
    text = GOOD.replace(
        "metrics: [return_rate]\n    dimensions: [category]",
        "metrics: [return_rate, refunds]\n    dimensions: [category]",
    )
    d, errors = check(text, catalog)
    assert d is None and "one format" in errors[0]


def test_a_bad_default_filter_is_an_error(catalog):
    from mirante.designer import check

    text = """
title: T
model: sales
filters:
  - dimension: year
    default: ["last"]
charts:
  - {id: k, type: kpi, metrics: [net_revenue]}
"""
    d, errors = check(text, catalog)
    assert d is None and "default filters" in errors[0] and "whole numbers" in errors[0]


def test_check_accepts_pages(catalog):
    paged = """
title: Returns
model: sales
pages:
  - title: Overview
    charts:
      - {id: headline, type: kpi, metrics: [return_rate]}
  - title: Which categories
    charts:
      - {id: by_category, type: bar, metrics: [return_rate], dimensions: [category]}
      - {id: by_category, type: bar, metrics: [return_rate], dimensions: [category]}
"""
    d, errors = check(paged, catalog)
    assert d is None and "unique" in errors[0]  # chart ids are unique across pages
    d, errors = check(
        paged.replace(
            "id: by_category, type: bar, metrics: [return_rate], dimensions: [category]}\n",
            "id: other, type: kpi, metrics: [refunds]}\n",
            1,
        ),
        catalog,
    )
    assert errors == [] and [p.id for p in d.pages] == ["overview", "which_categories"]
    assert len(d.charts) == 3


def test_the_designer_is_asked_for_a_chart_on_every_page(catalog):
    text = """
title: T
question: Q?
model: sales
pages:
  - title: Drawn
    charts: [{id: a, title: A, type: bar, width: 12, metrics: [refunds], dimensions: [category]}]
  - title: Dull
    charts: [{id: b, title: B, type: table, width: 12, metrics: [refunds], dimensions: [store]}]
"""
    d, errors = check(text, catalog)
    assert not errors  # a person may still write it
    assert [e.split(" has ")[0] for e in pages_without_a_chart(d)] == ["page 'Dull'"]


def test_publish_and_discard_at_once_never_fail_with_a_500(catalog, drafts):
    from concurrent.futures import ThreadPoolExecutor

    for round_ in range(20):
        id_ = f"race_{round_}"
        drafts.save(id_, GOOD)

        def act(action, id_=id_):
            try:
                getattr(drafts, action)(id_)
                return action
            except DraftError:
                return "refused"

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(act, ["publish", "discard", "publish", "discard"]))
        assert results.count("refused") == 3  # exactly one action wins, the others get a clear 409
