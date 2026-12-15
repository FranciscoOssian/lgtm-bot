#!/usr/bin/env node
/** Skills live in .agents/skills (single source of truth). Other agent tools look in other folders: this mirrors them.
 *  Edit TARGETS to match the tools you use (check each tool's docs for its project-level skills folder).  Run: npm run skills:sync (from front/) */
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SOURCE = join(ROOT, ".agents/skills");
const TARGETS = [".claude/skills", ".agent/skills"];

if (!existsSync(SOURCE)) { console.error(`${SOURCE} not found`); process.exit(1); }
const skills = readdirSync(SOURCE, { withFileTypes: true }).filter((d) => d.isDirectory());
for (const t of TARGETS) {
  const target = join(ROOT, t); mkdirSync(target, { recursive: true });
  for (const s of skills) { rmSync(join(target, s.name), { recursive: true, force: true }); cpSync(join(SOURCE, s.name), join(target, s.name), { recursive: true }); }
  console.log(`${t}: ${skills.map((s) => s.name).join(", ")}`);
}
