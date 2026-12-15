import { useEffect, useMemo, useState } from "react";
import { api, type Chart, type Filters, type Model, type QueryResult } from "./api";
import { buildOption, themeColors } from "./chart";
import { EChart } from "./EChart";
import { formatKpi, formatValue } from "./format";

interface Props {
  dashboard: string;
  chart: Chart;
  model: Model;
  filters: Filters;
  onAsk?: (chart: Chart) => void;
}

export function ChartCard({ dashboard, chart, model, filters, onAsk }: Props) {
  const [res, setRes] = useState<QueryResult | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<"chart" | "table" | "sql">("chart");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    setError("");
    setLoading(true); // the old numbers stay, dimmed, until the new ones arrive
    api.chart(dashboard, chart.id, filters).then(
      (r) => {
        if (live) { setRes(r); setLoading(false); }
      },
      (e: Error) => {
        // never leave the numbers of the previous filters on screen under an error
        if (live) { setRes(null); setError(e.message); setLoading(false); }
      },
    );
    return () => {
      live = false;
    };
  }, [dashboard, chart.id, filters]);

  const option = useMemo(
    () => (res && (chart.type === "bar" || chart.type === "line") ? buildOption(chart, model, res, themeColors()) : null),
    [res, chart, model],
  );

  const canToggle = chart.type === "bar" || chart.type === "line";
  return (
    <section className={loading && res ? "card refreshing" : "card"} style={{ gridColumn: `span ${chart.width}` }} aria-busy={loading}>
      {chart.type !== "kpi" && (
        <header className="card-head">
          <h2>{chart.title}</h2>
          <div className="card-actions">
            {canToggle && (
              <button className="ghost" onClick={() => setView(view === "table" ? "chart" : "table")}>
                {view === "table" ? "Show chart" : "Show table"}
              </button>
            )}
            <button className="ghost" onClick={() => setView(view === "sql" ? "chart" : "sql")}>
              {view === "sql" ? "Hide SQL" : "SQL"}
            </button>
            {onAsk && <button className="primary small" onClick={() => onAsk(chart)}>Ask</button>}
          </div>
        </header>
      )}
      {error && <p className="error">{error}</p>}
      {!res && !error && <p className="muted">Loading…</p>}
      {res && res.ignored_filters && res.ignored_filters.length > 0 && (
        <p className="muted small not-filtered">
          Not filtered by {res.ignored_filters.map((d) => model.dimensions[d]?.label ?? d).join(", ")}: this data has no such field.
        </p>
      )}
      {res && res.rows.length === 0 && <p className="muted">No data for these filters.</p>}
      {res && view === "sql" && <pre className="sql">{res.sql}</pre>}
      {res && view !== "sql" && chart.type === "kpi" && <Kpis res={res} model={model} />}
      {res && view !== "sql" && (chart.type === "table" || view === "table") && <Table res={res} model={model} />}
      {res && res.rows.length > 0 && view === "chart" && option && (
        <EChart option={option} label={`${chart.title}, as a ${chart.type} chart`}
          height={chart.type === "bar" ? Math.max(260, 40 + 26 * res.rows.length) : undefined} />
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

export function Table({ res, model }: { res: QueryResult; model: Model }) {
  const label = (c: string) => model.metrics[c]?.label ?? model.dimensions[c]?.label ?? c;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{res.columns.map((c) => <th key={c} className={model.metrics[c] ? "num" : ""}>{label(c)}</th>)}</tr>
        </thead>
        <tbody>
          {res.rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => {
                const m = model.metrics[res.columns[j]];
                return <td key={j} className={m ? "num" : ""}>{m ? formatValue(v, m.format) : (v ?? "(none)").toString()}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
