// Calls to the Go server. The browser only sends ids and filter values:
// metric definitions and SQL stay on the server.

export type Filters = Record<string, string[]>;

export interface Metric { label: string; format: "number" | "currency" | "percent"; description?: string }
export interface Dimension { label: string; type: string; description?: string }
export interface Model { metrics: Record<string, Metric>; dimensions: Record<string, Dimension>; questions: string[] }

export interface Chart {
  id: string;
  title: string;
  type: "kpi" | "bar" | "line" | "table";
  width: number;
  metrics: string[];
  dimensions: string[] | null;
  ask?: string[];
}
export interface Dashboard {
  id: string;
  title: string;
  question?: string;
  filters: { dimension: string; label: string; default: string[] | null }[];
  charts: Chart[];
}
export interface QueryResult { model: string; columns: string[]; rows: unknown[][]; sql: string; source: string; bytes_processed: number }
export interface Info { source: string; agent: boolean; agent_model: string; data_agent: boolean }
export type Engine = "semantic" | "bigquery";
export interface Turn { role: "user" | "model"; text: string }
export interface Answer { text: string; model: string; queries: QueryResult[]; delegated?: boolean }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail ?? `HTTP ${res.status}`);
  return body as T;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  info: () => call<Info>("/api/info"),
  model: () => call<Model>("/api/model"),
  dashboards: () => call<{ id: string; title: string }[]>("/api/dashboards"),
  dashboard: (id: string) => call<Dashboard>(`/api/dashboards/${encodeURIComponent(id)}`),
  chart: (dash: string, chart: string, filters: Filters) =>
    call<QueryResult>(`/api/dashboards/${encodeURIComponent(dash)}/charts/${encodeURIComponent(chart)}`, post({ filters })),
  values: (dimension: string) => call<unknown[]>(`/api/dimensions/${encodeURIComponent(dimension)}/values`),
  ask: (body: { question: string; history: Turn[]; dashboard: string; chart?: string; filters: Filters; engine: Engine }) =>
    call<Answer>("/api/ask", post(body)),
};
