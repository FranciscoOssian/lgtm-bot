"use client";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DropdownMenu } from "radix-ui";
import { workspaces, type Workspace } from "@/lib/api";
import { CHANGED_KEY, currentWorkspace, DEFAULT_WORKSPACE, switchWorkspace } from "@/lib/workspace";
import { msgOf } from "@/lib/ui";
import Icon from "./Icons";
import { useConfirm } from "./ui/Confirm";
import { Group, Row } from "./ui/List";
import Sheet, { useMobile } from "./ui/Sheet";

/** Switch, create or delete a Workspace. Desktop: a drop-down opened by click. Mobile: a bottom sheet.
 *  `primary` marks the one instance that also follows `?ws=` links (push) and changes made in other tabs. */
export default function WorkspaceMenu({ primary, className = "" }: { primary?: boolean; className?: string }) {
  const [list, setList] = useState<Workspace[]>([]);
  const [active, setActive] = useState(DEFAULT_WORKSPACE);
  const [picking, setPicking] = useState(false);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [ask, confirmNode] = useConfirm();
  const mobile = useMobile();
  const path = usePathname();

  const load = useCallback(() => workspaces.list().then((l) => {
    setList(l);
    if (primary && !l.some((w) => w.id === currentWorkspace())) switchWorkspace(DEFAULT_WORKSPACE);
  }).catch(() => { /* the rest of the app already reports an unreachable server */ }), [primary]);

  useEffect(() => {
    setActive(currentWorkspace());
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 10_000);
    return () => clearInterval(t);
  }, [load]);

  useEffect(() => {
    if (!primary) return;
    const url = new URL(window.location.href), ws = url.searchParams.get("ws");
    if (!ws) return;
    url.searchParams.delete("ws");
    if (ws !== currentWorkspace()) switchWorkspace(ws, url.pathname + url.search);
    else window.history.replaceState(null, "", url.pathname + url.search);
  }, [primary, path]);

  useEffect(() => {
    if (!primary) return;
    const other = (e: StorageEvent) => { if (e.key === CHANGED_KEY) window.location.assign("/"); };
    window.addEventListener("storage", other);
    return () => window.removeEventListener("storage", other);
  }, [primary]);

  const current = list.find((w) => w.id === active)?.name ?? "Workspace";
  const elsewhere = list.reduce((n, w) => n + (w.id === active ? 0 : w.pending), 0);
  const pick = (id: string) => { setPicking(false); if (id !== active) switchWorkspace(id); };
  const startCreating = () => { setPicking(false); setName(""); setError(""); setCreating(true); };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true); setError("");
    try { switchWorkspace((await workspaces.create(name.trim())).id); }
    catch (err) { setError(msgOf(err)); setBusy(false); }
  };

  const remove = async (w: Workspace) => {
    setPicking(false);
    if (!(await ask({ title: `Delete "${w.name}"?`, body: "Its chats, memory, files, tasks and notifications are permanently deleted. Usage history is kept. This cannot be undone.", action: "Delete" }))) return;
    try {
      await workspaces.remove(w.id);
      if (w.id === active) switchWorkspace(DEFAULT_WORKSPACE);
      else await load();
    } catch (err) { setFailure(msgOf(err)); }
  };

  const label = `Workspace: ${current}${elsewhere ? `. ${elsewhere} waiting in other workspaces` : ""}`;
  const trigger = (
    <button type="button" className={"wsbtn xbell " + className} title={label} aria-label={label} onClick={mobile ? () => setPicking(true) : undefined}>
      <Icon n="layers" /><span className="clip">{current}</span>{elsewhere > 0 && <em>{elsewhere}</em>}<Icon n="down" size={14} />
    </button>
  );

  return (
    <>
      {mobile ? trigger : (
        <DropdownMenu.Root modal={false}>
          <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
          <DropdownMenu.Portal>
            <DropdownMenu.Content className="wsmenu" side="top" align="start" sideOffset={8}>
              {list.map((w) => (
                <div key={w.id} className="wsline">
                  <DropdownMenu.Item className="wsitem grow" onSelect={() => pick(w.id)}>
                    <span className="grow clip">{w.name}</span>
                    {w.pending > 0 && w.id !== active && <small>{w.pending} waiting</small>}
                    {w.id === active && <Icon n="check" size={16} />}
                  </DropdownMenu.Item>
                  {w.id !== DEFAULT_WORKSPACE && (
                    <DropdownMenu.Item className="wsitem wsdel" aria-label={`Delete ${w.name}`} title={`Delete ${w.name}`} onSelect={() => remove(w)}>
                      <Icon n="trash" size={15} />
                    </DropdownMenu.Item>
                  )}
                </div>
              ))}
              <DropdownMenu.Separator className="wssep" />
              <DropdownMenu.Item className="wsitem" onSelect={startCreating}><Icon n="plus" size={16} />New workspace</DropdownMenu.Item>
            </DropdownMenu.Content>
          </DropdownMenu.Portal>
        </DropdownMenu.Root>
      )}
      <Sheet open={picking} onOpenChange={setPicking} title="Workspaces">
        <Group label="Workspaces">
          {list.map((w) => <Row key={w.id} icon={w.id === active ? "check" : "layers"} title={w.name} sub={w.pending > 0 && w.id !== active ? `${w.pending} waiting for you` : undefined} onClick={() => pick(w.id)}
            right={w.id === DEFAULT_WORKSPACE ? undefined : <button type="button" className="wsbtn wsdel" aria-label={`Delete ${w.name}`} onClick={() => remove(w)}><Icon n="trash" size={18} /></button>} />)}
          <Row icon="plus" title="New workspace" onClick={startCreating} />
        </Group>
      </Sheet>
      <Sheet open={creating} onOpenChange={setCreating} title="New workspace">
        <form onSubmit={create} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h3>New workspace</h3>
          <label className="field"><span>Name</span><input autoFocus value={name} maxLength={40} placeholder="Writing" onChange={(e) => setName(e.target.value)} /></label>
          <small className="muted">Chats, memory, files and tasks start empty. Models, keys and connectors are the same.</small>
          {error && <div className="banner" role="alert">{error}</div>}
          <button className="btn primary" disabled={!name.trim() || busy}>Create</button>
        </form>
      </Sheet>
      {confirmNode}
      <Sheet open={!!failure} onOpenChange={(o) => !o && setFailure("")} title="Could not delete">
        <div className="banner" role="alert">{failure}</div>
      </Sheet>
    </>
  );
}
