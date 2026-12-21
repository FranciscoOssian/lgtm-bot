"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, getWithSignal } from "./api/client";
import type { Op, Opts, PathsWith } from "./api/client";

type GetPaths = PathsWith<"get">;
type GetOp<P extends GetPaths> = Op<P, "get">;
type GetRes<P extends GetPaths> = Awaited<ReturnType<typeof api.get<P>>>;

/** Typed GET with optional polling. `opts` (path/query params) is part of the cache key.
 *  One in-flight request per hook: polling skips while busy, manual `reload()` cancels the previous request,
 *  key changes/unmount abort pending work, and stale responses can never overwrite newer state. */
export function useGet<P extends GetPaths>(path: P, opts?: Opts<GetOp<P>>, intervalMs = 0) {
  const [data, setData] = useState<GetRes<P> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = path + JSON.stringify(opts ?? {});
  const optsRef = useRef(opts); optsRef.current = opts;
  const keyRef = useRef(key); keyRef.current = key;
  const mountedRef = useRef(false);
  const seqRef = useRef(0);
  const ctlRef = useRef<AbortController | null>(null);

  const reload = useCallback(() => {
    if (!mountedRef.current) return Promise.resolve();
    const myKey = key, myOpts = optsRef.current;
    const seq = ++seqRef.current;
    ctlRef.current?.abort();
    const ctl = new AbortController();
    ctlRef.current = ctl;
    return getWithSignal(path, myOpts, ctl.signal)
      .then((d) => {
        if (!mountedRef.current || ctl.signal.aborted || seq !== seqRef.current || keyRef.current !== myKey) return;
        setData(d as GetRes<P>); setError(null);
      })
      .catch((e: unknown) => {
        if (!mountedRef.current || ctl.signal.aborted || seq !== seqRef.current || keyRef.current !== myKey) return;
        setError(e instanceof ApiError || e instanceof Error ? e.message : String(e));
      })
      .finally(() => { if (ctlRef.current === ctl) ctlRef.current = null; });
  }, [key, path]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    mountedRef.current = true;
    reload();
    let timer: ReturnType<typeof setInterval> | undefined;
    const poll = () => { if (!document.hidden && !ctlRef.current) reload(); };
    if (intervalMs) {
      timer = setInterval(poll, intervalMs);
      document.addEventListener("visibilitychange", poll);
    }
    return () => {
      mountedRef.current = false;
      if (timer) clearInterval(timer);
      if (intervalMs) document.removeEventListener("visibilitychange", poll);
      seqRef.current++;
      ctlRef.current?.abort();
      ctlRef.current = null;
    };
  }, [reload, intervalMs]);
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
