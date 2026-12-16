/** Spoken answer to an approval. Keyword-based (Portuguese + English); anything unclear is "unclear" and nothing happens. */
const norm = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z' ]/g, " ").replace(/\s+/g, " ").trim();
const YES = ["sim", "pode", "pode sim", "claro", "aprovo", "aprova", "aprovado", "manda", "manda ver", "vai", "ok", "okay", "beleza", "certo", "isso", "confirmo", "permito",
  "yes", "yeah", "yep", "sure", "go ahead", "do it", "approve", "approved", "allow", "fine"];
const NO = ["nao", "nega", "negado", "recusa", "recuso", "cancela", "cancelar", "para", "pare", "espera", "nem pensar", "no", "nope", "dont", "don't", "deny", "decline", "stop", "wait"];
const ALWAYS = ["sempre", "sempre pode", "always", "always allow"];
export function yesNo(text: string): "allow" | "deny" | "allow_session" | "unclear" {
  const t = ` ${norm(text)} `;
  const has = (ws: string[]) => ws.some((w) => t.includes(` ${norm(w)} `));
  if (has(ALWAYS) && !has(NO)) return "allow_session";
  const y = has(YES), n = has(NO);
  return y && !n ? "allow" : n && !y ? "deny" : "unclear";
}
