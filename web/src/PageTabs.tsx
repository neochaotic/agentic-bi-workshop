import { useRef, type KeyboardEvent } from "react";
import type { Dashboard } from "./api";

/** "#sales/stores" -> ["sales", "stores"]: a link can open a dashboard on one of its tabs. */
export function pageFromHash(hash: string): [string, string] {
  const [dash = "", page = ""] = decodeURIComponent(hash.replace(/^#/, "")).split("/");
  return [dash, page];
}

/** The tab to show: the one asked for when it exists, else the first; "" without pages. */
export function pageOf(d: Pick<Dashboard, "pages">, wanted: string): string {
  const pages = d.pages ?? [];
  return pages.some((p) => p.id === wanted) ? wanted : (pages[0]?.id ?? "");
}

/** The dashboard's pages as tabs. Arrow keys move between them, as in any tab list. */
export function PageTabs({ dash, page, onChange }: { dash: Dashboard; page: string; onChange: (id: string) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const pages = dash.pages ?? [];
  if (pages.length < 2) return null;
  const keys = (e: KeyboardEvent, i: number) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = (i + step + pages.length) % pages.length;
    onChange(pages[next].id);
    refs.current[next]?.focus();
  };
  return (
    <div className="page-tabs" role="tablist" aria-label="Pages of this dashboard">
      {pages.map((p, i) => (
        <button key={p.id} ref={(el) => { refs.current[i] = el; }} role="tab" id={`tab-${p.id}`}
          aria-selected={p.id === page} aria-controls="page-panel" tabIndex={p.id === page ? 0 : -1}
          className={p.id === page ? "page-tab on" : "page-tab"} onClick={() => onChange(p.id)} onKeyDown={(e) => keys(e, i)}>
          {p.title}
          <span className="page-count">{p.charts.length}</span>
        </button>
      ))}
    </div>
  );
}
