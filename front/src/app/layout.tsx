import "./globals.css";
import "./ds.css";
import { GeistSans } from "geist/font/sans";
import type { Metadata, Viewport } from "next";
import PwaRegister from "@/components/PwaRegister";
import Shell from "@/components/Shell";
import { AppStateProvider } from "@/lib/app-state";
import { AgentsProvider } from "@/lib/agents";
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
const THEME = `(function(){var d="light";try{if(matchMedia("(prefers-color-scheme: dark)").matches)d="dark"}catch(e){}try{var s=localStorage.getItem("theme");if(s==="dark"||s==="light")d=s}catch(e){}document.documentElement.dataset.theme=d})()`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={GeistSans.variable}>
      <head><script dangerouslySetInnerHTML={{ __html: THEME }} /></head>
      <body><PwaRegister /><AppStateProvider><AgentsProvider><Shell><CallHost>{children}</CallHost></Shell></AgentsProvider></AppStateProvider></body>
    </html>
  );
}
