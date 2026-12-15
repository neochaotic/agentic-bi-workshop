import pytest

from mirante import knowledge
from mirante.knowledge import CATALOG, FILE, Knowledge

LIVE = {
    "name": "Net revenue",
    "definition": "Edited by a person in the console.",
    "owner": "Finance",
    "rules": [{"metric": "sales.net_revenue", "formula": "ROUND(SUM(s.net_amount), 2)", "unit": "currency"}],
    "url": "https://console.cloud.google.com/x",
}


@pytest.mark.parametrize(
    "text", ["Net revenue", "net_revenue", "sales.net_revenue", "FATURAMENTO", "net-revenue"]
)
def test_finds_a_term_by_name_synonym_or_metric(catalog, text):
    assert Knowledge(catalog.models).find(text) == "net-revenue"


def test_unknown_term(catalog):
    assert Knowledge(catalog.models).term("moon phase") is None


def test_without_a_catalog_the_file_answers_and_says_so(catalog):
    t = Knowledge(catalog.models).term("net_revenue")
    assert t.source == FILE and t.owner and t.rules[0].label == "Net revenue" and not t.warning


def test_the_catalog_wins(catalog):
    t = Knowledge(catalog.models, lambda tid: LIVE).term("net_revenue")
    assert (t.source, t.owner, t.definition) == (CATALOG, "Finance", LIVE["definition"])
    assert t.columns == ["fct_sales.net_amount"] and not t.warning


def test_warns_when_the_catalog_rule_is_not_the_one_the_app_runs(catalog):
    old = {**LIVE, "rules": [{"metric": "sales.net_revenue", "formula": "SUM(old)", "unit": "currency"}]}
    assert "Net revenue" in Knowledge(catalog.models, lambda tid: old).term("net_revenue").warning
    assert (
        "Net revenue" in Knowledge(catalog.models, lambda tid: {**LIVE, "rules": []}).term("revenue").warning
    )


def test_falls_back_to_the_file_when_the_catalog_cannot_be_read(catalog):
    def denied(tid):
        raise PermissionError("403")

    assert Knowledge(catalog.models, denied).term("net_revenue").source == FILE


def test_reads_again_only_when_the_copy_is_old(catalog, monkeypatch):
    now, reads = [1000.0], []
    monkeypatch.setattr(knowledge.time, "monotonic", lambda: now[0])
    k = Knowledge(catalog.models, lambda tid: reads.append(tid) or LIVE)
    k.term("net_revenue")
    k.term("faturamento")
    assert len(reads) == 1
    now[0] += knowledge.FRESH + 1
    k.term("net_revenue")
    assert len(reads) == 2
