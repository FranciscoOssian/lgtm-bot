import { Activity, ArrowUp, Brain, Check, ChevronLeft, ChevronRight, CircleDollarSign, Clock, Copy, Ellipsis, FileText, Folder, House, Inbox, ListChecks, MessageCircle, Mic, Moon, PanelLeft, PanelRight, Paperclip, Pause, Play, Plug, Plus, RotateCcw, Settings, Square, Sun, X, type LucideIcon } from "lucide-react";

/** One icon set (lucide, stroke 1.75). Screens refer to icons by short name so the set can change in one place. */
const MAP: Record<string, LucideIcon> = {
  home: House, chat: MessageCircle, inbox: Inbox, clock: Clock, plug: Plug, brain: Brain, pulse: Activity, coin: CircleDollarSign, gear: Settings,
  plus: Plus, side: PanelLeft, sun: Sun, moon: Moon, panel: PanelRight, chev: ChevronRight, back: ChevronLeft, clip: Paperclip, mic: Mic, up: ArrowUp,
  stop: Square, x: X, check: Check, more: Ellipsis, list: ListChecks, folder: Folder, file: FileText, copy: Copy, retry: RotateCcw, pause: Pause, play: Play,
};
export default function Icon({ n, size = 18 }: { n: string; size?: number }) {
  const C = MAP[n];
  return C ? <C className="ic" width={size} height={size} strokeWidth={1.75} aria-hidden /> : null;
}
