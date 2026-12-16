"use client";
import Sheet from "@/components/ui/Sheet";
import VoicePicker from "./VoicePicker";

/** First use of the mic on this device: pick an engine, then it starts right away. */
export default function VoiceSheet({ open, onOpenChange, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title="Choose how to dictate">
      <div className="xsheet-h"><h3>How should it listen?</h3></div>
      {open && <VoicePicker onSaved={onDone} saveLabel="Save and start" />}
    </Sheet>
  );
}
