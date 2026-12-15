import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** shadcn-style class merger: conditional classes + Tailwind conflict resolution. */
export const cn = (...v: ClassValue[]) => twMerge(clsx(v));
