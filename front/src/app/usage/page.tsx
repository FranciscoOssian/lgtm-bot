import { redirect } from "next/navigation";

/** Old address kept so bookmarks and notification links still land somewhere useful. */
export default function Moved() { redirect("/settings/activity"); }
