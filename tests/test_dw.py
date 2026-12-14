import re
from pathlib import Path

import yaml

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
    assert len(pairs) == sum(len(d.charts) for d in catalog.dashboards.values())
    question, sql = next(p for p in pairs if p[0].startswith("Gross margin % by category"))
    assert "2026" in question and "@" not in sql and "SUM(s.net_amount - s.cost_amount)" in sql


def test_agent_instruction_lists_every_metric(catalog):
    text = dw.agent_instruction(catalog)
    assert all(mid in text for m in catalog.models.values() for mid in m.metrics)
