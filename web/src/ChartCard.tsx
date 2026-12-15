import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Chart, type Filters, type Model, type QueryResult, type Step } from "./api";
import { buildOption, themeColors, tidy } from "./chart";
import { allOf, chartQuestions, dimensionOf, memberQuestions, nextDimensions } from "./drill";
import { EChart } from "./EChart";
import { formatKpi, formatValue } from "./format";
import { MemberMenu } from "./MemberMenu";

interface Props {
  dashboard: string;
  chart: Chart;
  model: Model;
  filters: Filters;
  drill: Step[];
  onDrill: (drill: Step[]) => void;
  onFilter: (dimension: string, member: string | null) => void;
  /** What the card can do with the chat; undefined when the agent is off. */
  chat?: { busy: boolean; open: (chart: Chart, member?: string) => void; ask: (chart: Chart, question: string, member?: string) => void };
}

type Pick = { member: string; value: unknown; anchor: DOMRect; from: HTMLElement };

export function ChartCard({ dashboard, chart, model, filters, drill, onDrill, onFilter, chat }: Props) {
  const [res, setRes] = useState<QueryResult | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<"chart" | "table" | "sql">("chart");
  const [loading, setLoading] = useState(true);
  const [pick, setPick] = useState<Pick | null>(null); // the member whose menu is open
  const title = useRef<HTMLHeadingElement>(null);
  const here = useRef<HTMLSpanElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    let live = true;
    setError("");
    setPick(null);
    setLoading(true); // the old numbers stay, dimmed, until the new ones arrive
    api.chart(dashboard, chart.id, filters, drill).then(
      (r) => {
        if (live) { setRes(tidy(r, r.columns.filter((c) => !(c in model.metrics)).length)); setLoading(false); }
      },
      (e: Error) => {
        if (live) { setError(e.message); setRes(null); setLoading(false); }
      },
    );
    return () => {
      live = false; // a newer click or filter: its answer wins, whatever arrives first
    };
  }, [dashboard, chart.id, filters, drill]);

  // The button that was pressed to move is gone: the focus goes to where we are now.
  useEffect(() => {
    if (moved.current) (here.current ?? title.current)?.focus({ preventScroll: true });
    moved.current = false;
  }, [drill]);

  const type = res?.type ?? chart.type;
  const option = useMemo(
    () => (res && (res.type === "bar" || res.type === "line") ? buildOption({ ...chart, type: res.type }, model, res, themeColors()) : null),
    [res, chart, model],
  );

  const dimension = dimensionOf(chart, drill);
  const label = (id: string) => model.metrics[id]?.label ?? model.dimensions[id]?.label ?? id;
  // While new numbers load, the old ones on screen do not belong to the current drill: no clicks.
  const onPick = dimension && !loading
    ? (row: number, anchor: DOMRect, from: HTMLElement) => {
        const [member, value] = res?.rows[row] ?? [];
        if (member !== null && member !== undefined) setPick({ member: String(member), value, anchor, from });
      }
    : undefined;
  const close = useCallback((back: boolean) => {
    if (back) pick?.from.focus({ preventScroll: true });
    setPick(null);
  }, [pick]);
  const go = (steps: Step[]) => {
    moved.current = true;
    onDrill(steps);
  };

  const canToggle = chart.type === "bar" || chart.type === "line";
  const path = [...drill.map((s) => s.member), ...(drill.length ? [`by ${label(dimension!).toLowerCase()}`] : [])];
  const questions = chat ? chartQuestions(chart).slice(0, 2) : [];
  return (
    <section className={loading && res ? "card refreshing" : "card"} style={{ gridColumn: `span ${chart.width}` }} aria-busy={loading}>
      {chart.type !== "kpi" && (
        <header className="card-head">
          <h2 ref={title} tabIndex={-1}>{chart.title}</h2>
          <div className="card-actions">
            {canToggle && (
              <button className="ghost" onClick={() => setView(view === "table" ? "chart" : "table")}>
                {view === "table" ? "Show chart" : "Show table"}
              </button>
            )}
            <button className="ghost" onClick={() => setView(view === "sql" ? "chart" : "sql")}>
              {view === "sql" ? "Hide SQL" : "SQL"}
            </button>
            {chat && <button className="primary small" onClick={() => chat.open(chart)}>Ask</button>}
          </div>
        </header>
      )}
      {drill.length > 0 && (
        <nav className="crumbs" aria-label="Drill-down path">
          <button className="crumb" onClick={() => go([])}>{allOf(label(chart.dimensions![0]))}</button>
          {drill.slice(0, -1).map((s, i) => <button key={i} className="crumb" onClick={() => go(drill.slice(0, i + 1))}>{s.member}</button>)}
          <span ref={here} tabIndex={-1} aria-current="location"><strong>{drill.at(-1)!.member}</strong> by {label(dimension!).toLowerCase()}</span>
        </nav>
      )}
      {error && <p className="error">{error}</p>}
      {!res && !error && <p className="muted">Loading…</p>}
      {res && view === "sql" && <pre className="sql">{res.sql}</pre>}
      {res && view !== "sql" && type === "kpi" && <Kpis res={res} model={model} />}
      {res && view !== "sql" && type !== "kpi" && res.rows.length === 0 && <p className="muted">No data here with these filters.</p>}
      {res && view !== "sql" && (type === "table" || view === "table") && res.rows.length > 0 && <Table res={res} model={model} onPick={onPick} picked={pick?.member} />}
      {res && view === "chart" && option && res.rows.length > 0 && (
        <EChart option={option} onPick={onPick} height={type === "bar" ? Math.max(260, 40 + 26 * res.rows.length) : undefined}
          label={`${[chart.title, ...path].join(", ")}, as a ${type} chart.${dimension ? " To explore it with the keyboard, use Show table." : ""}`} />
      )}
      {res?.cut && view !== "sql" && <p className="muted small">Showing the first {res.rows.length} only.</p>}
      {!!res?.ignored?.length && <p className="muted small">Not filtered by {res.ignored.map(label).join(", ")}: this data does not have it.</p>}
      {questions.length > 0 && (
        <div className="questions">
          {questions.map((q) => <button key={q} className="question" disabled={chat!.busy} onClick={() => chat!.ask(chart, q)}>{q}</button>)}
        </div>
      )}
      {pick && (
        <MemberMenu anchor={pick.anchor} member={pick.member} dimension={label(dimension!)} busy={!!chat?.busy}
          value={pick.value === null ? "" : formatValue(pick.value, model.metrics[res!.columns[1]]?.format)}
          drills={nextDimensions(chart, drill, filters).map((id) => ({ id, label: label(id) }))}
          questions={chat ? memberQuestions(chart, drill, pick.member, label(res!.columns[1])) : []}
          filtered={!!filters[dimension!]?.includes(pick.member)}
          onDrill={(by) => go([...drill, { member: pick.member, by }])}
          onFilter={() => {
            title.current?.focus({ preventScroll: true });
            onFilter(dimension!, filters[dimension!]?.includes(pick.member) ? null : pick.member);
          }}
          onAsk={(q) => { close(true); chat!.ask(chart, q, pick.member); }}
          onAskOther={chat ? () => { close(false); chat.open(chart, pick.member); } : undefined}
          onClose={close} />
      )}
    </section>
  );
}

function Kpis({ res, model }: { res: QueryResult; model: Model }) {
  const row = res.rows[0] ?? [];
  return (
    <div className="kpis">
      {res.columns.map((c, i) => (
        <div className="kpi" key={c}>
          <span className="kpi-label">{model.metrics[c]?.label ?? c}</span>
          <span className="kpi-value" title={formatValue(row[i], model.metrics[c]?.format)}>{formatKpi(row[i], model.metrics[c]?.format)}</span>
        </div>
      ))}
    </div>
  );
}

interface TableProps { res: QueryResult; model: Model; onPick?: (row: number, anchor: DOMRect, from: HTMLElement) => void; picked?: string }

/** The rows as numbers. With `onPick`, each member is a button: the keyboard's way into a chart. */
export function Table({ res, model, onPick, picked }: TableProps) {
  const label = (c: string) => model.metrics[c]?.label ?? model.dimensions[c]?.label ?? c;
  const pick = (row: number, tr: HTMLElement) => {
    const button = tr.querySelector("button");
    if (button) onPick?.(row, button.getBoundingClientRect(), button);
  };
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{res.columns.map((c) => <th key={c} className={model.metrics[c] ? "num" : ""}>{label(c)}</th>)}</tr>
        </thead>
        <tbody>
          {res.rows.map((r, i) => (
            <tr key={i} className={onPick && r[0] !== null ? "pickable" : undefined} onClick={(e) => pick(i, e.currentTarget)}>
              {r.map((v, j) => {
                const m = model.metrics[res.columns[j]];
                if (j === 0 && onPick && v !== null) {
                  return <td key={j}><button className="member" aria-haspopup="dialog" aria-expanded={picked === String(v)}>{String(v)}</button></td>;
                }
                return <td key={j} className={m ? "num" : ""}>{m ? formatValue(v, m.format) : String(v)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
