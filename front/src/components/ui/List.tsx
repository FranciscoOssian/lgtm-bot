import Link from "next/link";
import Icon from "@/components/Icons";
import Tile from "./Tile";
import { cn } from "@/lib/cn";

/** Inset list: one rounded fill, hairlines between rows. The one list pattern for every screen. */
export function Group({ children, className, label }: { children: React.ReactNode; className?: string; label?: string }) {
  return <div className={cn("xgroup", className)} role="list" aria-label={label}>{children}</div>;
}

type RowProps = { icon?: string; src?: string | null; tone?: "ink" | "amber" | "ok" | "err"; mono?: string; title: React.ReactNode; sub?: React.ReactNode; sub2?: React.ReactNode; right?: React.ReactNode; href?: string; onClick?: () => void; chev?: boolean; className?: string; dot?: "ok" | "err" | "run" | "amber" };
/** A row: tile, title, one quiet line, something on the right. A link, a button, or plain. `right` (a switch, a control) sits OUTSIDE the tappable area so buttons are never nested. */
export function Row({ icon, src, tone, mono, title, sub, sub2, right, href, onClick, chev, className, dot }: RowProps) {
  const lead = (
    <>
      {(icon || src || mono) && <Tile icon={icon} src={src} label={mono} tone={tone} />}
      <span className="xmain"><span className="xt clip">{title}</span>{sub && <span className="xs clip">{sub}</span>}{sub2 && <span className="xs clip">{sub2}</span>}</span>
      {dot && <i className={"xdot " + dot} aria-hidden />}
      {!right && chev && <Icon n="chev" size={18} />}
    </>
  );
  const tap = !!(href || onClick);
  const c = cn("xrow", tap && "tap", className);
  return (
    <div className={c} role="listitem">
      {href ? <Link href={href} className="xhit">{lead}</Link> : onClick ? <button type="button" className="xhit" onClick={onClick}>{lead}</button> : <span className="xhit">{lead}</span>}
      {right}
      {right && chev && <Icon n="chev" size={18} />}
    </div>
  );
}

export function Section({ title, right, children }: { title?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return <section className="xsec">{(title || right) && <header><h2>{title}</h2>{right}</header>}{children}</section>;
}
