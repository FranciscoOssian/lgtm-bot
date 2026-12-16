---
name: ux-guardrails
description: Guardrails for any UI or interaction change in the front-end (refined, calm, motion-communicates, mobile-first quality bar). Use before and after changing components, styling, layout, touch targets, copy, motion or adding a feature; also when asked to "improve the UX/design" or to make something look less vibe-coded.
---

# UX guardrails

Read `front/docs/ux-guidelines.md` (principles, interaction rules, mobile/PWA rules, anti-patterns, change policy) and `front/docs/design-system.md` (tokens, anatomy) first.

## Information language (read first)
Movement > shape > image > text (see `front/docs/ux-guidelines.md` §0). Reach for text last; titles are 1–2 words, help is one short line.

## Before changing
0. Note: the 2026-12-16 redesign pass lifted the "only if considerable" rule once; it applies again now.
1. Is this **considerably** better for the user? If not, don't change existing visuals/behavior (layout shifts between LLM rounds cost trust). Additive is fine.
2. Does it move or hide something? Compensate discoverability (a feature that gets harder to find counts as removed).
3. Name the pattern it belongs to (inset list, card, segmented control, tool group, bottom sheet, tab bar…) and reuse it.

## While changing
- Tokens only (`var(--accent)`, `var(--r-md)`, or Tailwind token classes); no new colors/radii/shadows/fonts. **Ink = primary action; amber = agent alive / needs you; green/red = status only.** Fills over borders.
- **Show, don't tell**: ask whether shape/motion (AgentDots state, ProgressRing, step check, sliding Segmented) can replace text. Motion must have a purpose, respect reduced-motion, never move content being read.
- Mobile first: ≥44px tap targets on touch, inputs ≥16px (no iOS zoom), `100dvh`, safe-area insets, nothing depends on hover (`@media (hover:none)`), bottom sheets instead of side panels, tab bar for primary navigation.
- lucide icons via `components/Icons.tsx`, never emoji. New primitives: shadcn pattern (Radix + cva + `cn`) in `components/ui/`. Sentence-case copy, verbs on buttons, no exclamation marks.
- Streaming UI must not jump: reserve space, keep tool activity grouped and collapsed by default, scroll-stick only when the user is at the bottom.
- Destructive actions are confirmed; approvals show the exact command/args; errors say what to do next.
- Respect `prefers-reduced-motion`.

## After changing — checklist
- [ ] Light **and** dark; 390×844 **and** desktop; no horizontal scroll.
- [ ] Keyboard path (focus ring visible, Esc closes drawers/sheets, Enter sends on desktop only).
- [ ] No "vibe-coded tells" (see anti-patterns): emoji icons, gradient blobs, everything-in-a-card, tiny low-contrast text, inconsistent radii.
- [ ] `npm run typecheck && npm run build && npm run verify` pass; for a new interaction add a check to `tools/verify/smoke.mjs`.
- [ ] Docs updated (`ux-guidelines`, `design-system`, `decisions`) if a rule/token/behavior changed.
