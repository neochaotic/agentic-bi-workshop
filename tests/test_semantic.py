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
