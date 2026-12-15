"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api/client";
import type { Op, Opts, PathsWith } from "./api/client";

type GetPaths = PathsWith<"get">;
type GetOp<P extends GetPaths> = Op<P, "get">;
type GetRes<P extends GetPaths> = Awaited<ReturnType<typeof api.get<P>>>;

/** Typed GET with optional polling. `opts` (path/query params) is part of the cache key. */
export function useGet<P extends GetPaths>(path: P, opts?: Opts<GetOp<P>>, intervalMs = 0) {
  const [data, setData] = useState<GetRes<P> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = path + JSON.stringify(opts ?? {});
  const optsRef = useRef(opts); optsRef.current = opts;
  const reload = useCallback(() => (api.get as (p: P, o?: unknown) => Promise<GetRes<P>>)(path, optsRef.current)
    .then((d) => { setData(d); setError(null); })
    .catch((e: unknown) => setError(e instanceof ApiError || e instanceof Error ? e.message : String(e))), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload(); if (intervalMs) { const t = setInterval(() => { if (!document.hidden) reload(); }, intervalMs); return () => clearInterval(t); } }, [reload, intervalMs]);
  return { data, error, reload };
}

export const msgOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function Page({ title, sub, actions, children }: { title: string; sub?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="page">
      <div className="pagehead"><div><h2>{title}</h2>{sub && <p className="muted">{sub}</p>}</div>{actions && <div className="row wrap">{actions}</div>}</div>
      {children}
    </div>
  );
}

export function Err({ msg }: { msg: string | null }) { return msg ? <div className="banner" role="alert">{msg}</div> : null; }

export function F({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small className="muted">{hint}</small>}</label>;
}
