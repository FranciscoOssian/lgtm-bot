import Spinner from "./ui/Spinner";
import { Phone, PhoneOff, Activity, ArrowUp, Ban, Bell, BookOpen, Calendar, CalendarClock, ChevronDown, Cloud, Cpu, Gauge, Hand, History, KeyRound, Languages, Laptop, Layers, Lightbulb, MicOff, Newspaper, Pencil, Repeat, Server, ShieldCheck, SlidersHorizontal, Smartphone, Sparkles, Star, Sunrise, Terminal, Timer, Trash2, UserRound, Zap, Brain, Check, ChevronLeft, ChevronRight, CircleAlert, CircleDollarSign, Info, Send, Clock, Code, Copy, Database, Ellipsis, FileText, Folder, Globe, House, Inbox, ListChecks, Loader, Mail, MessageCircle, MessageSquare, Mic, Moon, NotebookPen, Package, PanelLeft, PanelRight, Paperclip, Pause, Play, Plug, Plus, RotateCcw, Search, Settings, Square, Sun, Wrench, X, BadgeCheck, LockKeyhole, ExternalLink, Palette, Plane, HeartPulse, Scale, ShoppingCart, ChartLine, Music, Ticket, GraduationCap, FlaskConical, Bot, SquareKanban, Megaphone, Wallet, type LucideIcon } from "lucide-react";

/** One icon set (lucide, stroke 1.75). Screens refer to icons by short name so the set can change in one place. */
const MAP: Record<string, LucideIcon> = {
  call: Phone, hangup: PhoneOff, home: House, chat: MessageCircle, inbox: Inbox, clock: Clock, plug: Plug, brain: Brain, pulse: Activity, coin: CircleDollarSign, gear: Settings,
  plus: Plus, side: PanelLeft, sun: Sun, moon: Moon, panel: PanelRight, chev: ChevronRight, back: ChevronLeft, clip: Paperclip, mic: Mic, up: ArrowUp,
  globe: Globe, code: Code, db: Database, mail: Mail, tool: Wrench, msg: MessageSquare, notes: NotebookPen, search: Search, alert: CircleAlert, pkg: Package, spin: Loader,
  hand: Hand, ban: Ban, bell: Bell, book: BookOpen, cal: Calendar, calclock: CalendarClock, down: ChevronDown, cloud: Cloud, cpu: Cpu, gauge: Gauge, history: History, key: KeyRound, lang: Languages, laptop: Laptop, layers: Layers, idea: Lightbulb, micoff: MicOff, news: Newspaper, edit: Pencil, repeat: Repeat, server: Server, shield: ShieldCheck, sliders: SlidersHorizontal, phone: Smartphone, sparkle: Sparkles, sunrise: Sunrise, term: Terminal, timer: Timer, trash: Trash2, user: UserRound, zap: Zap,
  star: Star, seal: BadgeCheck, lock: LockKeyhole, out: ExternalLink, palette: Palette, plane: Plane, health: HeartPulse, law: Scale, cart: ShoppingCart, chart: ChartLine,
  music: Music, ticket: Ticket, school: GraduationCap, flask: FlaskConical, bot: Bot, kanban: SquareKanban, megaphone: Megaphone, wallet: Wallet,
  info: Info, send: Send, stop: Square, x: X, check: Check, more: Ellipsis, list: ListChecks, folder: Folder, file: FileText, copy: Copy, retry: RotateCcw, pause: Pause, play: Play,
};
export default function Icon({ n, size = 18, spin }: { n: string; size?: number; spin?: boolean }) {
  if (n === "spin") return <Spinner size={size} count />; void spin;
  const C = MAP[n];
  return C ? <C className={"ic" + (spin ? " spin" : "")} width={size} height={size} strokeWidth={1.75} aria-hidden /> : null;
}
