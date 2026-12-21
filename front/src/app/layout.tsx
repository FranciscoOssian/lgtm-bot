import "./globals.css";
import "./ds.css";
import { GeistSans } from "geist/font/sans";
import type { Metadata, Viewport } from "next";
import PwaRegister from "@/components/PwaRegister";
import Shell from "@/components/Shell";
import { AppStateProvider } from "@/lib/app-state";
import CallHost from "@/lib/call/CallHost";

export const metadata: Metadata = {
  title: "Agent", description: "A persistent, proactive personal agent",
  appleWebApp: { capable: true, title: "Agent", statusBarStyle: "default" },
  icons: { apple: "/icons/apple-touch-icon.png" },
};
export const viewport: Viewport = {
  width: "device-width", initialScale: 1, viewportFit: "cover", interactiveWidget: "resizes-content",
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#ffffff" }, { media: "(prefers-color-scheme: dark)", color: "#1c1c1b" }],
};
const THEME = `try{var t=localStorage.getItem("theme");if(!t)t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={GeistSans.variable}>
      <head><script dangerouslySetInnerHTML={{ __html: THEME }} /></head>
      <body><PwaRegister /><AppStateProvider><Shell><CallHost>{children}</CallHost></Shell></AppStateProvider></body>
    </html>
  );
}
