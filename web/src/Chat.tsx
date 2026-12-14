import { useState, type FormEvent } from "react";
import { api, type Answer, type Chart, type Filters, type Info, type Turn } from "./api";

interface Message { role: "user" | "model"; text: string; answer?: Answer; error?: boolean }

interface Props {
  info: Info;
  dashboard: string;
  filters: Filters;
  chart: Chart | null;
  onClearChart: () => void;
}

/** The agent panel. The conversation lives only in the browser. */
export function Chat({ info, dashboard, filters, chart, onClearChart }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    const history: Turn[] = messages.filter((m) => !m.error).map((m) => ({ role: m.role, text: m.text }));
    setMessages((ms) => [...ms, { role: "user", text: question }]);
    setText("");
    setBusy(true);
    try {
      const answer = await api.ask({ question, history, dashboard, chart: chart?.id, filters });
      setMessages((ms) => [...ms, { role: "model", text: answer.text, answer }]);
    } catch (e) {
      setMessages((ms) => [...ms, { role: "model", text: (e as Error).message, error: true }]);
    } finally {
      setBusy(false);
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const suggestions = chart?.ask?.length ? chart.ask : ["Which country has the highest average order value?", "Which month sold the least?"];

  return (
    <aside className="chat" aria-label="Ask the data">
      <header className="chat-head">
        <div>
          <h2>Ask the data</h2>
          <p className="muted small">The agent uses the same metrics as the dashboard</p>
        </div>
        <span className={info.agent ? "dot on" : "dot"} title={info.agent ? info.agent_model : "agent off"} />
      </header>
      {chart && (
        <p className="context">
          About: <strong>{chart.title}</strong>{" "}
          <button className="link" onClick={onClearChart}>clear</button>
        </p>
      )}
      <div className="messages" aria-live="polite">
        {!info.agent && (
          <p className="muted small">
            The agent is off. Set <code>MIRANTE_AGENT_MODEL</code> and a Gemini key (see the workshop guide), then restart.
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}${m.error ? " error" : ""}`}>
            <p>{m.text}</p>
            {m.answer && m.answer.queries.length > 0 && <Provenance answer={m.answer} />}
          </div>
        ))}
        {busy && <p className="muted small">Thinking…</p>}
      </div>
      <div className="suggestions">
        {suggestions.map((s) => (
          <button key={s} className="chip" onClick={() => void ask(s)} disabled={busy || !info.agent}>{s}</button>
        ))}
      </div>
      <form className="ask" onSubmit={submit}>
        <label htmlFor="question" className="sr-only">Your question</label>
        <input id="question" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about sales…" disabled={!info.agent} maxLength={2000} />
        <button className="accent" disabled={busy || !info.agent}>Send</button>
      </form>
    </aside>
  );
}

/** Shows which metrics the answer used, and the exact SQL it ran. */
function Provenance({ answer }: { answer: Answer }) {
  const ids = [...new Set(answer.queries.flatMap((q) => q.columns))];
  return (
    <div className="provenance">
      <span className="tags">
        {ids.map((id) => <code key={id} className="tag">{id}</code>)}
      </span>
      <details>
        <summary>See the SQL ({answer.queries.length})</summary>
        {answer.queries.map((q, i) => <pre key={i} className="sql">{q.sql}</pre>)}
      </details>
      <span className="muted small">{answer.model}</span>
    </div>
  );
}
