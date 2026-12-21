"use client";
import { AnimatePresence } from "motion/react";
import { api, S } from "@/lib/api";
import Decide from "./Decide";
import { kindOf, target } from "./steps";

/** Approvals waiting on the user: the loudest thing on screen. Same card and motion as in the chat. */
export default function NeedsYou({ items, onDone, flat }: { items: S["PendingApproval"][]; onDone: () => void; flat?: boolean }) {
  return (
    <section className={flat ? "xneeds2 flat" : "xneeds2"} aria-label="Needs you">
      <AnimatePresence initial={false}>
        {items.map((a) => {
          let args: Record<string, unknown> = {}; try { args = JSON.parse(a.args); } catch { args = a.name === "bash" ? { command: a.args } : {}; }
          const call = { id: a.id, name: a.name, args }, k = kindOf(call), isCmd = a.name === "bash";
          return <Decide key={a.id} icon={k.icon} verb={k.verb} target={isCmd ? undefined : target(call)} cmd={isCmd ? String(args.command ?? a.args) : undefined}
            sub={`${a.title}${a.unattended ? " · working on its own" : ""}${a.reason ? ` · ${a.reason}` : ""}`} session={false}
            onDecide={async (d) => { await api.post("/api/runs/{rid}/approvals/{call_id}", { path: { rid: a.run_id, call_id: a.id }, json: { decision: d === "deny" ? "deny" : "allow" } }); onDone(); }} />;
        })}
      </AnimatePresence>
    </section>
  );
}
