import { useEffect, useImperativeHandle, useRef, useState, type FormEvent, type Ref } from "react";
import { api, type Answer, type Chart, type Filters, type Info, type Model, type QueryResult, type AgentStep, type Step } from "./api";
import { AnswerChart } from "./AnswerChart";
import { Terms } from "./Terms";
import { chartQuestions, short } from "./drill";
import { formatValue } from "./format";

interface Message { role: "user" | "model"; text: string; answer?: Answer; error?: boolean; steps?: AgentStep[]; seconds?: number }

/** What a question is about: ids and members only, the server writes the context for the agent. */
interface Topic { chart: Chart | null; drill: Step[]; member?: string; designer?: boolean }

export interface ChatHandle {
  ask: (question: string, about: Topic) => void;
  focus: () => void;
}

interface Props {
  ref?: Ref<ChatHandle>;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  info: Info;
  questions: string[];
  model: Model;
  dashboard: string;
  filters: Filters;
  chart: Chart | null;
  drill: Step[];
  /** The member picked with "Ask something else about": the next question is about it. */
  member?: string;
  /** A question was sent: the next one is about the chart again. */
  onAsked: () => void;
  onClearChart: () => void;
  onOpenDashboard: (id: string, from: HTMLElement) => void;
}

/** The agent panel. The server keeps the conversation in an ADK session; the browser only names it. */
export function Chat({ ref, busy, onBusy, info, questions, model, dashboard, filters, chart, drill, member, onAsked, onClearChart, onOpenDashboard }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [sessionId] = useState(() => crypto.randomUUID());
  const stop = useRef<AbortController>(null);
  const list = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const fresh = useRef<string>(null); // a draft that just arrived: it opens as a tab by itself
  useImperativeHandle(ref, () => ({
    ask: (question, about) => {
      void ask(question, about);
      panel.current?.scrollIntoView({ block: "nearest", behavior: calm() ? "auto" : "smooth" }); // on a phone the chat is below
    },
    focus: () => input.current?.focus(), // the browser scrolls to it, also on a phone
  }));

  // Show what just arrived: a long answer from its first line, a new draft down to its button.
  useEffect(() => {
    const box = list.current;
    const last = box?.lastElementChild as HTMLElement | null | undefined;
    if (!box || !last || messages.length === 0) return;
    box.scrollTop = last.querySelector(".draft-link") ? box.scrollHeight : last.offsetTop - box.offsetTop - 16;
  }, [messages, busy, steps.length]);

  // A new draft opens as a tab, from its button, so the person sees where it went; the button stays to go back to it.
  useEffect(() => {
    const id = fresh.current;
    const button = list.current?.lastElementChild?.querySelector<HTMLElement>(".draft-link");
    if (!id || !button) return;
    fresh.current = null;
    onOpenDashboard(id, button);
  }, [messages, onOpenDashboard]);

  async function ask(question: string, about: Topic = { chart, drill, member }) {
    if (!question.trim() || busy) return;
    onAsked();
    setMessages((ms) => [...ms, { role: "user", text: question }]);
    setText("");
    onBusy(true);
    setSteps([]);
    const start = Date.now();
    const seen: AgentStep[] = [];
    const asked = (stop.current = new AbortController());
    try {
      const answer = await api.askStream({ question, session_id: sessionId, dashboard, filters, chart: about.chart?.id, drill: about.drill, member: about.member, ...(about.designer && { engine: "designer" as const }) }, (s) => {
        seen.push(s);
        setSteps([...seen]);
      }, asked.signal);
      const seconds = Math.round((Date.now() - start) / 1000);
      fresh.current = answer.drafts?.[0] ?? null;
      setMessages((ms) => [...ms, { role: "model", text: answer.text || "The agent wrote no answer. Ask again.", answer, steps: seen, seconds }]);
    } catch (e) {
      setMessages((ms) => [...ms, { role: "model", text: asked.signal.aborted ? "Stopped." : (e as Error).message, error: !asked.signal.aborted, steps: seen }]);
    } finally {
      onBusy(false);
      setSteps([]);
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const aboutChart = chart ? chartQuestions(chart) : [];
  const suggestions = aboutChart.length ? aboutChart : questions.slice(0, 3);

  return (
    <aside ref={panel} className="chat" aria-label="Ask the data">
      <header className="chat-head">
        <div>
          <h2>Ask the data</h2>
          <p className="muted small">The agent uses the same metrics as the dashboard</p>
        </div>
        <span className={info.agent ? "dot on" : "dot"} title={info.agent ? info.agent_model : "agent off"} />
      </header>
      {chart && (
        <p className="context">
          About: <strong>{[chart.title, ...drill.map((s) => s.member), ...(member ? [member] : [])].join(" › ")}</strong>{" "}
          <button className="link" onClick={onClearChart}>clear</button>
        </p>
      )}
      <div className="messages" aria-live="polite" ref={list}>
        {!info.agent && (
          <p className="muted small">The agent is off. Set <code>MIRANTE_AGENT_MODEL</code> and a Gemini key or Vertex AI, then restart.</p>
        )}
        {info.agent && !info.data_agent && (
          <p className="muted small">
            Official metrics only: the BigQuery data agent is off. Run <code>mirante dw agent</code> and set <code>MIRANTE_DATA_AGENT</code>, then restart.
          </p>
        )}
        {info.agent && !messages.length && !busy && !!model.starters?.length && (
          <section className="starters" aria-label="Build a dashboard">
            <h3>Build a dashboard</h3>
            <p className="muted small">The agent picks the metrics and draws the pages. You review and publish.</p>
            <div>
              {model.starters.map((s) => (
                <button key={s.title} className="starter" title={s.ask} onClick={() => void ask(s.ask, { chart: null, drill: [], designer: true })}>
                  {s.title}
                </button>
              ))}
            </div>
          </section>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}${m.error ? " error" : ""}`}>
            {m.answer && (m.answer.delegated || m.answer.queries.length > 0) && <Trust delegated={m.answer.delegated} />}
            {m.answer && <AnswerChart answer={m.answer} model={model} />}
            <p>{m.text}</p>
            {m.answer?.drafts?.map((id) => (
              <button key={id} className="chip draft-link" onClick={(e) => onOpenDashboard(id, e.currentTarget)}>{m.answer!.drafts!.length > 1 ? `Open the draft: ${id.replaceAll("_", " ")}` : "Open the draft"}</button>
            ))}
            {m.answer && (m.answer.queries.length > 0 || !!m.answer.terms?.length) && <Provenance answer={m.answer} model={model} withTerm={info.explained ?? []} />}
            {m.steps && m.steps.length > 0 && (
              <details className="steps-done">
                <summary>How the agents got here · {m.steps.length} {m.steps.length === 1 ? "step" : "steps"}{m.seconds !== undefined && ` · ${m.seconds} s`}</summary>
                <Steps steps={m.steps} />
              </details>
            )}
          </div>
        ))}
        {busy && <Working steps={steps} onStop={() => stop.current?.abort()} />}
      </div>
      <div className="suggestions">
        {suggestions.map((s) => (
          <button key={s} className="chip" onClick={() => void ask(s, { chart, drill })} disabled={busy || !info.agent}>{s}</button>
        ))}
      </div>
      <form className="ask" onSubmit={submit}>
        <label htmlFor="question" className="sr-only">Your question</label>
        <input ref={input} id="question" value={text} onChange={(e) => setText(e.target.value)} placeholder={member ? `Ask about ${short(member)}…` : "Ask about the business…"} disabled={!info.agent} maxLength={2000} />
        <button className="accent" disabled={busy || !info.agent}>Send</button>
      </form>
    </aside>
  );
}

const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** One label per answer; "See the SQL" tells who wrote each query. */
function Trust({ delegated }: { delegated?: boolean }) {
  return delegated
    ? <span className="badge explore" title="At least part of this answer comes from the BigQuery data agent. It may also use official metrics: see who wrote each query under See the SQL.">Exploratory</span>
    : <span className="badge official" title="Every number comes from the official metrics, the same as in the dashboards.">Official</span>;
}

/** Shows which metrics the answer used, and every query it ran: who wrote the
 * SQL (our semantic layer or the BigQuery data agent), what it returned, and the SQL. */
function Provenance({ answer, model, withTerm }: { answer: Answer; model: Model; withTerm: string[] }) {
  const [wide, setWide] = useState(false);
  const ids = [...new Set(answer.queries.flatMap((q) => (q.model === "bigquery-data-agent" ? [] : q.columns)))];
  const explained = (answer.terms ?? []).map((t) => ({ id: t.id, label: t.name, term: true }));
  const used = ids.map((id) => ({ id, label: model.metrics[id]?.label ?? model.dimensions[id]?.label ?? id, term: withTerm.includes(id) })).filter((t) => !explained.some((e) => e.label === t.label));
  return (
    <div className="provenance">
      <Terms terms={[...explained, ...used]} />
      {answer.queries.length > 0 && <details>
        <summary>See the SQL ({answer.queries.length} {answer.queries.length === 1 ? "query" : "queries"})</summary>
        <button className="link open-wide" onClick={() => setWide(true)}>Open in a wide view</button>
        <ol className="queries">
          {answer.queries.map((q, i) => <QueryCard key={i} q={q} n={i + 1} model={model} />)}
        </ol>
      </details>}
      {wide && (
        <dialog className="overlay overlay-panel" aria-label="The SQL behind this answer" ref={openModal} onClose={() => setWide(false)}
          onClick={(e) => { if (e.target === e.currentTarget) setWide(false); }}>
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
              {answer.queries.map((q, i) => <QueryCard key={i} q={q} n={i + 1} model={model} open />)}
            </ol>
        </dialog>
      )}
      <span className="muted small">{answer.model}</span>
    </div>
  );
}

function QueryCard({ q, n, model, open = false }: { q: QueryResult; n: number; model: Model; open?: boolean }) {
  const [rows, setRows] = useState(open);
  const [copied, setCopied] = useState(false);
  const agent = q.model === "bigquery-data-agent";
  const name = (c: string) => (agent ? c : model.metrics[c]?.label ?? model.dimensions[c]?.label ?? c);
  const show = (v: unknown, c: string) => (v === null ? "∅" : !agent && model.metrics[c] ? formatValue(v, model.metrics[c].format) : String(v));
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
            <thead><tr>{q.columns.map((c) => <th key={c}>{name(c)}</th>)}</tr></thead>
            <tbody>
              {q.rows.slice(0, 10).map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j}>{show(v, q.columns[j])}</td>)}</tr>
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

/** A real modal: Escape closes it and Tab stays inside. */
const openModal = (el: HTMLDialogElement | null) => { if (el && !el.open) el.showModal(); };

const AGENT_NAMES: Record<string, string> = { analyst: "Analyst", explorer: "Explorer", designer: "Designer" };

function Steps({ steps, live = false }: { steps: AgentStep[]; live?: boolean }) {
  return (
    <ol className="steps">
      {steps.map((s, i) => (
        <li key={i} className={live && i === steps.length - 1 ? "step current" : "step"}>
          <span className={`step-agent ${s.agent}`}>{AGENT_NAMES[s.agent] ?? s.agent}</span>
          <span>{s.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** While the agents work: what they did so far, and a clock, so a long answer never looks stuck. */
function Working({ steps, onStop }: { steps: AgentStep[]; onStop: () => void }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSeconds((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="working" role="status">
      <p className="working-head">
        <span className="spinner" aria-hidden="true" />
        {steps.length === 0 ? "The analyst is reading the question" : "Working"}<span aria-hidden="true"> · {seconds} s</span>
        <button className="link stop" onClick={onStop}>Stop</button>
      </p>
      {steps.length > 0 && <Steps steps={steps} live />}
      {steps.length > 0 && <p className="muted small">Then the analyst writes the answer.</p>}
    </div>
  );
}
