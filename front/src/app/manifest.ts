import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Personal Agent", short_name: "Agent", description: "A persistent, proactive personal agent",
    id: "/", start_url: "/", scope: "/", display: "standalone", orientation: "portrait",
    background_color: "#ffffff", theme_color: "#ffffff",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [{ name: "Tasks", url: "/tasks" }, { name: "Main thread", url: "/chat" }],
  };
}
