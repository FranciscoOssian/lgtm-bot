"use client";
import { Tooltip } from "radix-ui";

/** shadcn-style tooltip for icon-only buttons (desktop pointers; touch has aria-labels). Needs <Tooltip.Provider> once (Shell). */
export default function Tip({ label, children, side = "bottom" }: { label: string; children: React.ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <Tooltip.Root delayDuration={350}>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal><Tooltip.Content side={side} sideOffset={6} className="tip">{label}</Tooltip.Content></Tooltip.Portal>
    </Tooltip.Root>
  );
}
