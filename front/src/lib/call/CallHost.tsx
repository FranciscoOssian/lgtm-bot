"use client";
import { createContext, useCallback, useContext, useState } from "react";
import CallScreen from "@/components/call/CallScreen";

type Start = (convId: string, title: string, from: { x: number; y: number }) => void;
const Ctx = createContext<{ start: Start; active: string | null }>({ start: () => {}, active: null });
export const useCallHost = () => useContext(Ctx);

/**
 * The call lives at the app level, not inside a page: you can minimise it, go to another chat, type, open Tasks…
 * and it keeps listening and talking. Ending it tells the pages (event "call-ended") so they can reload the thread.
 */
export default function CallHost({ children }: { children: React.ReactNode }) {
  const [call, setCall] = useState<{ convId: string; title: string; from: { x: number; y: number } } | null>(null);
  const [min, setMin] = useState(false);
  const start = useCallback<Start>((convId, title, from) => { setMin(false); setCall((c) => c ?? { convId, title, from }); }, []);
  return (
    <Ctx.Provider value={{ start, active: call?.convId ?? null }}>
      {children}
      {call && <CallScreen key={call.convId} convId={call.convId} title={call.title} from={call.from} minimized={min} onMinimize={() => setMin(true)} onExpand={() => setMin(false)}
        onClose={() => { const id = call.convId; setCall(null); setMin(false); window.dispatchEvent(new CustomEvent("call-ended", { detail: id })); }} />}
    </Ctx.Provider>
  );
}
