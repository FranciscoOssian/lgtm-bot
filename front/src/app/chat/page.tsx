"use client";
import { useEffect, useState } from "react";
import Chat from "@/components/Chat";
import { api } from "@/lib/api";

export default function MainThread() {
  const [id, setId] = useState<string | null>(null);
  useEffect(() => { api.get("/api/main").then((r) => setId(r.id)).catch(() => {}); }, []);
  return id ? <Chat id={id} main key={id} /> : <div className="pad muted">Loading…</div>;
}
