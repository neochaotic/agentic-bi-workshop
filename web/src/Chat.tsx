import { useState, type FormEvent } from "react";
import { api, type Answer, type Chart, type Engine, type Filters, type Info } from "./api";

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

/** Shows which metrics the answer used, and the exact SQL it ran. */
function Provenance({ answer }: { answer: Answer }) {
  const ids = [...new Set(answer.queries.flatMap((q) => (q.model === "bigquery-data-agent" ? [] : q.columns)))];
  return (
    <div className="provenance">
      <span className="tags">
        {ids.map((id) => <code key={id} className="tag">{id}</code>)}
        {answer.delegated && <span className="tag explore" title="Part of this answer is SQL written by the BigQuery data agent, not an official metric">exploratory</span>}
      </span>
      <details>
        <summary>See the SQL ({answer.queries.length})</summary>
        {answer.queries.map((q, i) => (
          <pre key={i} className="sql" title={q.model === "bigquery-data-agent" ? "written by the BigQuery data agent" : `model ${q.model}`}>
            {q.model === "bigquery-data-agent" ? "-- BigQuery data agent\n" : ""}
            {q.sql}
          </pre>
        ))}
      </details>
      <span className="muted small">{answer.model}</span>
    </div>
  );
}
