import { useState, type FormEvent } from "react";
import { api, type Answer, type Chart, type Engine, type Filters, type Info, type QueryResult } from "./api";

interface Message { role: "user" | "model"; text: string; answer?: Answer; error?: boolean; engine: Engine }

interface Props {
  info: Info;
  questions: string[];
  dashboard: string;
  filters: Filters;
  chart: Chart | null;
  onClearChart: () => void;
  onOpenDashboard: (id: string) => void;
}

/** The agent panel. The server keeps the conversation in an ADK session; the browser only names it. */
export function Chat({ info, questions, dashboard, filters, chart, onClearChart, onOpenDashboard }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [sessionId] = useState(() => crypto.randomUUID());
  const [engine, setEngine] = useState<Engine>(info.agent || !info.data_agent ? "semantic" : "bigquery");
  const enabled = engine === "semantic" ? info.agent : info.data_agent;

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setMessages((ms) => [...ms, { role: "user", text: question, engine }]);
    setText("");
    setBusy(true);
    try {
      const answer = await api.ask({ question, session_id: sessionId, dashboard, chart: chart?.id, filters, engine });
      setMessages((ms) => [...ms, { role: "model", text: answer.text, answer, engine }]);
    } catch (e) {
      setMessages((ms) => [...ms, { role: "model", text: (e as Error).message, error: true, engine }]);
    } finally {
      setBusy(false);
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const suggestions = chart?.ask?.length ? chart.ask : questions.slice(0, 3);

  return (
    <aside className="chat" aria-label="Ask the data">
      <header className="chat-head">
        <div>
          <h2>Ask the data</h2>
          <p className="muted small">The agent uses the same metrics as the dashboard</p>
        </div>
        <span className={enabled ? "dot on" : "dot"} title={enabled ? (engine === "semantic" ? info.agent_model : "BigQuery data agent") : "agent off"} />
      </header>
      <div className="engines" role="radiogroup" aria-label="Who answers">
        <button role="radio" aria-checked={engine === "semantic"} className={engine === "semantic" ? "seg on" : "seg"}
          onClick={() => setEngine("semantic")}>Semantic agent</button>
        <button role="radio" aria-checked={engine === "bigquery"} className={engine === "bigquery" ? "seg on" : "seg"}
          onClick={() => setEngine("bigquery")}>BigQuery data agent</button>
      </div>
      {chart && (
        <p className="context">
          About: <strong>{chart.title}</strong>{" "}
          <button className="link" onClick={onClearChart}>clear</button>
        </p>
      )}
      <div className="messages" aria-live="polite">
        {!enabled && (
          <p className="muted small">
            {engine === "semantic"
              ? <>This agent is off. Set <code>MIRANTE_AGENT_MODEL</code> and a Gemini key or Vertex AI, then restart.</>
              : <>The data agent is off. Run <code>mirante dw agent</code> and set <code>MIRANTE_DATA_AGENT</code>, then restart.</>}
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}${m.error ? " error" : ""}`}>
            {m.role === "model" && <span className="who">{m.engine === "semantic" ? "Semantic agent" : "BigQuery data agent"}</span>}
            <p>{m.text}</p>
            {m.answer?.drafts?.map((id) => (
              <button key={id} className="chip draft-link" onClick={() => onOpenDashboard(id)}>Open draft: {id}</button>
            ))}
            {m.answer && m.answer.queries.length > 0 && <Provenance answer={m.answer} />}
          </div>
        ))}
        {busy && <p className="muted small">Thinking…</p>}
      </div>
      <div className="suggestions">
        {suggestions.map((s) => (
          <button key={s} className="chip" onClick={() => void ask(s)} disabled={busy || !enabled}>{s}</button>
        ))}
      </div>
      <form className="ask" onSubmit={submit}>
        <label htmlFor="question" className="sr-only">Your question</label>
        <input id="question" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about the business…" disabled={!enabled} maxLength={2000} />
        <button className="accent" disabled={busy || !enabled}>Send</button>
      </form>
    </aside>
  );
}

/** Shows which metrics the answer used, and every query it ran: who wrote the
 * SQL (our semantic layer or the BigQuery data agent), what it returned, and the SQL. */
function Provenance({ answer }: { answer: Answer }) {
  const [wide, setWide] = useState(false);
  const ids = [...new Set(answer.queries.flatMap((q) => (q.model === "bigquery-data-agent" ? [] : q.columns)))];
  return (
    <div className="provenance">
      <span className="tags">
        {ids.map((id) => <code key={id} className="tag">{id}</code>)}
        {answer.delegated && <span className="tag explore" title="Part of this answer is SQL written by the BigQuery data agent, not an official metric">exploratory</span>}
      </span>
      <details>
        <summary>See the SQL ({answer.queries.length} {answer.queries.length === 1 ? "query" : "queries"})</summary>
        <button className="link open-wide" onClick={() => setWide(true)}>Open in a wide view</button>
        <ol className="queries">
          {answer.queries.map((q, i) => <QueryCard key={i} q={q} n={i + 1} />)}
        </ol>
      </details>
      {wide && (
        <div className="overlay" role="dialog" aria-modal="true" aria-label="The SQL behind this answer" onClick={() => setWide(false)}>
          <div className="overlay-panel" onClick={(e) => e.stopPropagation()}>
            <header className="overlay-head">
              <h2>The SQL behind this answer</h2>
              <button className="ghost" onClick={() => setWide(false)} autoFocus>Close</button>
            </header>
            <p className="muted small">
              Official numbers come from SQL that our semantic layer compiles from the metric YAML; the agent only
              picks metrics and filters. Exploratory numbers come from SQL the BigQuery data agent wrote itself, or
              from a verified query it reused when the question matched one.
            </p>
            <ol className="queries wide">
              {answer.queries.map((q, i) => <QueryCard key={i} q={q} n={i + 1} open />)}
            </ol>
          </div>
        </div>
      )}
      <span className="muted small">{answer.model}</span>
    </div>
  );
}

function QueryCard({ q, n, open = false }: { q: QueryResult; n: number; open?: boolean }) {
  const [rows, setRows] = useState(open);
  const [copied, setCopied] = useState(false);
  const agent = q.model === "bigquery-data-agent";
  const copy = () => {
    void navigator.clipboard?.writeText(q.sql).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };
  return (
    <li className={agent ? "query agent" : "query"}>
      <div className="query-head">
        <span className="query-n">{n}</span>
        <span className={agent ? "badge explore" : "badge official"}>
          {!agent ? `Semantic layer · model ${q.model}` : q.verified_query ? "Verified query reused by the BigQuery data agent" : "SQL written by the BigQuery data agent"}
        </span>
        <span className="muted small">
          {q.rows.length} {q.rows.length === 1 ? "row" : "rows"}
          {q.bytes_processed > 0 && ` · ${formatBytes(q.bytes_processed)} read`}
        </span>
        <span className="query-actions">
          {q.rows.length > 0 && (
            <button className="link" onClick={() => setRows(!rows)}>{rows ? "Hide rows" : "Rows"}</button>
          )}
          <button className="link" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
        </span>
      </div>
      {agent && q.verified_query && (
        <p className="muted small verified-note" title="Verified queries come from the examples in models/*.yaml, compiled by our semantic layer">
          Matched the verified query "{q.verified_query}", so this is SQL our semantic layer compiled.
        </p>
      )}
      <pre className="sql">{q.sql}</pre>
      {rows && (
        <div className="query-rows">
          <table>
            <thead><tr>{q.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>
              {q.rows.slice(0, 10).map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j}>{v === null ? "∅" : String(v)}</td>)}</tr>
              ))}
            </tbody>
          </table>
          {q.rows.length > 10 && <p className="muted small">first 10 of {q.rows.length} rows</p>}
        </div>
      )}
    </li>
  );
}

function formatBytes(n: number): string {
  if (n >= 2 ** 30) return `${(n / 2 ** 30).toFixed(2)} GB`;
  if (n >= 2 ** 20) return `${(n / 2 ** 20).toFixed(0)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}
