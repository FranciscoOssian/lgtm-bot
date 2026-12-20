/** The ONE parser for the run SSE stream (`GET /api/runs/{rid}/stream?from=N`, framing in docs/api-contract.md):
 *  `text/event-stream`, one JSON `RunEvent` per `data:` line, frames separated by a blank line, `:` lines are keep-alives.
 *  Chat and the voice call both consume it through here so the protocol cannot drift between the two screens.
 *
 *  The stream ends after the `done` event or when the response body closes; aborting the passed signal stops it early
 *  and is NOT reported as an error (it is how both callers cancel a run they no longer care about). */
import type { RunEvent } from "../types";
import { runStreamUrl } from "./client";

export type RunStreamOptions = {
  /** Abort the stream (e.g. the user stops the run or leaves the screen). */
  signal?: AbortSignal;
  /** Replay events from this index (default 0). */
  from?: number;
  /** Return true to stop after an event (default: stop after `done`). */
  stop?: (ev: RunEvent) => boolean;
};

export async function consumeRunStream(runId: string, onEvent: (ev: RunEvent) => void, opts: RunStreamOptions = {}): Promise<void> {
  const { signal, from = 0, stop = (ev) => ev.type === "done" } = opts;
  try {
    const res = await fetch(runStreamUrl(runId, from), { signal, cache: "no-store" });
    if (!res.ok || !res.body) throw new Error("stream unavailable");
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    const flush = (frame: string): boolean => {
      const line = frame.split("\n").find((l) => l.startsWith("data:"));
      if (!line) return false; // keep-alive comment or empty frame
      const ev = JSON.parse(line.slice(5)) as RunEvent;
      onEvent(ev);
      return stop(ev);
    };
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i: number;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const frame = buf.slice(0, i);
        buf = buf.slice(i + 2);
        if (flush(frame)) return;
      }
    }
    // A server that closes without a trailing blank line still sent its last frame.
    buf += dec.decode();
    if (buf.trim()) flush(buf);
  } catch (e) {
    if ((e as Error).name === "AbortError") return; // caller cancelled: not an error
    throw e;
  }
}
