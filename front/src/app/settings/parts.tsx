"use client";
import Link from "next/link";
import Icon from "@/components/Icons";

/** Title row of a settings detail page. On mobile it carries the way back to the list. */
export function SetHead({ title, right }: { title: string; right?: React.ReactNode }) {
  return <div className="xhead"><Link href="/settings" className="iconbtn xback" aria-label="Back to settings"><Icon n="back" /></Link><h1>{title}</h1>{right}</div>;
}
