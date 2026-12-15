"""Builds the workshop warehouse in BigQuery and its knowledge layer.

    mirante dw build      create the dataset and generate all tables (SQL in warehouse/sql)
    mirante dw describe   write table and column descriptions (warehouse/schema.yaml)
    mirante dw glossary   create the business glossary in Knowledge Catalog and link terms to columns
    mirante dw agent      create or update the BigQuery data agent (tables, glossary, verified queries)
    mirante dw all        all of the above, in order
    mirante dw profile    profile the fact tables with Knowledge Catalog data profile scans (optional)
    mirante dw cost       show how much the dataset stores and what the build billed
    mirante dw status     show what exists: tables and rows, glossary terms, data agent
    mirante dw agent-name print the name of the live data agent (for MIRANTE_DATA_AGENT)
    mirante dw clean --yes  delete the data agent, the glossary and the dataset

Needs GOOGLE_CLOUD_PROJECT and Application Default Credentials. Everything is
idempotent: run it again and you get the same warehouse.
"""

from __future__ import annotations

import html
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from string import Template

import yaml

ROOT = Path(__file__).resolve().parents[2]
WAREHOUSE = ROOT / "warehouse"
START, END = "2024-01-01", "2026-11-30"
AGENT_ID = "retail-workshop"
USD_PER_TIB = 6.25  # BigQuery on-demand price; the first TiB each month is free


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class Settings:
    def __init__(self) -> None:
        self.project = os.getenv("GOOGLE_CLOUD_PROJECT", "")
        if not self.project:
            raise SystemExit("set GOOGLE_CLOUD_PROJECT to the project that will hold the warehouse")
        self.dataset = os.getenv("MIRANTE_DATASET", "workshop_dw")
        self.location = os.getenv("MIRANTE_BQ_LOCATION", "US")
        self.glossary_location = os.getenv("MIRANTE_GLOSSARY_LOCATION", "global")
        self.agent_location = os.getenv("MIRANTE_AGENT_LOCATION", "global")
        # data scans need a single region; one in the dataset's multi-region can read it
        self.scan_location = os.getenv("MIRANTE_SCAN_LOCATION", "us-central1")

    @property
    def catalog_location(self) -> str:
        """Knowledge Catalog names BigQuery entries by the dataset's location in lower case."""
        return self.location.lower()


def schema() -> dict:
    return yaml.safe_load((WAREHOUSE / "schema.yaml").read_text())


def glossary() -> dict:
    return yaml.safe_load((WAREHOUSE / "glossary.yaml").read_text())


# --- build ------------------------------------------------------------------


def build(s: Settings) -> None:
    from google.cloud import bigquery

    client = bigquery.Client(project=s.project, location=s.location)
    ds = bigquery.Dataset(f"{s.project}.{s.dataset}")
    ds.location = s.location
    ds.labels = {"purpose": "workshop"}
    client.create_dataset(ds, exists_ok=True)
    log(f"dataset {s.project}.{s.dataset} ({s.location})")

    prelude = (WAREHOUSE / "sql" / "00_prelude.sql").read_text()
    billed = 0
    for f in sorted((WAREHOUSE / "sql").glob("[0-9][0-9]_*.sql")):
        if f.name.startswith("00_"):
            continue
        sql = Template(f.read_text()).substitute(dataset=s.dataset, start=START, end=END)
        t0 = time.monotonic()
        cfg = bigquery.QueryJobConfig(maximum_bytes_billed=200 * 2**30)
        job = client.query(prelude + "\n" + sql, job_config=cfg)
        job.result()
        billed += job.total_bytes_billed or 0
        table = re.search(r"TABLE `\$\{dataset\}\.(\w+)`", f.read_text()).group(1)
        rows = client.get_table(f"{s.project}.{s.dataset}.{table}").num_rows
        log(
            f"  {table:<22} {rows:>12,} rows  {time.monotonic() - t0:5.1f}s  {_gib(job.total_bytes_billed)} billed"
        )
    log(f"build billed {_gib(billed)} (about US$ {billed / 2**40 * USD_PER_TIB:.2f} on demand)")
    # CREATE OR REPLACE drops column descriptions, so write them again.
    describe(s)


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def _gib(n: int | None) -> str:
    return f"{(n or 0) / 2**30:.2f} GiB"


# --- describe -----------------------------------------------------------------


def describe(s: Settings) -> None:
    """Writes descriptions to BigQuery. Knowledge Catalog picks them up by itself."""
    from google.cloud import bigquery

    client = bigquery.Client(project=s.project, location=s.location)
    spec = schema()
    ds = client.get_dataset(f"{s.project}.{s.dataset}")
    ds.description = spec["dataset_description"]
    client.update_dataset(ds, ["description"])
    for name, t in spec["tables"].items():
        table = client.get_table(f"{s.project}.{s.dataset}.{name}")
        missing = [f.name for f in table.schema if f.name not in t["columns"]]
        if missing:
            raise SystemExit(f"warehouse/schema.yaml: {name} has no description for {', '.join(missing)}")
        table.description = t["description"].strip()
        table.labels = {"layer": "dimension" if name.startswith("dim_") else "fact", "purpose": "workshop"}
        table.schema = [
            bigquery.SchemaField(
                f.name, f.field_type, mode=f.mode, description=t["columns"][f.name], fields=f.fields
            )
            for f in table.schema
        ]
        client.update_table(table, ["description", "labels", "schema"])
        log(f"  described {name} ({len(table.schema)} columns)")


# --- glossary -----------------------------------------------------------------


def _project_number(s: Settings) -> str:
    from google.cloud import resourcemanager_v3

    return resourcemanager_v3.ProjectsClient().get_project(name=f"projects/{s.project}").name.split("/")[1]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")[:63]


def full_description(t: dict) -> str:
    """A term's meaning, values and caveats in one text. The catalog shows it in lists
    and the data agent reads only this, so nothing it needs may live elsewhere."""
    values = f"Values: {', '.join(t['values'])}." if t.get("values") else ""
    return " ".join(x for x in (t["description"], values, t.get("notes", "")) if x)


def create_glossary(s: Settings) -> None:
    from google.api_core.exceptions import AlreadyExists, InvalidArgument
    from google.cloud import dataplex_v1 as dp

    spec = glossary()
    g = spec["glossary"]
    client = dp.BusinessGlossaryServiceClient()
    number = _project_number(s)
    parent = f"projects/{number}/locations/{s.glossary_location}"
    gname = f"{parent}/glossaries/{g['id']}"
    try:
        client.create_glossary(
            parent=parent,
            glossary_id=g["id"],
            glossary=dp.Glossary(display_name=g["display_name"], description=g["description"]),
        ).result()
        log(f"  created glossary {g['id']}")
    except AlreadyExists:
        log(f"  glossary {g['id']} exists")

    for cid, c in spec["categories"].items():
        try:
            client.create_glossary_category(
                parent=gname,
                category_id=cid,
                category=dp.GlossaryCategory(display_name=c["display_name"], parent=gname),
            )
        except AlreadyExists:
            pass
        except InvalidArgument as e:  # the glossary API answers 400, not 409, for an existing category
            if "already exists" not in str(e):
                raise

    for tid, t in spec["terms"].items():
        description = full_description(t)
        if t.get("synonyms"):
            description += f" Also called: {', '.join(t['synonyms'])}."
        term = dp.GlossaryTerm(
            display_name=t["display_name"],
            description=description,
            parent=f"{gname}/categories/{t['category']}",
            # labels show as tags on the term's page and can be searched
            labels={"domain": t["category"], "kind": t.get("kind", "term")},
        )
        try:
            try:
                client.create_glossary_term(parent=gname, term_id=tid, term=term)
            except InvalidArgument as e:  # 400 "already exists" for an existing term
                if "already exists" not in str(e):
                    raise
                raise AlreadyExists(str(e)) from None
        except AlreadyExists:
            term.name = f"{gname}/terms/{tid}"
            client.update_glossary_term(
                term=term, update_mask={"paths": ["display_name", "description", "parent", "labels"]}
            )
    log(f"  {len(spec['terms'])} terms in {len(spec['categories'])} categories")
    _link_terms(s, number, gname, spec["terms"])
    write_overviews(s, number, gname, spec)


def _link_terms(s: Settings, number: str, gname: str, terms: dict) -> None:
    """Links each term to its columns with the system 'definition' entry link."""
    from google.api_core.exceptions import AlreadyExists
    from google.cloud import dataplex_v1 as dp

    catalog = dp.CatalogServiceClient()
    group = f"projects/{number}/locations/{s.catalog_location}/entryGroups/@bigquery"
    ref = dp.EntryLink.EntryReference
    linked = 0
    for tid, t in terms.items():
        term_entry = f"projects/{number}/locations/{s.glossary_location}/entryGroups/@dataplex/entries/{gname}/terms/{tid}"
        for target in t.get("links", []):
            table, column = target.split(".")
            table_entry = f"{group}/entries/bigquery.googleapis.com/projects/{s.project}/datasets/{s.dataset}/tables/{table}"
            link = dp.EntryLink(
                entry_link_type="projects/dataplex-types/locations/global/entryLinkTypes/definition",
                entry_references=[
                    ref(name=table_entry, path=f"Schema.{column}", type_=ref.Type.SOURCE),
                    ref(name=term_entry, type_=ref.Type.TARGET),
                ],
            )
            try:
                catalog.create_entry_link(
                    parent=group, entry_link_id=_slug(f"{tid}-{table}-{column}"), entry_link=link
                )
                linked += 1
            except AlreadyExists:
                pass
    log(f"  linked terms to columns ({linked} new links)")

    # related terms: shown on each term's page in Knowledge Catalog
    terms_group = f"projects/{number}/locations/{s.glossary_location}/entryGroups/@dataplex"
    related = 0
    for tid, t in terms.items():
        for other in t.get("related", []):
            if other < tid and tid in terms[other].get("related", []):
                continue  # a pair listed on both sides is linked once
            link = dp.EntryLink(
                entry_link_type="projects/dataplex-types/locations/global/entryLinkTypes/related",
                entry_references=[
                    ref(name=f"{terms_group}/entries/{gname}/terms/{tid}"),
                    ref(name=f"{terms_group}/entries/{gname}/terms/{other}"),
                ],
            )
            try:
                catalog.create_entry_link(
                    parent=terms_group, entry_link_id=_slug(f"rel-{tid}-{other}"), entry_link=link
                )
                related += 1
            except AlreadyExists:
                pass
    log(f"  linked related terms ({related} new links)")


# --- overviews ------------------------------------------------------------------
# The "overview" aspect is the rich text people read on a term's or a table's page
# in Knowledge Catalog. It is generated here from the same YAML the semantic layer
# and the data agent use, so the catalog never drifts from the numbers.

OVERVIEW_KEY = "dataplex-types.global.overview"
CONTACTS_KEY = "dataplex-types.global.contacts"

# The same formulas again as fields, for programs: search and agents can read the metric
# id, the SQL and the unit without parsing the overview's text.
RULE_TYPE_ID = "calculation-rule"


def _rule_type(dp):
    """The aspect type behind RULE_TYPE_ID: a list of (metric, formula, unit, model)."""
    field, note = dp.AspectType.MetadataTemplate, dp.AspectType.MetadataTemplate.Annotations
    columns = [
        ("metric", "Metric", "Id of the metric in the semantic layer (model.metric)"),
        ("formula", "Formula", "Official SQL expression"),
        ("unit", "Unit", "currency, percent or number"),
        ("source", "Source", "File that defines it"),
    ]
    metric = field(
        name="metric",
        type_="record",
        record_fields=[
            field(index=i, name=n, type_="string", annotations=note(display_name=d, description=h))
            for i, (n, d, h) in enumerate(columns, 1)
        ],
    )
    return dp.AspectType(
        display_name="Calculation rule",
        description="How the semantic layer computes a business metric.",
        labels={"purpose": "workshop"},
        metadata_template=field(
            name="calculation_rule",
            type_="record",
            record_fields=[
                field(
                    index=1,
                    name="metrics",
                    type_="array",
                    array_items=metric,
                    annotations=note(display_name="Metrics"),
                )
            ],
        ),
    )


def calculation_rule(t: dict, models: dict) -> list[dict]:
    """The metrics a term stands for, as the fields of the calculation rule aspect."""
    out = []
    for ref in t.get("semantic", []):
        model_id, item = ref.split(".")
        met = models[model_id].metrics.get(item)
        if met:
            source = f"models/{model_id}.yaml"
            out.append({"metric": ref, "formula": met.sql.strip(), "unit": met.format, "source": source})
    return out


def _models(dataset: str) -> dict:
    from .catalog import load_models

    return load_models(ROOT / "models", dataset)


def _h(text: object) -> str:
    return html.escape(str(text), quote=False)


def _ul(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def _code(sql: str) -> str:
    return f"<pre><code>{_h(sql.strip())}</code></pre>"


def term_overview(tid: str, spec: dict, models: dict) -> str:
    """The overview of one glossary term, in HTML."""
    from .semantic import Request

    terms = spec["terms"]
    t = terms[tid]
    kind = t.get("kind", "")
    parts = [f"<p>{_h(t['description'])}</p>"]
    if t.get("synonyms"):
        parts.append(f"<p><b>Also called:</b> {_h(', '.join(t['synonyms']))}</p>")
    if t.get("values"):
        parts.append(f"<p><b>Values:</b> {_h(', '.join(t['values']))}</p>")

    rules = []
    for ref in t.get("semantic", []):
        model_id, item = ref.split(".")
        m = models[model_id]
        if item in m.metrics:
            met = m.metrics[item]
            rules.append(
                f"<p><b>{_h(met.label)}</b> (metric <code>{_h(ref)}</code>, {_h(met.format)})</p>"
                + _code(met.sql)
            )
        else:
            dim = m.dimensions[item]
            rules.append(f"<p><b>{_h(dim.label)}</b> (dimension <code>{_h(ref)}</code>)</p>" + _code(dim.sql))
    if rules:
        title = "Official formula" if kind == "metric" else "How the semantic layer reads it"
        parts.append(
            f"<h3>{title}</h3><p>From the semantic layer (<code>models/*.yaml</code>): dashboards, "
            "agents and verified queries all compute it this way.</p>" + "".join(rules)
        )

    if t.get("notes"):
        parts.append(f"<h3>How to read it</h3><p>{_h(t['notes'])}</p>")

    ex = t.get("example")
    if ex:
        req = Request(**{k: v for k, v in ex.items() if k != "question"})
        m = models[req.model]
        q = m.compile(req)
        parts.append(
            f"<h3>Example</h3><p><i>{_h(ex['question'])}</i>. The SQL the semantic layer writes for it:</p>"
            + _code(inline_params(q.sql, q.params))
        )

    if t.get("links"):
        parts.append("<h3>Where it lives</h3>" + _ul([f"<code>{_h(c)}</code>" for c in t["links"]]))
    if t.get("related"):
        parts.append("<h3>See also</h3>" + _ul([_h(terms[r]["display_name"]) for r in t["related"]]))
    return "".join(parts)


def table_overview(name: str, sch: dict, spec: dict, models: dict) -> str:
    """The overview of one warehouse table, in HTML: what a row is, how it joins,
    which business terms and semantic models use it."""
    t = sch["tables"][name]
    kind = "Dimension" if name.startswith("dim_") else "Fact"
    parts = [f"<p><b>{kind} table.</b> {_h(t['description'].strip())}</p>"]
    joins = []
    for r in sch.get("relationships", []):
        a, b = r["from"], r["to"]
        if name in (a.split(".")[0], b.split(".")[0]):
            how = "LEFT JOIN" if r.get("join") == "left" else "JOIN"
            note = f" ({_h(r['note'])})" if r.get("note") else ""
            joins.append(f"<code>{_h(a)} = {_h(b)}</code>, {how}{note}")
    if joins:
        parts.append("<h3>How it joins</h3>" + _ul(joins))
    terms = sorted(
        {
            tt["display_name"]
            for tt in spec["terms"].values()
            for link in tt.get("links", [])
            if link.split(".")[0] == name
        }
    )
    if terms:
        parts.append("<h3>Business terms</h3>" + _ul([_h(x) for x in terms]))
    used = sorted(m.name for m in models.values() if re.search(rf"\.{name}`", m.source))
    if used:
        parts.append(
            "<h3>Semantic models that read it</h3>" + _ul([f"<code>models/{_h(u)}.yaml</code>" for u in used])
        )
    return "".join(parts)


def _set_aspects(catalog, entry: str, aspects: dict[str, dict]) -> None:
    from google.cloud import dataplex_v1 as dp

    catalog.update_entry(
        request=dp.UpdateEntryRequest(
            entry=dp.Entry(name=entry, aspects={k: dp.Aspect(data=v) for k, v in aspects.items()}),
            update_mask={"paths": ["aspects"]},
            aspect_keys=list(aspects),
        )
    )


def _set_when_registered(catalog, jobs: list[tuple[str, dict]], wait: float = 900, pause: float = 15) -> None:
    """Writes the aspects of every entry. A new glossary and its terms take minutes to
    show up as catalog entries, and until then the API answers 403 "or it may not exist"
    or 404: try those again, and say so, instead of failing."""
    from google.api_core.exceptions import NotFound, PermissionDenied

    def missing(job: tuple[str, dict]) -> Exception | None:
        try:
            _set_aspects(catalog, *job)
            return None
        except (NotFound, PermissionDenied) as e:
            return e

    end = time.monotonic() + wait
    while True:
        with ThreadPoolExecutor(max_workers=8) as pool:
            errors = list(pool.map(missing, jobs))
        left = [(j, e) for j, e in zip(jobs, errors, strict=True) if e]
        if not left:
            return
        if time.monotonic() >= end:
            raise SystemExit(
                f"Knowledge Catalog still does not show {len(left)} of the new entries. "
                f"Run this command again in a few minutes. Last answer: {left[0][1]}"
            )
        log(
            f"  waiting for Knowledge Catalog to register {len(left)} new entries (it can take 5 minutes or more)"
        )
        jobs = [j for j, _ in left]
        time.sleep(pause)


def write_overviews(s: Settings, number: str, gname: str, spec: dict) -> None:
    """Overviews on the glossary, its categories, its terms and the warehouse tables,
    the owner of each term and the calculation rule of the metrics."""
    from google.api_core.exceptions import AlreadyExists, NotFound, PermissionDenied
    from google.cloud import dataplex_v1 as dp

    catalog = dp.CatalogServiceClient()
    models = _models(s.dataset)
    terms_group = f"projects/{number}/locations/{s.glossary_location}/entryGroups/@dataplex/entries"
    try:
        catalog.create_aspect_type(
            parent=f"projects/{number}/locations/global",
            aspect_type_id=RULE_TYPE_ID,
            aspect_type=_rule_type(dp),
        ).result()
    except AlreadyExists:
        pass

    def overview(content: str) -> dict:
        return {OVERVIEW_KEY: {"content": content}}

    jobs = [(f"{terms_group}/{gname}", overview(f"<p>{_h(spec['glossary']['overview'])}</p>"))]
    for cid, c in spec["categories"].items():
        jobs.append((f"{terms_group}/{gname}/categories/{cid}", overview(f"<p>{_h(c['overview'])}</p>")))
    ruled = 0
    for tid, t in spec["terms"].items():
        aspects = overview(term_overview(tid, spec, models))
        owner = spec["categories"][t["category"]]["owner"]
        aspects[CONTACTS_KEY] = {"identities": [{"role": "owner", "name": owner}]}
        if rule := calculation_rule(t, models):
            aspects[f"{number}.global.{RULE_TYPE_ID}"] = {"metrics": rule}
            ruled += 1
        jobs.append((f"{terms_group}/{gname}/terms/{tid}", aspects))
    _set_when_registered(catalog, jobs)
    log(f"  overviews on the glossary, {len(spec['categories'])} categories and {len(spec['terms'])} terms")
    log(f"  calculation rules on {ruled} terms, an owner on every term")

    sch = schema()
    group = f"projects/{number}/locations/{s.catalog_location}/entryGroups/@bigquery/entries"

    def table(name: str) -> bool:
        entry = f"{group}/bigquery.googleapis.com/projects/{s.project}/datasets/{s.dataset}/tables/{name}"
        try:
            _set_aspects(catalog, entry, overview(table_overview(name, sch, spec, models)))
            return True
        except NotFound, PermissionDenied:  # 403 "or it may not exist" is also a missing entry
            log(f"  {name}: not in Knowledge Catalog yet (run Task 9 first, or again in a minute)")
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        done = sum(pool.map(table, sch["tables"]))
    log(f"  overviews on {done} tables")


# --- data agent ---------------------------------------------------------------


def inline_params(sql: str, params: list[tuple[str, str, list]]) -> str:
    """Writes the query parameters into the SQL as literals, for a verified query."""
    for name, typ, values in params:
        if typ == "INT64":
            lit = "[" + ", ".join(str(int(v)) for v in values) + "]"
        else:
            lit = (
                "["
                + ", ".join("'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'" for v in values)
                + "]"
            )
        sql = sql.replace(f"@{name}", lit)
    return sql


def verified_queries(catalog) -> list[tuple[str, str]]:
    """(question, SQL) pairs compiled from the dashboards by the semantic layer, so the
    data agent and the dashboards compute every metric the same way."""
    out = []
    for d in catalog.dashboards.values():
        defaults = {f.dimension: f.default for f in d.filters if f.default}
        for c in d.charts:
            m = catalog.model(c.model)
            q = m.compile(c.request(defaults, m))
            when = " in " + ", ".join(v for vs in defaults.values() for v in vs) if defaults else ""
            out.append((f"{c.title}{when}", inline_params(q.sql, q.params)))
    for m in catalog.models.values():
        for question, req in m.examples:
            q = m.compile(req)
            out.append((question, inline_params(q.sql, q.params)))
    return out


def agent_instruction(catalog) -> str:
    """The data agent's system instruction, in the YAML layout its documentation
    recommends: persona, default aggregations, join rules and extra notes."""
    metrics = []
    for m in catalog.models.values():
        for mid, mt in m.metrics.items():
            metrics.append(f"{mt.label} ({mid}): {mt.description or ''} {mt.notes}".strip())
    relationships = []
    for r in schema().get("relationships", []):
        (lt, lc), (rt, rc) = r["from"].split("."), r["to"].split(".")
        rel = {
            "name": f"{lt}_{rt}_{lc}",
            "relationship_type": "many-to-one",
            "join_type": r.get("join", "inner"),
            "left_table": lt,
            "right_table": rt,
            "relationship_columns": [{"left_column": lc, "right_column": rc}],
        }
        if r.get("note"):
            rel["description"] = r["note"]
        relationships.append(rel)
    doc = {
        "system_instruction": (
            "You answer business questions about Maré, a fictional omnichannel retailer in Brazil "
            "(48 stores, a website and an app), with data from January 2024 to November 2026. "
            "Amounts are in BRL: write money as R$ (for example R$ 1.234,56 in Portuguese, R$ 1,234.56 in English), never $. "
            "Answer in the language of the question, briefly, and say which "
            "metrics, period and filters you used."
        ),
        "tables": [
            {
                "table": {
                    "name": "fct_sales",
                    "fields": [
                        {"field": {"name": c, "aggregations": "sum"}}
                        for c in [
                            "quantity",
                            "gross_amount",
                            "discount_amount",
                            "net_amount",
                            "cost_amount",
                            "returned_quantity",
                            "refund_amount",
                        ]
                    ],
                }
            }
        ],
        "relationships": [{"relationship": r} for r in relationships],
        "additional_descriptions": [
            {
                "text": "Compute metrics exactly as the example queries do. The official definitions: "
                + " ".join(f"{x}." for x in metrics)
            },
            {
                "text": "There are two regions: dim_store.region is where the store is (Online for the "
                "website and app); dim_customer.region is where the customer lives and online orders "
                "are delivered. For delivery or online questions, group by the customer's region."
            },
            {
                "text": "Returns arrive 2 to 22 days after a sale, so sales from about 2026-11-09 on still "
                "have few returns: leave them out, or say so, when you compare return rates."
            },
            {
                "text": "Physical stores have store_id >= 100. 2026 has data only until November: "
                "compare it with January to November of 2025."
            },
            {
                "text": "Always filter fct_sales and fct_nps on date_key (fct_inventory_weekly on "
                "week_start) for the period asked: they are partitioned by it, so the query reads less."
            },
        ],
    }
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def table_context(s: Settings):
    """Each table with its description and every column's description, plus the
    glossary synonyms of the columns a term links to (structured context)."""
    from google.cloud import geminidataanalytics_v1 as gda

    synonyms: dict[str, list[str]] = {}
    for t in glossary()["terms"].values():
        for link in t.get("links", []):
            synonyms.setdefault(link, []).extend([t["display_name"], *t.get("synonyms", [])])
    out = []
    for name, t in schema()["tables"].items():
        fields = [
            gda.Field(name=c, description=str(d), synonyms=synonyms.get(f"{name}.{c}", []))
            for c, d in t["columns"].items()
        ]
        out.append(
            gda.BigQueryTableReference(
                project_id=s.project,
                dataset_id=s.dataset,
                table_id=name,
                schema=gda.Schema(description=t["description"].strip(), fields=fields),
            )
        )
    return out


def _agent_ids(client, parent: str) -> tuple[list[str], set[str]]:
    """Our data agents in `parent`: (live names, every id taken). A deleted data agent
    keeps its id for 30 days (soft delete), so after `clean` the next one needs a new id."""
    from google.cloud import geminidataanalytics_v1 as gda

    live, taken = [], set()
    for a in client.list_data_agents(request=gda.ListDataAgentsRequest(parent=parent, show_deleted=True)):
        id_ = a.name.rsplit("/", 1)[1]
        if id_ == AGENT_ID or id_.startswith(AGENT_ID + "-"):
            taken.add(id_)
            if not a.delete_time:
                live.append(a.name)
    return live, taken


def agent_name(s: Settings) -> None:
    from google.cloud import geminidataanalytics_v1 as gda

    live, _ = _agent_ids(gda.DataAgentServiceClient(), f"projects/{s.project}/locations/{s.agent_location}")
    if not live:
        raise SystemExit("no data agent yet: run `mirante dw agent`")
    print(live[0])  # stdout, so a shell can capture it


def create_agent(s: Settings) -> str:
    from google.cloud import geminidataanalytics_v1 as gda

    from .__main__ import build_catalog

    catalog = build_catalog(str(ROOT / "models"), str(ROOT / "dashboards"), source="sample")
    terms = glossary()["terms"]
    context = gda.Context(
        system_instruction=agent_instruction(catalog),
        datasource_references=gda.DatasourceReferences(
            bq=gda.BigQueryTableReferences(table_references=table_context(s))
        ),
        example_queries=[
            gda.ExampleQuery(natural_language_question=q, sql_query=sql)
            for q, sql in verified_queries(catalog)
        ],
        glossary_terms=[
            gda.GlossaryTerm(
                display_name=t["display_name"], description=full_description(t), labels=t.get("synonyms", [])
            )
            for t in terms.values()
        ],
        options=gda.ConversationOptions(
            datasource=gda.DatasourceOptions(big_query_max_billed_bytes=5 * 2**30),
        ),
    )
    agent = gda.DataAgent(
        display_name="Maré retail analyst",
        description="Answers questions about the Maré retail workshop warehouse.",
        labels={"purpose": "workshop"},
        data_analytics_agent=gda.DataAnalyticsAgent(published_context=context, staging_context=context),
    )
    client = gda.DataAgentServiceClient()
    parent = f"projects/{s.project}/locations/{s.agent_location}"
    live, taken = _agent_ids(client, parent)
    if live:
        name = agent.name = live[0]
        client.update_data_agent(
            data_agent=agent,
            update_mask={"paths": ["display_name", "description", "labels", "data_analytics_agent"]},
        ).result()
        log(f"  updated data agent {name}")
    else:
        agent_id, n = AGENT_ID, 1
        while agent_id in taken:  # a deleted agent keeps its id for 30 days
            n += 1
            agent_id = f"{AGENT_ID}-{n}"
        name = f"{parent}/dataAgents/{agent_id}"
        client.create_data_agent(parent=parent, data_agent_id=agent_id, data_agent=agent).result()
        log(f"  created data agent {name}")
    log(f"  {len(context.example_queries)} verified queries, {len(context.glossary_terms)} glossary terms")
    log(f"  use it in the app: export MIRANTE_DATA_AGENT={name}")
    return name


# --- profile -----------------------------------------------------------------

PROFILED = {"fct_sales": 10.0, "fct_nps": 100.0, "fct_inventory_weekly": 100.0}  # sampling percent


def _scan_id(table: str) -> str:
    return _slug(f"mirante-profile-{table}").replace("_", "-")


def profile(s: Settings) -> None:
    """Data profile scans: null share, distinct values, ranges and top values of
    each column, published to the table's page in Knowledge Catalog and BigQuery."""
    from google.api_core.exceptions import AlreadyExists
    from google.cloud import dataplex_v1 as dp

    client = dp.DataScanServiceClient()
    parent = f"projects/{s.project}/locations/{s.scan_location}"
    jobs = {}
    for table, pct in PROFILED.items():
        name = f"{parent}/dataScans/{_scan_id(table)}"
        scan = dp.DataScan(
            display_name=f"Profile {table}",
            labels={"purpose": "workshop"},
            data=dp.DataSource(
                resource=f"//bigquery.googleapis.com/projects/{s.project}/datasets/{s.dataset}/tables/{table}"
            ),
            data_profile_spec=dp.DataProfileSpec(sampling_percent=pct, catalog_publishing_enabled=True),
            execution_spec=dp.DataScan.ExecutionSpec(trigger=dp.Trigger(on_demand=dp.Trigger.OnDemand())),
        )
        try:
            client.create_data_scan(parent=parent, data_scan=scan, data_scan_id=_scan_id(table)).result()
            log(f"  created scan {_scan_id(table)} ({pct:g}% sample)")
        except AlreadyExists:
            log(f"  scan {_scan_id(table)} exists")
        jobs[table] = client.run_data_scan(name=name).job.name
    pending = dict(jobs)
    while pending:
        time.sleep(10)
        for table, job_name in list(pending.items()):
            job = client.get_data_scan_job(
                request=dp.GetDataScanJobRequest(
                    name=job_name, view=dp.GetDataScanJobRequest.DataScanJobView.FULL
                )
            )
            if job.state in (job.State.SUCCEEDED, job.State.FAILED, job.State.CANCELLED):
                del pending[table]
                fields = len(job.data_profile_result.profile.fields) if job.data_profile_result else 0
                log(f"  {table}: {job.state.name.lower()}, {fields} columns profiled {job.message}".rstrip())


# --- clean -------------------------------------------------------------------


def clean(s: Settings) -> None:
    """Deletes what `all` created, in reverse order. Missing pieces are skipped."""
    from google.api_core.exceptions import NotFound
    from google.cloud import bigquery
    from google.cloud import dataplex_v1 as dp
    from google.cloud import geminidataanalytics_v1 as gda

    def gone(what: str, fn, *args, **kw) -> None:
        try:
            r = fn(*args, **kw)
            if hasattr(r, "result"):
                r.result()
            log(f"  deleted {what}")
        except NotFound:
            log(f"  {what}: not found")

    scans = dp.DataScanServiceClient()
    for table in PROFILED:
        name = f"projects/{s.project}/locations/{s.scan_location}/dataScans/{_scan_id(table)}"
        gone(f"profile scan {table}", scans.delete_data_scan, name=name)
    agents = gda.DataAgentServiceClient()
    live, _ = _agent_ids(agents, f"projects/{s.project}/locations/{s.agent_location}")
    for name in live:
        gone(f"data agent {name.rsplit('/', 1)[1]}", agents.delete_data_agent, name=name)
    if not live:
        log(f"  data agent {AGENT_ID}: not found")
    spec = glossary()
    number = _project_number(s)
    gname = f"projects/{number}/locations/{s.glossary_location}/glossaries/{spec['glossary']['id']}"
    group = f"projects/{number}/locations/{s.catalog_location}/entryGroups/@bigquery"
    catalog, client = dp.CatalogServiceClient(), dp.BusinessGlossaryServiceClient()
    terms_group = f"projects/{number}/locations/{s.glossary_location}/entryGroups/@dataplex"
    for tid, t in spec["terms"].items():
        for target in t.get("links", []):
            table, column = target.split(".")
            name = f"{group}/entryLinks/{_slug(f'{tid}-{table}-{column}')}"
            gone(f"link {tid} -> {target}", catalog.delete_entry_link, name=name)
        for other in t.get("related", []):
            name = f"{terms_group}/entryLinks/{_slug(f'rel-{tid}-{other}')}"
            gone(f"related {tid} -> {other}", catalog.delete_entry_link, name=name)
        gone(f"term {tid}", client.delete_glossary_term, name=f"{gname}/terms/{tid}")
    for cid in spec["categories"]:
        gone(f"category {cid}", client.delete_glossary_category, name=f"{gname}/categories/{cid}")
    gone(f"glossary {spec['glossary']['id']}", client.delete_glossary, name=gname)
    rule_type = f"projects/{number}/locations/global/aspectTypes/{RULE_TYPE_ID}"
    gone(f"aspect type {RULE_TYPE_ID}", catalog.delete_aspect_type, name=rule_type)
    bigquery.Client(project=s.project).delete_dataset(
        f"{s.project}.{s.dataset}", delete_contents=True, not_found_ok=True
    )
    log(f"  deleted dataset {s.project}.{s.dataset}")


# --- cost ---------------------------------------------------------------------


def cost(s: Settings) -> None:
    from google.cloud import bigquery

    client = bigquery.Client(project=s.project, location=s.location)
    total = 0
    for t in client.list_tables(f"{s.project}.{s.dataset}"):
        table = client.get_table(t)
        total += table.num_bytes or 0
        log(f"  {table.table_id:<22} {table.num_rows or 0:>12,} rows  {_gib(table.num_bytes)}")
    # Active logical storage is about US$0.02 per GiB per month (first 10 GiB free).
    log(f"stored {_gib(total)}, about US$ {total / 2**30 * 0.02:.2f} per month")


def status(s: Settings) -> None:
    """What the build, the glossary and the agent left in the project; reads only."""
    from google.api_core.exceptions import NotFound
    from google.cloud import bigquery
    from google.cloud import dataplex_v1 as dp
    from google.cloud import geminidataanalytics_v1 as gda

    client = bigquery.Client(project=s.project, location=s.location)
    expected = sorted(
        re.search(r"TABLE `\$\{dataset\}\.(\w+)`", f.read_text()).group(1)
        for f in (WAREHOUSE / "sql").glob("[0-9][0-9]_*.sql")
        if not f.name.startswith("00_")
    )
    print(f"warehouse {s.project}.{s.dataset}")
    for table in expected:
        try:
            rows = client.get_table(f"{s.project}.{s.dataset}.{table}").num_rows
            print(f"  {table:<22} {rows:>12,} rows")
        except NotFound:
            print(f"  {table:<22} not created yet (Task 9)")
    spec = glossary()
    gname = (
        f"projects/{_project_number(s)}/locations/{s.glossary_location}/glossaries/{spec['glossary']['id']}"
    )
    try:
        terms = sum(1 for _ in dp.BusinessGlossaryServiceClient().list_glossary_terms(parent=gname))
        print(f"glossary {spec['glossary']['id']}: {terms} terms")
    except NotFound:
        print(f"glossary {spec['glossary']['id']}: not created yet (Task 11)")
    live, _ = _agent_ids(gda.DataAgentServiceClient(), f"projects/{s.project}/locations/{s.agent_location}")
    print(f"data agent: {live[0] if live else 'not created yet (Task 12)'}")


def main(args: list[str]) -> None:
    steps = {
        "build": build,
        "describe": describe,
        "glossary": create_glossary,
        "agent": create_agent,
        "profile": profile,
        "cost": cost,
        "status": status,
    }
    if args and args[0] == "agent-name":
        agent_name(Settings())
        return
    if args and args[0] == "clean":
        if "--yes" not in args:
            raise SystemExit(
                "this deletes the data agent, the glossary and the dataset: run `mirante dw clean --yes`"
            )
        clean(Settings())
        return
    if not args or args[0] not in [*steps, "all"]:
        raise SystemExit(__doc__)
    s = Settings()
    for step in ["build", "glossary", "agent", "cost"] if args[0] == "all" else [args[0]]:
        t0 = time.monotonic()
        log(f"== {step}")
        steps[step](s)
        log(f"== {step} done in {_clock(time.monotonic() - t0)}")
