"use client";
import { useEffect } from "react";
import { ago, api } from "@/lib/api";
import { useAppState } from "@/lib/app-state";
import { useGet } from "@/lib/ui";
import Sheet from "./ui/Sheet";
import NeedsYou from "./NeedsYou";
import { Group, Row } from "./ui/List";

/** The bell: what needs you, then what finished while you were away. Opening it marks updates as read. */
export default function NotifySheet({ open, onOpenChange, onChange }: { open: boolean; onOpenChange: (o: boolean) => void; onChange: () => void }) {
  const { approvals: appr, reloadApprovals } = useAppState();
  const notes = useGet("/api/notifications", undefined, open ? 10000 : 0);
  useEffect(() => { if (open) { reloadApprovals(); notes.reload(); const t = setTimeout(() => api.post("/api/notifications/read").then(onChange).catch(() => {}), 2000); return () => clearTimeout(t); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const empty = !appr?.length && !notes.data?.length;
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title="Notifications">
      <div className="xsheet-h"><h3>Notifications</h3></div>
      <NeedsYou items={appr ?? []} onDone={() => { reloadApprovals(); onChange(); }} />
      {notes.data && notes.data.length > 0 && (
        <Group>{notes.data.slice(0, 20).map((n) => <Row key={n.id} href={n.link ?? undefined} icon="bell" title={n.title} sub={n.body} dot={n.read ? undefined : "amber"} right={<span className="xs">{ago(n.ts)}</span>} />)}</Group>
      )}
      {empty && appr && notes.data && <div className="xempty"><span className="xt">All quiet</span><span>Finished work and approvals show up here.</span></div>}
    </Sheet>
  );
}
