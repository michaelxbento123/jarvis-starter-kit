// Oct 23 (__OWNER__): tuck any card away like minimising a browser window, and bring it back from the dock.
// Which cards are tucked away is remembered on each device (phone and computer separately).
import { useCallback, useEffect, useRef, useState } from "react";

const STORE = "jv.hiddenCards.v1";
const OUT_MS = 230;

function readHidden(): string[] {
  try {
    const v = JSON.parse(window.localStorage.getItem(STORE) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function useHiddenCards() {
  const [hidden, setHidden] = useState<string[]>(readHidden);
  const [leaving, setLeaving] = useState<string | null>(null);
  const [arriving, setArriving] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    try { window.localStorage.setItem(STORE, JSON.stringify(hidden)); } catch { /* private mode: fine, just not remembered */ }
  }, [hidden]);

  const hide = useCallback((key: string) => {
    setLeaving(key);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      setHidden((h) => (h.includes(key) ? h : [...h, key]));
      setLeaving(null);
    }, OUT_MS);
  }, []);

  const show = useCallback((key: string) => {
    setHidden((h) => h.filter((k) => k !== key));
    setArriving(key);
    window.setTimeout(() => {
      const el = document.getElementById(key === "__calendar" ? "jv-calendar" : `jv-card-${key}`);
      el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 40);
    window.setTimeout(() => setArriving((a) => (a === key ? null : a)), 450);
  }, []);

  const showAll = useCallback(() => setHidden([]), []);

  const anim = (key: string) => (leaving === key ? "jv-tuck" : arriving === key ? "jv-untuck" : "");
  return { hidden, hide, show, showAll, anim };
}

export interface DockItem { key: string; title: string; working?: boolean; needs?: number }

export function CardDock({ items, onShow, onShowAll }: { items: DockItem[]; onShow: (key: string) => void; onShowAll: () => void }) {
  if (items.length === 0) return null;
  return (
    <div className="jv-dock" role="toolbar" aria-label="Tucked-away cards">
      <span className="jv-dock-label">TUCKED AWAY</span>
      <div className="jv-dock-strip">
        {items.map((it) => (
          <button key={it.key} className="jv-dock-chip" onClick={() => onShow(it.key)} title={`Show ${it.title}`}>
            <span className={`jv-dock-dot${it.working ? " on" : ""}`} />
            <span className="jv-dock-name">{it.title}</span>
            {it.needs ? <span className="jv-dock-badge">{it.needs}</span> : null}
            <span className="jv-dock-open" aria-hidden>↗</span>
          </button>
        ))}
        {items.length > 1 && (
          <button className="jv-dock-chip jv-dock-all" onClick={onShowAll}>Show all</button>
        )}
      </div>
    </div>
  );
}

// The little "minimise" control used on every card's title row
export function MinimizeButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button className="jv-min" title={`Tuck away ${label}`} aria-label={`Tuck away ${label}`}
      onClick={(e) => { e.stopPropagation(); onClick(); }}>
      <span />
    </button>
  );
}

// Oct 23: the "full screen" control (like a browser's maximise button). Shows two overlapping squares while full.
export function MaximizeButton({ full, onClick, label }: { full: boolean; onClick: () => void; label: string }) {
  const t = full ? `Shrink ${label} back` : `Full screen ${label}`;
  return (
    <button className={`jv-min jv-max${full ? " on" : ""}`} title={t} aria-label={t}
      onClick={(e) => { e.stopPropagation(); onClick(); }}>
      <span />
    </button>
  );
}
