import { useRef, useState } from "react";
import { api, type Term } from "./api";

/** The metrics and terms behind an answer. Each opens its definition, read live
 * from Knowledge Catalog: what it means, the official formula and who owns it. */
export function Terms({ terms }: { terms: { id: string; label: string; term: boolean }[] }) {
  const [open, setOpen] = useState("");
  const [term, setTerm] = useState<Term | null>(null);
  const asked = useRef(0);
  const [missing, setMissing] = useState(false);

  function toggle(id: string) {
    setTerm(null);
    setMissing(false);
    setOpen(open === id ? "" : id);
    if (open === id) { asked.current++; return; }
    const last = ++asked.current; // a slow answer for a term that is no longer open is dropped
    api.term(id).then(
      (t) => { if (last === asked.current) setTerm(t); },
      () => { if (last === asked.current) setMissing(true); },
    );
  }

  return (
    <>
      <div className="tags">
        {terms.map((t) => !t.term ? <span key={t.id} className="tag plain">{t.label}</span> : (
          <button key={t.id} className="tag" aria-expanded={open === t.id} title="What does it mean?" onClick={() => toggle(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {open && (
        <section className="term" aria-live="polite">
          {!term && <p className="muted">{missing ? "The glossary has no term for this one." : "Reading the catalog…"}</p>}
          {term && (
            <>
              <header>
                <strong>{term.name}</strong>
                <span className="badge official">{term.source}</span>
              </header>
              <p>{term.definition}</p>
              {term.rules.map((r) => (
                <p key={r.metric}><span className="muted">{r.label} = </span><code>{r.formula}</code></p>
              ))}
              {term.owner && <p><span className="muted">Owner: </span>{term.owner}</p>}
              {term.columns.length > 0 && <p><span className="muted">Lives in: </span><code>{term.columns.join(", ")}</code></p>}
              {term.warning && <p className="error">{term.warning}</p>}
              {term.url && <a href={term.url} target="_blank" rel="noreferrer">Open in Knowledge Catalog</a>}
            </>
          )}
        </section>
      )}
    </>
  );
}
