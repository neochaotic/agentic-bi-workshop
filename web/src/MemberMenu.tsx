import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { place, short } from "./drill";

interface Props {
  /** The mark or the row the menu belongs to, in window coordinates. */
  anchor: DOMRect;
  member: string;
  value: string;
  dimension: string;
  drills: { id: string; label: string }[];
  questions: string[];
  busy: boolean;
  filtered: boolean;
  onDrill: (dimension: string) => void;
  onFilter: () => void;
  onAsk: (question: string) => void;
  /** Opens the chat about this member, for a question the person types. */
  onAskOther?: () => void;
  /** `back` says whether the focus should return to where the menu was opened. */
  onClose: (back: boolean) => void;
}

/** What to do with the member that was clicked. Lives inside the card, so Tab goes on from there. */
export function MemberMenu({ anchor, member, value, dimension, drills, questions, busy, filtered, onDrill, onFilter, onAsk, onAskOther, onClose }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState({ left: 0, top: 0 });

  useLayoutEffect(() => {
    const card = el.current!.parentElement!.getBoundingClientRect();
    const { clientWidth: width, clientHeight: height } = document.documentElement;
    const { left, top } = place(anchor, { width: el.current!.offsetWidth, height: el.current!.offsetHeight }, card, { width, height });
    setAt({ left: left - card.left, top: top - card.top }); // relative to the card: it scrolls with it
    el.current!.querySelector("button")!.focus({ preventScroll: true });
  }, [anchor]);

  useEffect(() => {
    const outside = (e: PointerEvent) => {
      if (!el.current?.contains(e.target as Node)) onClose(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [onClose]);

  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") onClose(true);
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const buttons = [...el.current!.querySelectorAll<HTMLElement>("button:not(:disabled)")];
    const i = buttons.indexOf(document.activeElement as HTMLElement);
    buttons[(i + step + buttons.length) % buttons.length].focus();
  };

  return (
    <div ref={el} className="menu" role="dialog" aria-label={`${dimension} ${member}${value && `, ${value}`}`} style={at} tabIndex={-1}
      onKeyDown={keys} onBlur={(e) => { if (e.relatedTarget && !el.current?.contains(e.relatedTarget)) onClose(false); }}>
      <header className="menu-head">
        <span className="muted small">{dimension}</span>
        <p><strong>{member}</strong>{value && ` · ${value}`}</p>
      </header>
      {drills.length > 0 && (
        <div className="menu-part" role="group" aria-label={`See ${member} by`}>
          <span className="menu-label">See it by</span>
          <span className="menu-drills">
            {drills.map((d) => <button key={d.id} className="drill" aria-label={`See ${member} by ${d.label.toLowerCase()}`} onClick={() => onDrill(d.id)}>{d.label}</button>)}
          </span>
        </div>
      )}
      {questions.length > 0 && (
        <div className="menu-part" role="group" aria-label={`Ask about ${member}`}>
          <span className="menu-label">{busy ? "Ask (wait for the current answer)" : "Ask"}</span>
          {questions.map((q) => <button key={q} className="menu-item" disabled={busy} onClick={() => onAsk(q)}>{q}</button>)}
          {onAskOther && <button className="menu-item" onClick={onAskOther}>Ask something else about <strong>{short(member)}</strong>…</button>}
        </div>
      )}
      <div className="menu-part">
        <button className="menu-item" onClick={onFilter}>
          {filtered ? "Remove this page filter" : "Filter the page by "}{!filtered && <strong>{member}</strong>}
        </button>
      </div>
    </div>
  );
}
