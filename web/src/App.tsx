import { useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { api, type Chart, type Dashboard, type DashboardRef, type Filters, type Info, type Model, type Step } from "./api";
import { PageTabs, pageFromHash, pageOf } from "./PageTabs";
import { ChartCard } from "./ChartCard";
import { Chat, type ChatHandle } from "./Chat";
import { dimensionOf, fitDrill } from "./drill";
import { morph } from "./morph";

const TOP: Step[] = []; // one array, so an undrilled card does not ask again

type Show = (update: () => void, id: string) => void;

/** Shows a dashboard and moves the focus to its tab: the button that opened it may be gone or far away. */
function showTab(update: () => void): HTMLElement {
  flushSync(update);
  const tab = document.querySelector<HTMLElement>(".tab[aria-current]")!;
  tab.focus();
  return tab;
}

export function App() {
  const [info, setInfo] = useState<Info | null>(null);
  const [model, setModel] = useState<Model | null>(null);
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [list, setList] = useState<DashboardRef[]>([]);
  const [filters, setFilters] = useState<Filters>({});
  const [about, setAbout] = useState<{ chart: Chart; member?: string } | null>(null); // what a typed question is about
  const askChart = about?.chart ?? null;
  const setAskChart = (chart: Chart | null, member?: string) => setAbout(chart && { chart, member });
  const [page, setPage] = useState("");
  const [drills, setDrills] = useState<Record<string, Step[]>>({}); // how far down each chart is, by chart id
  const [busy, setBusy] = useState(false); // the agent is answering
  const chat = useRef<ChatHandle>(null);
  const [error, setError] = useState(""); // nothing to show at all: the app cannot start
  const [notice, setNotice] = useState(""); // something failed, the app goes on
  const opening = useRef(0);

  async function open(id?: string, show: Show = (update) => update()) {
    const ticket = ++opening.current; // the last click wins, not the last answer
    const all = await api.dashboards();
    if (all.length === 0) throw new Error("No dashboards found in dashboards/");
    const [wanted, wantedPage] = id ? [id, ""] : pageFromHash(location.hash);
    const d = await api.dashboard(all.some((x) => x.id === wanted) ? wanted : all[0].id);
    if (ticket !== opening.current) return;
    const p = pageOf(d, d.id === wanted ? wantedPage : "");
    history.replaceState(null, "", `#${d.id}${p ? `/${p}` : ""}`); // a link to the page opens this dashboard and tab
    show(() => {
      setList(all);
      setDash(d);
      setPage(p);
      setAskChart(null);
      setDrills({});
      setFilters(Object.fromEntries(d.filters.map((f) => [f.dimension, f.default ?? []])));
    }, d.id);
  }
  const openOrFail = (id?: string, show?: Show) =>
    open(id, show).catch((e: Error) => (dash ? setNotice(e.message) : setError(e.message)));

  // The button in the chat turns into the dashboard's tab, unless the draft is gone and another one opened.
  const openDraft = (id: string, from: HTMLElement) =>
    openOrFail(id, (update, shown) => void (shown === id ? morph(from, () => showTab(update)) : showTab(update)));

  useEffect(() => {
    Promise.all([api.info(), api.model()])
      .then(([i, m]) => {
        setInfo(i);
        setModel(m);
        return open();
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  async function review(action: "publish" | "discard") {
    if (!dash) return;
    try {
      await (action === "publish" ? api.publish(dash.id) : api.discard(dash.id));
      await open(action === "publish" ? dash.id : undefined, showTab);
    } catch (e) {
      // e.g. someone else already published or discarded it: say so, and show what exists now
      setNotice((e as Error).message);
      await open(undefined, showTab).catch(() => {});
    }
  }

  const forgetMember = () => setAbout((a) => a && { chart: a.chart });

  function changeFilters(next: Filters) {
    forgetMember(); // it may not be there any more
    setFilters(next);
    setDrills((ds) => Object.fromEntries((dash?.charts ?? []).map((c) => [c.id, fitDrill(c, ds[c.id] ?? TOP, next)])));
  }

  if (error) return <p className="error page">{error}</p>;
  if (!info || !model || !dash) return <p className="muted page">Loading…</p>;

  const charts = dash.pages?.find((p) => p.id === page)?.charts ?? dash.charts;
  const extra = Object.keys(filters).filter((d) => filters[d].length && !dash.filters.some((f) => f.dimension === d));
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
        <nav className="tabs" aria-label="Dashboards">
          {list.map((d) => (
            <button key={d.id} className="tab" aria-current={d.id === dash.id ? "page" : undefined} onClick={() => void openOrFail(d.id)}>
              <span className="tab-title">{d.title}</span>
              {d.draft && <> <span className="tab-draft">Draft</span></>}
            </button>
          ))}
        </nav>
        <span className="source">data: {info.source}</span>
      </header>
      {info.source === "sample" && (
        <div className="sample-bar" role="note">
          <strong>Made-up numbers.</strong> This run uses the sample source, not BigQuery: every number here is
          invented, so the app works without a cloud account. Do not quote them.
        </div>
      )}
      {notice && (
        <div className="notice" role="alert">
          <span>{notice}</span>
          <button className="link" onClick={() => setNotice("")}>Dismiss</button>
        </div>
      )}
      <div className="layout">
        <main className="main">
          {dash.draft && (
            <div className="draft-bar" role="status">
              <span><strong>Draft</strong> written by the designer agent. Review the charts, then publish it or throw it away.</span>
              <span className="draft-actions">
                <button className="accent" onClick={() => void review("publish")}>Publish</button>
                <button className="link" onClick={() => { if (window.confirm("Throw away this draft? It cannot be undone.")) void review("discard"); }}>Discard</button>
              </span>
            </div>
          )}
          <div className="title-row">
            <div>
              <h1>{dash.title}</h1>
              {dash.question && <p className="muted">{dash.question}</p>}
            </div>
            <FilterBar dash={dash} model={model} filters={filters} onChange={changeFilters} />
          </div>
          {extra.length > 0 && (
            <div className="page-filters" role="group" aria-label="More filters on this dashboard">
              <span className="muted small">Filtered by</span>
              {extra.map((d) => {
                const text = `${model.dimensions[d]?.label ?? d}: ${filters[d].join(", ")}`;
                return <button key={d} className="chip on" aria-label={`Remove the filter ${text}`} onClick={() => changeFilters({ ...filters, [d]: [] })}>{text} <span aria-hidden="true">×</span></button>;
              })}
            </div>
          )}
          <PageTabs dash={dash} page={page} onChange={(p) => {
            setPage(p);
            setDrills({});
            setAskChart(null); // the chart is not on the screen any more
            history.replaceState(null, "", `#${dash.id}/${p}`);
          }} />
          {charts.some((c) => dimensionOf(c, TOP)) && (
            <p className="muted small">Select a bar, a point or a row to split it, filter the page{info.agent && " or ask about it"}.</p>
          )}
          <div className="grid" role={dash.pages?.length ? "tabpanel" : undefined} id={dash.pages?.length ? "page-panel" : undefined}>
            {charts.map((c) => (
              <ChartCard key={`${dash.id}/${c.id}`} dashboard={dash.id} chart={c} model={model} filters={filters}
                drill={drills[c.id] ?? TOP}
                onDrill={(steps) => {
                  setDrills((ds) => ({ ...ds, [c.id]: steps }));
                  if (info.agent) setAskChart(c); // what is typed in the chat next is about what was just opened
                }}
                onFilter={(d, member) => changeFilters({ ...filters, [d]: member === null ? [] : [member] })}
                chat={info.agent ? {
                  busy,
                  open: (chart, member) => { setAskChart(chart, member); chat.current?.focus(); },
                  ask: (chart, question, member) => {
                    setAskChart(chart);
                    chat.current?.ask(question, { chart, drill: drills[chart.id] ?? TOP, member });
                  },
                } : undefined} />
            ))}
          </div>
        </main>
        <Chat ref={chat} info={info} busy={busy} onBusy={setBusy} questions={model.questions} model={model} dashboard={dash.id} filters={filters} chart={askChart} drill={(askChart && drills[askChart.id]) ?? TOP} member={about?.member} onAsked={forgetMember} onClearChart={() => setAskChart(null)} onOpenDashboard={(id, from) => void openDraft(id, from)} />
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
