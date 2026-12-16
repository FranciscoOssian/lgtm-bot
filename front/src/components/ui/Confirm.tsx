"use client";
import { useCallback, useRef, useState } from "react";
import Sheet from "./Sheet";

/** Replaces window.confirm(): a sheet that says what will happen. `const [ask, node] = useConfirm()` then `if (await ask({title, body, action})) …` and render {node}. */
export function useConfirm() {
  const [q, setQ] = useState<{ title: string; body?: string; action: string } | null>(null);
  const res = useRef<(v: boolean) => void>(() => {});
  const ask = useCallback((o: { title: string; body?: string; action: string }) => new Promise<boolean>((r) => { res.current = r; setQ(o); }), []);
  const done = (v: boolean) => { res.current(v); setQ(null); };
  const node = (
    <Sheet open={!!q} onOpenChange={(o) => !o && done(false)} title={q?.title ?? "Confirm"}>
      <div className="xconfirm"><h3>{q?.title}</h3>{q?.body && <p>{q.body}</p>}
        <div className="xbtns"><button className="btn wide" onClick={() => done(false)}>Cancel</button><button className="btn wide danger" onClick={() => done(true)}>{q?.action}</button></div></div>
    </Sheet>
  );
  return [ask, node] as const;
}
