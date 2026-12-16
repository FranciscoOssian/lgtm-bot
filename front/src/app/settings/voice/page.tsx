"use client";
import { Section } from "@/components/ui/List";
import SpeakPicker from "@/components/voice/SpeakPicker";
import VoicePicker from "@/components/voice/VoicePicker";
import { SetHead } from "../parts";

export default function Voice() {
  return (
    <>
      <SetHead title="Voice" />
      <p className="xhint">Saved on this device only: your phone and your computer can listen and speak differently.</p>
      <Section title="Listening"><VoicePicker /></Section>
      <Section title="Speaking (calls)"><SpeakPicker /></Section>
    </>
  );
}
