"use client";
import Icon from "@/components/Icons";

export type ChoiceOpt<T extends string> = { value: T; icon: string; title: string; note?: string; tags?: { text: string; tone?: "ok" | "amber" | "err" }[]; disabled?: boolean };

/** Pick one of 2-4 things by icon + short title instead of a <select>. Selected = ink ring + check. */
export default function Choice<T extends string>({ options, value, onChange, label, cols }: { options: ChoiceOpt<T>[]; value: T | null; onChange: (v: T) => void; label: string; cols?: 2 | 3 }) {
  return (
    <div className={"xchoice" + (cols ? " c" + cols : "")} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} disabled={o.disabled} className={value === o.value ? "on" : ""} onClick={() => onChange(o.value)}>
          <span className="xci"><Icon n={o.icon} size={20} /></span>
          <b>{o.title}</b>
          {o.note && <span className="xcn">{o.note}</span>}
          {o.tags && <span className="xtags">{o.tags.map((t) => <i key={t.text} className={t.tone}>{t.text}</i>)}</span>}
          <span className="xck"><Icon n="check" size={14} /></span>
        </button>
      ))}
    </div>
  );
}
