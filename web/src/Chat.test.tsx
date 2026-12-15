import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createRef, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { api, parseEvent, type Answer, type Chart, type QueryResult } from "./api";
import { Chat, type ChatHandle } from "./Chat";

const query: QueryResult = { model: "sales", columns: ["net_revenue"], rows: [[1]], sql: "SELECT 1", source: "sample", bytes_processed: 0 };

function Screen({ info }: { info: object }) {
  const [busy, setBusy] = useState(false); // the page owns it: the charts use it too
  return (
    <Chat info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true, ...info }} questions={["How much?"]} model={{ metrics: {}, dimensions: {}, questions: [] }}
      dashboard="sales" filters={{}} chart={null} drill={[]} busy={busy} onBusy={setBusy} onAsked={() => {}} onClearChart={() => {}} onOpenDashboard={() => {}} />
  );
}

function chat(info = {}) {
  render(<Screen info={info} />);
}

async function ask(answer: Partial<Answer>) {
  vi.spyOn(api, "askStream").mockResolvedValue({ text: "the answer", model: "fake", queries: [], ...answer });
  chat();
  fireEvent.click(screen.getByText("How much?"));
  await screen.findByText("the answer");
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("labels an answer from the metrics as official", async () => {
  await ask({ queries: [query], delegated: false });
  expect(screen.getByText("Official")).toBeTruthy();
  expect(screen.queryByText("Exploratory")).toBeNull();
});

it("labels an answer that used the data agent as exploratory", async () => {
  await ask({ queries: [query, { ...query, model: "bigquery-data-agent" }], delegated: true });
  expect(screen.getByText("Exploratory").title).toContain("may also use official metrics");
  expect(screen.queryByText("Official")).toBeNull();
});

it("labels a data agent answer as exploratory even when it shows no SQL", async () => {
  await ask({ delegated: true });
  expect(screen.getByText("Exploratory")).toBeTruthy();
});

it("does not label an answer without queries", async () => {
  await ask({ drafts: ["returns"] });
  expect(screen.queryByText(/^(Official|Exploratory)$/)).toBeNull();
});

it("says which agent is off", () => {
  chat({ agent: false, data_agent: false });
  expect(screen.getByText(/The agent is off/)).toBeTruthy();
  expect(screen.queryByText(/data agent is off/)).toBeNull();
  cleanup();
  chat({ data_agent: false });
  expect(screen.getByText(/data agent is off/)).toBeTruthy();
});

it("sends a question from a card with what it is about, as ids and members", async () => {
  const sent = vi.spyOn(api, "askStream").mockResolvedValue({ text: "ok", model: "fake", queries: [] });
  Element.prototype.scrollIntoView = () => {};
  window.matchMedia ??= (() => ({ matches: true })) as never;
  const ref = createRef<ChatHandle>();
  const chart: Chart = { id: "margin", title: "Margin", type: "bar", width: 6, metrics: ["m"], dimensions: ["category"], ask: ["Why {member}?"] };
  const drill = [{ member: "Home", by: "month" }];
  render(
    <Chat ref={ref} info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true }} questions={["How much?"]} model={{ metrics: {}, dimensions: {}, questions: [] }} busy={false} onBusy={() => {}}
      dashboard="sales" filters={{ year: ["2026"] }} chart={chart} drill={drill} onAsked={() => {}} onClearChart={() => {}} onOpenDashboard={() => {}} />,
  );
  expect(screen.getByText("Margin › Home")).toBeTruthy();
  expect(screen.getByText("How much?")).toBeTruthy(); // a question with {member} needs a click, so it is not offered here
  act(() => ref.current!.ask("Why?", { chart, drill, member: "2026-08" }));
  await screen.findByText("ok");
  expect(sent).toHaveBeenLastCalledWith(expect.objectContaining({ question: "Why?", dashboard: "sales", chart: "margin", drill, member: "2026-08", filters: { year: ["2026"] } }), expect.any(Function), expect.any(AbortSignal));
});

it("sends a typed question about the member picked on a chart", async () => {
  const sent = vi.spyOn(api, "askStream").mockResolvedValue({ text: "ok", model: "fake", queries: [] });
  const chart: Chart = { id: "margin", title: "Margin", type: "bar", width: 6, metrics: ["m"], dimensions: ["category"], ask: ["Which is best?"] };
  function Page() {
    const [member, setMember] = useState<string | undefined>("Home");
    return (
      <Chat info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true }} questions={[]} model={{ metrics: {}, dimensions: {}, questions: [] }} busy={false} onBusy={() => {}}
        dashboard="sales" filters={{}} chart={chart} drill={[]} member={member} onAsked={() => setMember(undefined)} onClearChart={() => {}} onOpenDashboard={() => {}} />
    );
  }
  render(<Page />);
  expect(screen.getByText("Margin › Home")).toBeTruthy();
  const box = screen.getByPlaceholderText("Ask about Home…");
  fireEvent.change(box, { target: { value: "Why so low?" } });
  fireEvent.submit(box.closest("form")!);
  await screen.findByText("ok");
  expect(sent.mock.lastCall![0]).toMatchObject({ question: "Why so low?", chart: "margin", member: "Home" });
  expect(screen.getByText("Margin")).toBeTruthy(); // the next question is about the chart again
});

it("shows each step while the agents work, then keeps them under the answer", async () => {
  let finish: (a: Answer) => void = () => {};
  vi.spyOn(api, "askStream").mockImplementation((_body, onStep) => {
    onStep({ agent: "analyst", tool: "query_metrics", text: "Querying Net revenue by Channel (official metrics)" });
    return new Promise((resolve) => { finish = resolve; });
  });
  chat();
  fireEvent.click(screen.getByText("How much?"));
  expect(await screen.findByText("Querying Net revenue by Channel (official metrics)")).toBeTruthy();
  expect(screen.getByRole("status").textContent).toContain("Working");
  finish({ text: "the answer", model: "fake", queries: [] });
  await screen.findByText("the answer");
  expect(screen.getByText(/How the agents got here · 1 step/)).toBeTruthy();
});

it("reads server-sent events", () => {
  expect(parseEvent('event: step\ndata: {"text":"x"}')).toEqual({ kind: "step", data: { text: "x" } });
  expect(parseEvent(": still working")).toBeNull();
});

it("stops a question that takes too long, and lets the person ask again", async () => {
  vi.spyOn(api, "askStream").mockImplementation((_b, _s, signal) => new Promise((_, reject) => signal!.addEventListener("abort", () => reject(new Error("aborted")))));
  chat();
  fireEvent.click(screen.getByText("How much?"));
  fireEvent.click(await screen.findByText("Stop"));
  expect((await screen.findByText("Stopped.")).closest(".bubble")!.className).not.toContain("error");
  expect((screen.getByText("Send") as HTMLButtonElement).disabled).toBe(false);
});

it("opens a new draft as a tab by itself, once, and keeps its button", async () => {
  vi.spyOn(api, "askStream").mockResolvedValue({ text: "done", model: "fake", queries: [], drafts: ["returns"] });
  const opened = vi.fn();
  render(
    <Chat info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true }} questions={["Build it"]} model={{ metrics: {}, dimensions: {}, questions: [] }}
      dashboard="sales" filters={{}} chart={null} drill={[]} busy={false} onBusy={() => {}} onAsked={() => {}} onClearChart={() => {}} onOpenDashboard={opened} />,
  );
  fireEvent.click(screen.getByText("Build it"));
  await screen.findByText("done");
  expect(opened).toHaveBeenCalledTimes(1);
  expect(opened).toHaveBeenLastCalledWith("returns", screen.getByText("Open the draft"));
});
