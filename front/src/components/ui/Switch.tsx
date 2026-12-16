"use client";
import { Switch as RSwitch } from "radix-ui";

/** On/off. The thumb slides; state is also exposed to assistive tech. */
export default function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <RSwitch.Root className="xswitch" checked={checked} onCheckedChange={onChange} aria-label={label} disabled={disabled}>
      <RSwitch.Thumb className="xthumb" />
    </RSwitch.Root>
  );
}
