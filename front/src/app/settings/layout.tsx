"use client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Group, Row } from "@/components/ui/List";
import { presetOf, PRESETS } from "@/lib/autonomy";
import { useGet } from "@/lib/ui";
import { getVoice } from "@/lib/voice/config";

const VOICE_NAME = { browser: "This browser", whisper: "Whisper on your computer", deepgram: "Deepgram" } as const;

/** Tiny footer: when this front-end bundle was built (NEXT_PUBLIC_BUILD_TIME, set at build time; see next.config.mjs).
 *  Formatted after mount: server and browser timezones/locales differ, and a text mismatch here makes React re-render
 *  the root and drop the theme attribute applied before paint. */
function BuildStamp() {
  const raw = process.env.NEXT_PUBLIC_BUILD_TIME;
  const [text, setText] = useState("");
  useEffect(() => {
    if (!raw) return;
    const d = new Date(raw);
    setText(Number.isNaN(d.getTime()) ? raw : `${d.toLocaleDateString()} ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`);
  }, [raw]);
  if (!raw || !text) return null;
  return <p className="xset-built" title={raw}>built {text}</p>;
}

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const path = usePathname(), router = useRouter();
  const section = path.split("/")[2] ?? "";
  const models = useGet("/api/models"), prov = useGet("/api/providers"), rules = useGet("/api/config/rules"), agent = useGet("/api/config/agent");
  const [voice, setVoiceName] = useState<string | null>(null);
  useEffect(() => { const f = () => { const v = getVoice(); setVoiceName(v ? VOICE_NAME[v.engine] : null); }; f(); window.addEventListener("voice-changed", f); return () => window.removeEventListener("voice-changed", f); }, []);
  useEffect(() => { if (!section && matchMedia("(min-width: 801px)").matches) router.replace("/settings/models"); }, [section, router]);

  const preset = presetOf(rules.data);
  const nModels = models.data?.length ?? 0;
  const rows: { id: string; icon: string; title: string; sub: string; dot?: "amber" }[] = [
    { id: "models", icon: "cpu", title: "Models", sub: models.data ? (nModels ? `${nModels} ${nModels === 1 ? "model" : "models"} · ${prov.data?.length ?? 0} ${(prov.data?.length ?? 0) === 1 ? "provider" : "providers"}` : "Add a provider to begin") : "", dot: models.data && !nModels ? "amber" : undefined },
    { id: "autonomy", icon: "shield", title: "Autonomy", sub: rules.data ? (PRESETS.find((p) => p.id === preset)?.title ?? "Custom") : "" },
    { id: "voice", icon: "mic", title: "Voice", sub: voice ?? "Not set up on this device" },
    { id: "agent", icon: "user", title: "Agent", sub: agent.data?.name || "Agent" },
    { id: "activity", icon: "pulse", title: "Activity and usage", sub: "What it did, what it cost" },
  ];
  return (
    <div className="xset" data-mode={section ? "detail" : "list"}>
      <nav className="xset-nav" aria-label="Settings">
        <h1>Settings</h1>
        <Group>{rows.map((r) => <Row key={r.id} href={"/settings/" + r.id} icon={r.icon} title={r.title} sub={r.sub} dot={r.dot} chev className={section === r.id ? "on" : ""} />)}</Group>
        <BuildStamp />
      </nav>
      <div className="xset-body">{children}</div>
    </div>
  );
}
