import re
from pathlib import Path

import pytest
import yaml
from google.api_core.exceptions import NotFound, PermissionDenied

from mirante import dw


def test_schema_describes_every_table_the_sql_creates():
    created = {
        re.search(r"TABLE `\$\{dataset\}\.(\w+)`", f.read_text()).group(1)
        for f in Path("warehouse/sql").glob("0[1-9]_*.sql")
    }
    assert created == set(dw.schema()["tables"])


def test_glossary_links_point_at_described_columns():
    tables = dw.schema()["tables"]
    g = dw.glossary()
    for tid, t in g["terms"].items():
        assert t["category"] in g["categories"], tid
        for link in t.get("links", []):
            table, column = link.split(".")
            assert column in tables[table]["columns"], link


def test_models_only_use_described_columns():
    tables = dw.schema()["tables"]
    for f in Path("models").glob("*.yaml"):
        text = f.read_text()
        aliases = dict(re.findall(r"`\{dataset\}\.(\w+)` AS (\w+)", text))
        for alias, column in re.findall(r"\b([a-z]{1,2})\.([a-z_]+)\b", yaml.safe_load(text).__repr__()):
            if alias in aliases.values():
                table = next(t for t, a in aliases.items() if a == alias)
                assert column in tables[table]["columns"], f"{f.name}: {alias}.{column}"


def test_inline_params_writes_safe_literals():
    sql = dw.inline_params(
        "x IN UNNEST(@f_year) AND y IN UNNEST(@f_c)",
        [("f_year", "INT64", [2026]), ("f_c", "STRING", ["it's"])],
    )
    assert sql == "x IN UNNEST([2026]) AND y IN UNNEST(['it\\'s'])"


def test_verified_queries_come_from_the_dashboards(catalog):
    pairs = dw.verified_queries(catalog)
    examples = sum(len(m.examples) for m in catalog.models.values())
    assert len(pairs) == sum(len(d.charts) for d in catalog.dashboards.values()) + examples
    question, sql = next(p for p in pairs if p[0].startswith("Gross margin % by category"))
    assert "2026" in question and "@" not in sql and "SUM(s.net_amount - s.cost_amount)" in sql


def test_agent_instruction_lists_every_metric(catalog):
    text = dw.agent_instruction(catalog)
    assert all(mid in text for m in catalog.models.values() for mid in m.metrics)


def test_relationships_join_described_columns():
    tables = dw.schema()["tables"]
    for r in dw.schema()["relationships"]:
        for side in (r["from"], r["to"]):
            table, column = side.split(".")
            assert column in tables[table]["columns"], side


def test_agent_instruction_is_yaml_with_joins():
    from mirante.__main__ import build_catalog

    catalog = build_catalog("models", "dashboards", source="sample")
    doc = yaml.safe_load(dw.agent_instruction(catalog))
    assert doc["system_instruction"]
    joins = [r["relationship"] for r in doc["relationships"]]
    assert {"left_table": "fct_sales", "right_table": "dim_customer"}.items() <= next(
        j for j in joins if j["right_table"] == "dim_customer" and j["left_table"] == "fct_sales"
    ).items()
    assert any(
        "store region" in d["text"] or "dim_store.region" in d["text"] for d in doc["additional_descriptions"]
    )


def test_table_context_carries_descriptions_and_synonyms():
    class S:
        project, dataset = "p", "d"

    refs = {r.table_id: r for r in dw.table_context(S())}
    net = next(f for f in refs["fct_sales"].schema.fields if f.name == "net_amount")
    assert net.description and "faturamento" in net.synonyms


def test_related_terms_exist():
    terms = dw.glossary()["terms"]
    for tid, t in terms.items():
        for other in t.get("related", []):
            assert other in terms and other != tid, f"{tid} -> {other}"


def test_at_most_ten_terms_per_table():
    # a BigQuery data agent imports at most 10 glossary terms per table
    per_table: dict[str, set] = {}
    for tid, t in dw.glossary()["terms"].items():
        for link in t.get("links", []):
            per_table.setdefault(link.split(".")[0], set()).add(tid)
    assert all(len(v) <= 10 for v in per_table.values()), per_table


def test_glossary_terms_point_at_the_semantic_layer():
    from mirante.semantic import Request

    models = dw._models("workshop_dw")
    for tid, t in dw.glossary()["terms"].items():
        assert t.get("kind") in ("metric", "dimension"), tid
        for ref in t.get("semantic", []):
            model_id, item = ref.split(".")
            m = models[model_id]
            assert item in m.metrics or item in m.dimensions, f"{tid}: {ref}"
        if "example" in t:
            ex = t["example"]
            models[ex["model"]].compile(Request(**{k: v for k, v in ex.items() if k != "question"}))


def test_overviews_fit_the_catalog():
    spec, sch = dw.glossary(), dw.schema()
    models = dw._models("workshop_dw")
    for tid in spec["terms"]:
        o = dw.term_overview(tid, spec, models)
        assert o.startswith("<p>") and len(o.encode()) < 120_000, tid
    for name in sch["tables"]:
        assert "<h3>How it joins</h3>" in dw.table_overview(name, sch, spec, models), name


def test_the_data_agent_gets_values_and_caveats():
    terms = dw.glossary()["terms"]
    assert "never by return rate" in dw.full_description(terms["return-reason"])
    assert "Platinum" in dw.full_description(terms["loyalty-tier"])


def test_metric_terms_carry_their_calculation_rule():
    models = dw._models("workshop_dw")
    for tid, t in dw.glossary()["terms"].items():
        rule = dw.calculation_rule(t, models)
        assert bool(rule) or t["kind"] != "metric", tid
        assert all(r["formula"] and r["unit"] for r in rule), tid


def test_glossary_examples_do_not_give_away_the_stories():
    # the planted stories are found in 2026 (Task 17); return rates by category show one too
    for tid, t in dw.glossary()["terms"].items():
        ex = t.get("example")
        if ex and ex["filters"].get("year") != ["2025"]:
            assert set(ex["dimensions"]) <= {"channel", "loyalty_tier"} and ex["model"] == "sales", tid
        if ex and "return_rate" in ex["metrics"]:
            assert "category" not in ex["dimensions"], tid


def test_every_domain_has_an_owner_and_no_email():
    for cid, c in dw.glossary()["categories"].items():
        assert c["owner"] and "@" not in c["owner"], cid


class SlowCatalog:
    """Answers like Knowledge Catalog while it registers a new glossary."""

    def __init__(self, answers: dict[str, list[Exception]]):
        self.answers, self.written = answers, []

    def update_entry(self, request):
        name = request.entry.name
        if self.answers.get(name):
            raise self.answers[name].pop(0)
        self.written.append(name)


def test_overviews_wait_for_entries_the_catalog_has_not_registered_yet(capsys):
    catalog = SlowCatalog({"a": [PermissionDenied("or it may not exist"), NotFound("no entry")]})
    dw._set_when_registered(catalog, [("a", {}), ("b", {})], pause=0)
    assert catalog.written == ["b", "a"]  # what worked is not written twice
    assert capsys.readouterr().err.count("register 1 new entries") == 2


def test_overviews_stop_waiting_with_a_plain_message():
    catalog = SlowCatalog({"a": [PermissionDenied("or it may not exist")]})
    with pytest.raises(SystemExit, match="Run this command again"):
        dw._set_when_registered(catalog, [("a", {})], wait=0, pause=0)
