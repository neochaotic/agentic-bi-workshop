// Calls to the server. The browser only sends ids and filter values:
// metric definitions and SQL stay on the server.

export type Filters = Record<string, string[]>;

export interface Metric { label: string; format: "number" | "currency" | "percent"; description?: string }
export interface Dimension { label: string; type: string; description?: string; time?: boolean }
export interface Model { metrics: Record<string, Metric>; dimensions: Record<string, Dimension>; questions: string[]; starters?: { title: string; ask: string }[] }

/** One click down: the member clicked and the dimension to split it by. */
export interface Step { member: string; by: string }

export interface Chart {
  id: string;
  title: string;
  type: "kpi" | "bar" | "line" | "table";
  width: number;
  metrics: string[];
  dimensions: string[] | null;
  /** Ready questions; the ones with {member} are about the member clicked. */
  ask?: string[];
  /** Dimensions a click on a member can split it by. */
  drill?: string[];
}
export interface Dashboard {
  id: string;
  title: string;
  question?: string;
  filters: { dimension: string; label: string; default: string[] | null }[];
  charts: Chart[];
  /** Tabs: when present, each page shows its own charts. */
  pages?: Page[] | null;
  draft?: boolean;
}
export interface Page { id: string; title: string; charts: Chart[] }
export interface DashboardRef { id: string; title: string; draft: boolean }
export interface QueryResult { model: string; columns: string[]; rows: unknown[][]; sql: string; source: string; bytes_processed: number; verified_query?: string; type?: Chart["type"]; ignored?: string[]; cut?: boolean }
export interface Info { source: string; agent: boolean; agent_model: string; data_agent: boolean; explained?: string[] }
export interface Answer { text: string; model: string; queries: QueryResult[]; delegated?: boolean; drafts?: string[]; terms?: TermRef[] }
/** A business term the answer explained. */
export interface TermRef { id: string; name: string; source: string }
export interface Term extends TermRef {
  definition: string;
  owner: string;
  rules: { metric: string; label: string; formula: string; unit: string }[];
  columns: string[];
  url: string;
  warning: string;
}
/** One thing the agents did while answering, in business words. */
export interface AgentStep { agent: string; tool: string; text: string }
export interface AskBody { question: string; session_id: string; dashboard: string; chart?: string; filters: Filters; drill: Step[]; member?: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail ?? `HTTP ${res.status}`);
  return body as T;
}

// Every call that changes something carries this header; the server refuses
// those without it, so another site cannot make the browser call us (CSRF).
const SAME_APP = { "X-Mirante": "1" };

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json", ...SAME_APP },
  body: JSON.stringify(body),
});

export const api = {
  info: () => call<Info>("/api/info"),
  model: () => call<Model>("/api/model"),
  dashboards: () => call<DashboardRef[]>("/api/dashboards"),
  dashboard: (id: string) => call<Dashboard>(`/api/dashboards/${encodeURIComponent(id)}`),
  chart: (dash: string, chart: string, filters: Filters, drill: Step[]) =>
    call<QueryResult>(`/api/dashboards/${encodeURIComponent(dash)}/charts/${encodeURIComponent(chart)}`, post({ filters, drill })),
  publish: (id: string) => call<unknown>(`/api/dashboards/${encodeURIComponent(id)}/publish`, { method: "POST", headers: SAME_APP }),
  discard: (id: string) => call<unknown>(`/api/dashboards/${encodeURIComponent(id)}`, { method: "DELETE", headers: SAME_APP }),
  term: (id: string) => call<Term>(`/api/terms/${encodeURIComponent(id)}`),
  values: (dimension: string, dashboard: string) =>
    call<unknown[]>(`/api/dimensions/${encodeURIComponent(dimension)}/values?dashboard=${encodeURIComponent(dashboard)}`),
  ask: (body: AskBody) => call<Answer>("/api/ask", post(body)),
  /** The same answer, with a step for each tool call while the agents work. */
  askStream: async (body: AskBody, onStep: (s: AgentStep) => void, signal?: AbortSignal): Promise<Answer> => {
    const lost = (e: unknown) => {
      throw signal?.aborted ? e : new Error("The connection dropped. Ask again.");
    };
    const res = await fetch("/api/ask/stream", { ...post(body), signal }).catch(lost);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail ?? `The app did not answer (HTTP ${res.status}). Wait a few seconds and ask again.`);
    }
    if (!res.body) throw new Error("the browser cannot read the answer as it arrives: reload and ask again");
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read().catch(lost);
      if (done) break;
      buffer += value;
      let end: number;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const event = parseEvent(buffer.slice(0, end));
        buffer = buffer.slice(end + 2);
        if (!event) continue;
        if (event.kind === "step") onStep(event.data as AgentStep);
        else if (event.kind === "answer") return event.data as Answer;
        else if (event.kind === "error") throw new Error((event.data as { detail?: string }).detail ?? "the agent failed");
      }
    }
    throw new Error("The answer was cut off. Ask again.");
  },
};

/** One server-sent event ("event: x" and "data: {...}" lines); comments start with ":". */
export function parseEvent(block: string): { kind: string; data: unknown } | null {
  let kind = "message";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) kind = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
  }
  return data ? { kind, data: JSON.parse(data) } : null;
}
