// The agent's face (same polar "flower" geometry as components/ui/AgentDots.tsx), as an SVG string for static pages.
export function facePath(N = 200) {
  const p = [];
  for (let i = 0; i < N; i++) { const t = (i / N) * Math.PI * 2, r = 1 + 0.13 * Math.cos(5 * t); p.push(`${i ? "L" : "M"}${(35 * r * Math.cos(t)).toFixed(2)} ${(35 * r * Math.sin(t)).toFixed(2)}`); }
  return p.join("") + "Z";
}
export function face({ size = 200, mood = "happy", look = 0, blink = 1, id = "f" } = {}) {
  const eyes = [-12, 12].map((x) => `<ellipse cx="${x + look}" cy="-3" rx="${mood === "wow" ? 5 : 4.2}" ry="${((mood === "wow" ? 8 : 6.5) * blink + 0.6).toFixed(2)}" fill="#1a1a18"/>${blink > 0.4 ? `<circle cx="${x + look + 1.4}" cy="-5.4" r="1.4" fill="#fff"/>` : ""}`).join("");
  const mouth = mood === "wow" ? `<ellipse cx="${look}" cy="13" rx="3" ry="3.6" fill="#1a1a18"/>` : mood === "smug" ? `<path d="M${-6 + look} 12 Q${2 + look} 16 ${8 + look} 9" fill="none" stroke="#1a1a18" stroke-width="2.6" stroke-linecap="round"/>` : `<path d="M${-7 + look} 11 Q${look} 17 ${7 + look} 11" fill="none" stroke="#1a1a18" stroke-width="2.6" stroke-linecap="round"/>`;
  return `<svg viewBox="-50 -50 100 100" width="${size}" height="${size}" style="overflow:visible"><defs><radialGradient id="${id}" cx="35%" cy="28%" r="85%"><stop offset="0" stop-color="#fbe3a2"/><stop offset="1" stop-color="#f2b01e"/></radialGradient></defs><path d="${facePath()}" fill="url(#${id})"/>${eyes}${mouth}</svg>`;
}
