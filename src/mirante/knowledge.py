"""Reads business terms back from Knowledge Catalog, so the app and the agent
explain a number with the same words, owner and rule people see in the console.

`mirante dw glossary` writes the glossary; this module only reads it, live. An
edit made in the console shows up here within a minute, without a deploy. On
the sample source, or if the catalog cannot be read, the same terms come from
warehouse/glossary.yaml and say so in `source`."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from . import dw
from .semantic import Model

log = logging.getLogger("mirante")
CATALOG = "Knowledge Catalog"
FILE = "warehouse/glossary.yaml"
FRESH = 60  # seconds a term stays in memory


class Rule(BaseModel):
    metric: str  # model.metric
    label: str = ""
    formula: str
    unit: str = ""


class Term(BaseModel):
    id: str
    name: str
    definition: str
    owner: str = ""
    rules: list[Rule] = []
    columns: list[str] = []  # table.column, where the warehouse holds it
    source: str
    url: str = ""  # its page in the console
    # Set when the catalog and the semantic layer disagree on a formula.
    warning: str = ""


# What a reader returns for a term: name, definition, owner, rules, url.
Reader = Callable[[str], dict[str, Any]]


class Knowledge:
    def __init__(self, models: dict[str, Model], read: Reader | None = None):
        self.models = models
        self.spec = dw.glossary()
        self.read = read
        self._cache: dict[str, tuple[float, Term]] = {}
        self._ids: dict[str, str] = {}
        for tid, t in self.spec["terms"].items():
            names = [tid, t["display_name"], *t.get("synonyms", [])]
            for ref in t.get("semantic", []):
                model, item = ref.split(".")
                m = models[model].metrics.get(item) or models[model].dimensions.get(item)
                names += [ref, item, *([m.label] if m else [])]
            for n in names:
                self._ids.setdefault(_key(n), tid)

    def find(self, text: str) -> str | None:
        """The term id for a name, a synonym, or a metric or dimension id."""
        return self._ids.get(_key(text))

    def explained(self) -> list[str]:
        """The metric and dimension ids that have a term."""
        ids = {i for m in self.models.values() for i in (*m.metrics, *m.dimensions)}
        return sorted(i for i in ids if self.find(i))

    def names(self) -> list[str]:
        return [t["display_name"] for t in self.spec["terms"].values()]

    def term(self, text: str) -> Term | None:
        """The term, from the catalog when it can be read. Blocks: call it in a thread."""
        tid = self.find(text)
        if tid is None:
            return None
        at, cached = self._cache.get(tid, (0.0, None))
        if cached and time.monotonic() - at < FRESH:
            return cached
        term = self._from_file(tid)
        if self.read:
            try:
                term = self._from_catalog(term, self.read(tid))
            except Exception as e:  # noqa: BLE001  no permission, no glossary yet, network: the file still answers
                log.warning("Knowledge Catalog: cannot read the term %s: %s", tid, str(e)[:200])
        self._cache[tid] = (time.monotonic(), term)
        return term

    def _label(self, ref: str) -> str:
        model, _, item = ref.partition(".")
        m = self.models[model].metrics.get(item) if model in self.models else None
        return m.label if m else ref

    def _from_file(self, tid: str) -> Term:
        t = self.spec["terms"][tid]
        rules = dw.calculation_rule(t, self.models)
        return Term(
            id=tid,
            name=t["display_name"],
            definition=dw.full_description(t),
            owner=self.spec["categories"][t["category"]]["owner"],
            rules=[
                Rule(metric=r["metric"], label=self._label(r["metric"]), formula=r["formula"], unit=r["unit"])
                for r in rules
            ],
            columns=t.get("links", []),
            source=FILE,
        )

    def _from_catalog(self, file: Term, live: dict[str, Any]) -> Term:
        rules = [Rule(**{**r, "label": self._label(r["metric"])}) for r in live.get("rules", [])]
        runs = {r.metric: r.formula for r in file.rules}
        stale = [r.label for r in rules if runs.get(r.metric) != r.formula]
        stale += [r.label for r in file.rules if r.metric not in {x.metric for x in rules}]
        return file.model_copy(
            update={
                "name": live["name"],
                "definition": live["definition"],
                "owner": live.get("owner", ""),
                "rules": rules,
                "url": live.get("url", ""),
                "source": CATALOG,
                "warning": f"The catalog's rule is not the one the app runs for: {', '.join(stale)}. "
                "Run `mirante dw glossary` to publish the current one."
                if stale
                else "",
            }
        )


def _key(text: str) -> str:
    return " ".join(text.casefold().replace("_", " ").replace("-", " ").split())


def catalog_reader(s: dw.Settings) -> Reader:
    """Reads a term's entry and its aspects with one call to Knowledge Catalog."""
    from google.cloud import dataplex_v1 as dp

    client: list[Any] = []  # made on the first read: the app starts without waiting for it

    def read(tid: str) -> dict[str, Any]:
        if not client:
            client[:] = [dp.CatalogServiceClient(), dw._project_number(s)]
        catalog, number = client
        place = f"projects/{number}/locations/{s.glossary_location}"
        glossary = f"{place}/glossaries/{dw.glossary()['glossary']['id']}"
        name = f"{place}/entryGroups/@dataplex/entries/{glossary}/terms/{tid}"
        request = dp.LookupEntryRequest(name=place, entry=name, view=dp.EntryView.ALL)
        e = catalog.lookup_entry(request=request, timeout=10)
        aspects = {k.rsplit(".", 1)[-1]: a.data for k, a in e.aspects.items() if a.data}
        people = aspects.get("contacts", {}).get("identities", [])
        rules = aspects.get(dw.RULE_TYPE_ID, {}).get("metrics", [])
        return {
            "name": e.entry_source.display_name,
            "definition": e.entry_source.description,
            "owner": ", ".join(p["name"] for p in people if p.get("role") == "owner"),
            "rules": [{k: r.get(k, "") for k in ("metric", "formula", "unit")} for r in rules],
            "url": f"https://console.cloud.google.com/dataplex/dp-entries/{name}?project={s.project}",
        }

    return read
