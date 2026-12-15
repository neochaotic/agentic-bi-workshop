"""Dashboards written by an agent. The designer agent writes YAML that only names
metrics and dimensions; this module checks it (every chart must compile against
its model) and keeps it as a draft until a person publishes it."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .catalog import Catalog
from .dashboard import ID, Dashboard

log = logging.getLogger("mirante")

MAX_YAML = 20_000
MAX_CHARTS = 12


class DraftError(ValueError):
    """A draft that cannot be saved or published; the message says why."""


def _where(loc: tuple[Any, ...]) -> str:
    # ("charts", 2, "type") -> "charts[2].type"
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def check(text: str, catalog: Catalog, id_: str = "draft") -> tuple[Dashboard | None, list[str]]:
    """Parses and validates a dashboard. Errors name the item, e.g. `charts[2].type: ...`."""
    if len(text) > MAX_YAML:
        return None, [f"the YAML is longer than {MAX_YAML} characters"]
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return None, [f"not valid YAML: {e}"]
    if not isinstance(raw, dict):
        return None, ["the YAML must be a mapping with title, model, filters and charts (or pages)"]
    raw.pop("id", None)
    raw.pop("draft", None)
    try:
        d = Dashboard.model_validate({**raw, "id": id_})
    except ValidationError as e:
        return None, [f"{_where(err['loc'])}: {err['msg']}" for err in e.errors()]
    if not d.charts:
        return None, ["charts: a dashboard needs at least one chart"]
    if len(d.charts) > MAX_CHARTS:
        return None, [f"charts: at most {MAX_CHARTS} charts"]
    try:
        d.validate_against(catalog.models)
    except ValueError as e:
        return None, [str(e)]
    defaults = {f.dimension: f.default for f in d.filters if f.default}
    for c in d.charts:  # with the filters' defaults too, as the page first opens it
        m = catalog.model(c.model)
        try:
            m.compile(c.request(defaults, m))
        except ValueError as e:
            return None, [f"chart {c.id!r} with the default filters: {e}"]
    return d, []


def pages_without_a_chart(d: Dashboard) -> list[str]:
    """Asks the designer agent for a bar or a line on every page: a page of tables
    only is right but hard to read. People may still write such a page by hand."""
    pages = [(p.title, p.charts) for p in d.pages] or [(d.title, d.charts)]
    return [
        f"page {title!r} has no bar or line chart: draw its main comparison as a bar, or its trend as a line"
        for title, charts in pages
        if not any(c.type in ("bar", "line") for c in charts)
    ]


class Drafts:
    """Draft dashboards live in their own folder; publishing moves the file next to
    the published ones. Both folders are read again at start-up."""

    def __init__(self, catalog: Catalog, published: str | Path, drafts: str | Path):
        self.catalog = catalog
        self.published, self.folder = Path(published), Path(drafts)
        # the designer saves (a tool thread) while a person publishes or discards (a
        # request thread): one at a time, so a draft and its published file never cross
        self._lock = threading.Lock()

    def load(self) -> None:
        for f in sorted(self.folder.glob("*.yaml")):
            if f.stem in self.catalog.dashboards:
                continue  # a published dashboard wins
            d, errors = check(f.read_text(), self.catalog, f.stem)
            if d is None:
                log.warning("skipping draft %s: %s", f.name, "; ".join(errors))
                continue
            d.draft = True
            self.catalog.dashboards[d.id] = d

    def save(self, id_: str, text: str) -> tuple[Dashboard | None, list[str]]:
        with self._lock:
            return self._save(id_, text)

    def _save(self, id_: str, text: str) -> tuple[Dashboard | None, list[str]]:
        if not ID.match(id_):
            return None, ["dashboard_id must be snake_case, like returns_overview"]
        current = self.catalog.dashboards.get(id_)
        if current is not None and not current.draft:
            return None, [f"{id_!r} is a published dashboard; pick a new id for the draft"]
        d, errors = check(text, self.catalog, id_)
        if d is None:
            return None, errors
        d.draft = True
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{id_}.yaml").write_text(text if text.endswith("\n") else text + "\n")
        self.catalog.dashboards[id_] = d
        return d, []

    def publish(self, id_: str) -> Dashboard:
        with self._lock:
            try:
                return self._publish(id_)
            except OSError as e:
                raise DraftError(f"could not publish {id_!r}: {e.strerror or e}") from None

    def _publish(self, id_: str) -> Dashboard:
        d = self.catalog.dashboards.get(id_)
        if d is None or not d.draft:
            raise DraftError(f"no draft named {id_!r}")
        src, dst = self.folder / f"{id_}.yaml", self.published / f"{id_}.yaml"
        if dst.exists():
            raise DraftError(f"a published dashboard named {id_!r} already exists")
        src.replace(dst)
        d.draft = False
        return d

    def discard(self, id_: str) -> None:
        with self._lock:
            self._discard(id_)

    def _discard(self, id_: str) -> None:
        d = self.catalog.dashboards.get(id_)
        if d is None or not d.draft:
            raise DraftError(f"no draft named {id_!r}")
        (self.folder / f"{id_}.yaml").unlink(missing_ok=True)
        del self.catalog.dashboards[id_]
