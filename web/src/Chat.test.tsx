import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { api, type Answer, type Chart, type QueryResult } from "./api";
import { Chat, type ChatHandle } from "./Chat";

const query: QueryResult = { model: "sales", columns: ["net_revenue"], rows: [[1]], sql: "SELECT 1", source: "sample", bytes_processed: 0 };

function chat(info = {}) {
  render(
    <Chat info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true, ...info }} questions={["How much?"]} model={{ metrics: {}, dimensions: {}, questions: [] }}
      dashboard="sales" filters={{}} chart={null} drill={[]} busy={false} onBusy={() => {}} onClearChart={() => {}} onOpenDashboard={() => {}} />,
  );
}

async function ask(answer: Partial<Answer>) {
  vi.spyOn(api, "ask").mockResolvedValue({ text: "the answer", model: "fake", queries: [], ...answer });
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
  const sent = vi.spyOn(api, "ask").mockResolvedValue({ text: "ok", model: "fake", queries: [] });
  Element.prototype.scrollIntoView = () => {};
  window.matchMedia ??= (() => ({ matches: true })) as never;
  const ref = createRef<ChatHandle>();
  const chart: Chart = { id: "margin", title: "Margin", type: "bar", width: 6, metrics: ["m"], dimensions: ["category"], ask: ["Why {member}?"] };
  const drill = [{ member: "Home", by: "month" }];
  render(
    <Chat ref={ref} info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true }} questions={["How much?"]} model={{ metrics: {}, dimensions: {}, questions: [] }} busy={false} onBusy={() => {}}
      dashboard="sales" filters={{ year: ["2026"] }} chart={chart} drill={drill} onClearChart={() => {}} onOpenDashboard={() => {}} />,
  );
  expect(screen.getByText("Margin › Home")).toBeTruthy();
  expect(screen.getByText("How much?")).toBeTruthy(); // a question with {member} needs a click, so it is not offered here
  act(() => ref.current!.ask("Why?", { chart, drill, member: "2026-08" }));
  await screen.findByText("ok");
  expect(sent).toHaveBeenLastCalledWith(expect.objectContaining({ question: "Why?", dashboard: "sales", chart: "margin", drill, member: "2026-08", filters: { year: ["2026"] } }));
});
