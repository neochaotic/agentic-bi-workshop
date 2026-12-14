import { useEffect, useMemo, useState } from "react";
import { api, type Chart, type Dashboard, type Filters, type Info, type Model } from "./api";
import { ChartCard } from "./ChartCard";
import { Chat } from "./Chat";

export function App() {
  const [info, setInfo] = useState<Info | null>(null);
  const [model, setModel] = useState<Model | null>(null);
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [filters, setFilters] = useState<Filters>({});
  const [askChart, setAskChart] = useState<Chart | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.info(), api.model(), api.dashboards()])
      .then(async ([i, m, list]) => {
        setInfo(i);
        setModel(m);
        if (list.length === 0) throw new Error("No dashboards found in dashboards/");
        const d = await api.dashboard(list[0].id);
        setDash(d);
        setFilters(Object.fromEntries(d.filters.map((f) => [f.dimension, f.default ?? []])));
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <p className="error page">{error}</p>;
  if (!info || !model || !dash) return <p className="muted page">Loading…</p>;

  return (
    <>
      <header className="top">
        <div className="brand">
          <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
            <circle cx="14" cy="14" r="12" fill="none" stroke="var(--accent)" strokeWidth="2.5" />
            <path d="M8 17 L12.5 12.5 L16 15.5 L21 9.5" fill="none" stroke="var(--header-text)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="brand-name">Mirante BI</span>
          <span className="badge">workshop</span>
        </div>
        <span className="source">data: {info.source}</span>
      </header>
      <div className="layout">
        <main className="main">
          <div className="title-row">
            <div>
              <h1>{dash.title}</h1>
              {dash.question && <p className="muted">{dash.question}</p>}
            </div>
            <FilterBar dash={dash} model={model} filters={filters} onChange={setFilters} />
          </div>
          <div className="grid">
            {dash.charts.map((c) => (
              <ChartCard key={c.id} dashboard={dash.id} chart={c} model={model} filters={filters}
                onAsk={info.agent || info.data_agent ? setAskChart : undefined} />
            ))}
          </div>
        </main>
        <Chat info={info} questions={model.questions} dashboard={dash.id} filters={filters} chart={askChart} onClearChart={() => setAskChart(null)} />
      </div>
    </>
  );
}

function FilterBar({ dash, model, filters, onChange }: { dash: Dashboard; model: Model; filters: Filters; onChange: (f: Filters) => void }) {
  return (
    <div className="filters">
      {dash.filters.map((f) => (
        <FilterSelect key={f.dimension} id={f.dimension} label={f.label || model.dimensions[f.dimension]?.label}
          value={filters[f.dimension]?.[0] ?? ""}
          onChange={(v) => onChange({ ...filters, [f.dimension]: v ? [v] : [] })} />
      ))}
    </div>
  );
}

function FilterSelect({ id, label, value, onChange }: { id: string; label: string; value: string; onChange: (v: string) => void }) {
  const [values, setValues] = useState<string[]>([]);
  useEffect(() => {
    api.values(id).then((vs) => setValues(vs.map(String)), () => setValues([]));
  }, [id]);
  const options = useMemo(() => (value && !values.includes(value) ? [value, ...values] : values), [value, values]);
  return (
    <label className="filter">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {options.map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    </label>
  );
}
