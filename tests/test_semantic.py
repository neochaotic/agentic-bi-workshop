import pytest

from mirante.semantic import Model, ModelError, Request, RequestError

TINY = """
name: t
source: shop.sales AS s
where: s.ok
dimensions:
  year: {label: Year, sql: s.year, type: int}
  city: {label: City, sql: s.city}
metrics:
  revenue: {label: Revenue, sql: SUM(s.amount), format: currency}
"""


@pytest.fixture
def model():
    return Model.parse(TINY)


def test_compile_groups_filters_and_orders(model):
    q = model.compile(
        Request(
            metrics=["revenue"], dimensions=["city"], filters={"year": ["2025"]}, order_by="-revenue", limit=5
        )
    )
    assert q.sql == (
        "SELECT\n  s.city AS city,\n  SUM(s.amount) AS revenue\nFROM shop.sales AS s\nWHERE (s.ok)\n"
        "  AND s.year IN UNNEST(@f_year)\nGROUP BY 1\nORDER BY revenue DESC\nLIMIT 5"
    )
    assert q.params == [("f_year", "INT64", [2025])]
    assert q.columns == ["city", "revenue"]


@pytest.mark.parametrize(
    "r",
    [
        Request(metrics=["profit"]),
        Request(metrics=["revenue"], dimensions=["state"]),
        Request(metrics=["revenue"], filters={"state": ["x"]}),
        Request(metrics=["revenue"], order_by="city"),
        Request(metrics=["revenue"], filters={"year": ["1; DROP"]}),
        Request(metrics=[]),
    ],
)
def test_compile_rejects_bad_requests(model, r):
    with pytest.raises(RequestError):
        model.compile(r)


def test_errors_list_the_valid_ids(model):
    with pytest.raises(RequestError, match="valid: revenue"):
        model.compile(Request(metrics=["profit"]))


def test_filter_values_never_reach_the_sql_text(model):
    q = model.compile(Request(metrics=["revenue"], filters={"city": ["x' OR 1=1 --"]}))
    assert "OR 1=1" not in q.sql


def test_limit_is_capped(model):
    assert model.compile(Request(metrics=["revenue"], limit=10**6)).sql.endswith("LIMIT 1000")


@pytest.mark.parametrize(
    "text",
    [
        "metrics: {a: {sql: x}}",
        "source: t",
        "source: t\nmetrics: {Bad-Id: {sql: x}}",
        "source: t\nmetrics: {a: {sql: x}}\ndimensions: {a: {sql: y}}",
        "source: t\nmetrics: {a: {sql: x}}\ndimensions: {d: {sql: y, type: date}}",
    ],
)
def test_parse_rejects_bad_models(text):
    with pytest.raises(ModelError):
        Model.parse(text)


def test_public_model_has_no_sql(catalog):
    assert "sql" not in str(catalog.public())


def test_a_dimension_can_be_limited_to_some_metrics(catalog):
    from mirante.semantic import Request, RequestError

    sales = catalog.model("sales")
    assert "s.return_reason" in sales.compile(Request(metrics=["refunds"], dimensions=["return_reason"])).sql
    with pytest.raises(RequestError, match="only works with"):
        sales.compile(Request(metrics=["return_rate"], dimensions=["return_reason"]))
    with pytest.raises(RequestError, match="only works with"):
        sales.compile(Request(metrics=["return_rate"], filters={"return_reason": ["Wrong size"]}))


def test_year_and_month_filters_prune_partitions():
    from mirante.semantic import Model, Request, prune_range

    m = Model.parse(
        """
source: t AS s
dimensions:
  year: {sql: s.y, type: int, prune: {column: s.date_key, by: year}}
  month: {sql: s.ym, prune: {column: s.date_key, by: month}}
metrics:
  n: {sql: COUNT(*)}
"""
    )
    q = m.compile(Request(metrics=["n"], filters={"year": ["2025", "2026"]}))
    assert "s.date_key BETWEEN DATE '2025-01-01' AND DATE '2026-12-31'" in q.sql
    q = m.compile(Request(metrics=["n"], filters={"month": ["2026-02"]}))
    assert "s.date_key BETWEEN DATE '2026-02-01' AND DATE '2026-02-28'" in q.sql
    # anything odd only skips the pruning; the IN filter still applies
    q = m.compile(Request(metrics=["n"], filters={"month": ["2026-02' OR 1=1"]}))
    assert "BETWEEN" not in q.sql and "IN UNNEST(@f_month)" in q.sql
    assert prune_range("month", ["2026-12"]) == ("2026-12-01", "2026-12-31")
    assert prune_range("year", ["20x6"]) is None


def test_model_examples_compile_or_fail_loading():
    import pytest

    from mirante.semantic import Model, ModelError

    base = "source: t AS s\ndimensions:\n  year: {sql: s.y, type: int}\nmetrics:\n  n: {sql: COUNT(*)}\n"
    m = Model.parse(base + "examples:\n  - {question: Rows by year, metrics: [n], dimensions: [year]}\n")
    assert m.examples[0][0] == "Rows by year"
    with pytest.raises(ModelError, match="examples"):
        Model.parse(base + "examples:\n  - {question: Bad, metrics: [nope]}\n")


def test_big_ids_reach_the_browser_as_text():
    from decimal import Decimal

    from mirante.warehouse import _plain

    assert _plain(7822336275180605214) == "7822336275180605214"
    assert _plain(42) == 42 and _plain(Decimal("1.5")) == 1.5 and _plain(True) is True


def test_filter_values_may_be_numbers_and_odd_years_do_not_crash(catalog):
    from mirante.semantic import Request

    r = Request(metrics=["net_revenue"], filters={"year": [2026], "month": "2026-01"})
    assert r.filters == {"year": ["2026"], "month": ["2026-01"]}
    q = catalog.model("sales").compile(Request(metrics=["net_revenue"], filters={"month": ["0000-01"]}))
    assert "@" in q.sql  # still a parameterised filter, only without pruning
