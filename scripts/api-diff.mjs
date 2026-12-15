#!/usr/bin/env node
/** Structural diff between two OpenAPI snapshots, grouped by endpoint/schema.
 *    node scripts/api-diff.mjs                     # previous snapshot vs current (docs/api/)
 *    node scripts/api-diff.mjs old.json new.json */
import { readFileSync } from "node:fs";
const [a = "docs/api/openapi.v1.previous.json", b = "docs/api/openapi.v1.json"] = process.argv.slice(2);
const load = (f) => JSON.parse(readFileSync(f, "utf8"));
function flatten(v, p = "", out = {}) {
  if (v !== null && typeof v === "object") {
    const e = Array.isArray(v) ? v.map((x, i) => [i, x]) : Object.entries(v);
    if (!e.length) out[p] = Array.isArray(v) ? "[]" : "{}";
    for (const [k, x] of e) flatten(x, p ? `${p}.${k}` : String(k), out);
  } else out[p] = JSON.stringify(v);
  return out;
}
const area = (k) => { const s = k.split("."); if (s[0] === "paths") return `endpoint ${s[1]} ${["get", "post", "put", "delete", "patch"].includes(s[2]) ? s[2].toUpperCase() : ""}`.trim(); if (s[0] === "components" && s[1] === "schemas") return `schema ${s[2]}`; return s[0]; };
let before, after;
try { before = flatten(load(a)); after = flatten(load(b)); } catch (e) { console.error(`Cannot read snapshots (${e.message}). Run the exporter/pull first.`); process.exit(1); }
const groups = new Map();
const add = (k, l) => { const g = area(k); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(l); };
for (const k of Object.keys(after)) { if (!(k in before)) add(k, `  + ${k} = ${after[k]}`); else if (before[k] !== after[k]) add(k, `  ~ ${k}: ${before[k]} -> ${after[k]}`); }
for (const k of Object.keys(before)) if (!(k in after)) add(k, `  - ${k} (was ${before[k]})`);
if (!groups.size) console.log("No differences.");
else { for (const [g, l] of [...groups].sort()) console.log(`${g}\n${l.join("\n")}\n`); console.log("Next: follow .agents/skills/api-contract-sync/SKILL.md (npm run gen:api -> fix types -> mock -> docs)."); }
