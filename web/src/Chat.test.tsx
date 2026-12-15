import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api, type Answer, type QueryResult } from "./api";
import { Chat } from "./Chat";

const query: QueryResult = { model: "sales", columns: ["net_revenue"], rows: [[1]], sql: "SELECT 1", source: "sample", bytes_processed: 0 };

function chat(info = {}) {
  render(
    <Chat info={{ source: "sample", agent: true, agent_model: "fake", data_agent: true, ...info }} questions={["How much?"]}
      dashboard="sales" filters={{}} chart={null} onClearChart={() => {}} onOpenDashboard={() => {}} />,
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
