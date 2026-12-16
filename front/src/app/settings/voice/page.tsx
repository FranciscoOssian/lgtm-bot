"use client";
import VoicePicker from "@/components/voice/VoicePicker";
import { SetHead } from "../parts";

export default function Voice() {
  return (
    <>
      <SetHead title="Voice" />
      <p className="xhint">This is saved on this device only: your phone and your computer can listen differently.</p>
      <VoicePicker />
    </>
  );
}
