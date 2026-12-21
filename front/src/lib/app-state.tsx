"use client";
import { createContext, useContext, useEffect, useMemo } from "react";
import type { S } from "./api";
import { useGet } from "./ui";

const HOME_POLL_MS = 10_000;
const APPROVALS_POLL_MS = 10_000;
const CONVS_POLL_MS = 25_000;

type Reload = () => Promise<void>;

type AppStateValue = {
  home: S["HomeOut"] | null;
  reloadHome: Reload;
  approvals: S["PendingApproval"][] | null;
  reloadApprovals: Reload;
  convs: S["ConversationOut"][];
  reloadConvs: Reload;
  agent: S["AgentConfig"] | null;
  reloadAgent: Reload;
};

const Ctx = createContext<AppStateValue | null>(null);

/** One polling source for the data shared by Shell, Home and the bell. */
export function AppStateProvider({ children }: { children: React.ReactNode }) {
  const home = useGet("/api/home", undefined, HOME_POLL_MS);
  const approvals = useGet("/api/approvals", undefined, APPROVALS_POLL_MS);
  const convs = useGet("/api/conversations", undefined, CONVS_POLL_MS);
  const agent = useGet("/api/config/agent"); // on demand + refreshed on mutations
  const { reload: reloadHome } = home, { reload: reloadApprovals } = approvals;
  const { reload: reloadConvs } = convs, { reload: reloadAgent } = agent;

  useEffect(() => {
    const h = () => { reloadConvs(); reloadHome(); reloadAgent(); };
    window.addEventListener("convs-changed", h);
    return () => window.removeEventListener("convs-changed", h);
  }, [reloadConvs, reloadHome, reloadAgent]);

  const value = useMemo<AppStateValue>(() => ({
    home: home.data, reloadHome,
    approvals: approvals.data, reloadApprovals,
    convs: convs.data ?? [], reloadConvs,
    agent: agent.data, reloadAgent,
  }), [home.data, reloadHome, approvals.data, reloadApprovals, convs.data, reloadConvs, agent.data, reloadAgent]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAppState(): AppStateValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAppState must be used inside AppStateProvider");
  return v;
}
