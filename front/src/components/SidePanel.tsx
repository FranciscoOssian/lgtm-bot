"use client";
import { AnimatePresence, motion, useDragControls } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { api, fileDownloadUrl, S } from "@/lib/api";
import type { Todo } from "@/lib/types";
import Icon from "./Icons";

function Check({ state }: { state: Todo["status"] }) {
  return (
    <span className={"stepdot " + state} aria-hidden>
      <AnimatePresence initial={false}>
        {state === "completed" && <motion.svg key="c" viewBox="0 0 12 12" width="10" height="10" initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 500, damping: 22 }}><path d="M2.5 6.5l2.3 2.3L9.5 3.8" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></motion.svg>}
        {state === "in_progress" && <motion.i key="p" className="stepdot-live" animate={{ scale: [1, 1.5, 1], opacity: [1, 0.5, 1] }} transition={{ duration: 1.4, repeat: Infinity }} />}
      </AnimatePresence>
    </span>
  );
}

function Body({ todos, tick }: { todos: Todo[]; tick: number }) {
  const [files, setFiles] = useState<S["FileEntry"][]>([]);
  const [showFiles, setShowFiles] = useState(false);
  const [sel, setSel] = useState<S["FileContent"] | null>(null);
  const load = useCallback(() => api.get("/api/files").then(setFiles).catch(() => {}), []);
  useEffect(() => { load(); }, [load, tick]);
  const real = files.filter((f) => !f.dir);
  const open = (p: string) => api.get("/api/files/content", { query: { path: p } }).then(setSel).catch(() => {});
  return (
    <div className="panelbody">
      <section>
        <h4 className="phead">Plan</h4>
        {todos.length === 0
          ? <p className="muted small">Multi-step work shows its plan here as it happens.</p>
          : <ol className="steps">{todos.map((t, i) => <motion.li key={i} layout className={"step " + t.status}><Check state={t.status} /><span>{t.content}</span></motion.li>)}</ol>}
      </section>
      <section>
        <button className="phead btnrow" onClick={() => setShowFiles(!showFiles)} aria-expanded={showFiles}>
          <motion.span animate={{ rotate: showFiles ? 90 : 0 }} style={{ display: "inline-flex" }}><Icon n="chev" size={14} /></motion.span>
          Files{real.length > 0 && <span className="count">{real.length}</span>}
        </button>
        <AnimatePresence initial={false}>
          {showFiles && (
            <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }} style={{ overflow: "hidden" }}>
              {real.length === 0 && <p className="muted small">Files the agent creates appear here.</p>}
              {real.map((f) => (
                <div key={f.path} className="frow" role="button" tabIndex={0} onClick={() => open(f.path)} onKeyDown={(e) => e.key === "Enter" && open(f.path)}>
                  <Icon n="file" size={16} /><span className="clip grow">{f.path}</span><span className="muted small">{f.size > 1024 ? Math.round(f.size / 1024) + " KB" : f.size + " B"}</span>
                </div>
              ))}
              {sel && (
                <div className="preview">
                  <div className="ph"><b className="clip">{sel.path}</b><span><a href={fileDownloadUrl(sel.path)}>Download</a> · <a href="#" onClick={(e) => { e.preventDefault(); setSel(null); }}>Close</a></span></div>
                  <pre>{sel.binary ? "(binary file — download to open)" : sel.text}{sel.truncated ? "\n…(truncated)" : ""}</pre>
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </section>
    </div>
  );
}

/** Desktop: slides in from the right, width animates (the thread reflows smoothly). Mobile: draggable bottom sheet. Closed by default: it never shifts the thread on its own. */
export default function SidePanel({ open, todos, tick, sheet, onClose }: { open: boolean; todos: Todo[]; tick: number; sheet?: boolean; onClose: () => void }) {
  const drag = useDragControls();
  if (sheet) {
    return (
      <AnimatePresence>
        {open && (
          <>
            <motion.div key="scrim" className="scrim on" style={{ zIndex: 45 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
            <motion.aside key="sheet" className="side2 sheet" aria-label="Plan and files" initial={{ y: "100%" }} animate={{ y: 0 }} exit={{ y: "100%" }} transition={{ type: "spring", stiffness: 380, damping: 38 }}
              drag="y" dragControls={drag} dragListener={false} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: 0, bottom: 0.6 }} onDragEnd={(_, i) => { if (i.offset.y > 90 || i.velocity.y > 500) onClose(); }}>
              <div className="sheethead" onPointerDown={(e) => drag.start(e)}><i /></div>
              <Body todos={todos} tick={tick} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    );
  }
  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.aside key="panel" className="side2" aria-label="Plan and files" style={{ overflow: "hidden" }} initial={{ width: 0, opacity: 0 }} animate={{ width: 340, opacity: 1 }} exit={{ width: 0, opacity: 0 }} transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}>
          <div style={{ width: 340, display: "flex", flexDirection: "column", minHeight: 0, height: "100%" }}>
            <div className="panelhead"><b>Plan and files</b><button className="iconbtn" aria-label="Close panel" onClick={onClose}><Icon n="x" /></button></div>
            <Body todos={todos} tick={tick} />
          </div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
