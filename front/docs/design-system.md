# Design System

Values live in `front/src/app/globals.css` (`:root`, `[data-theme=dark]`); this file explains them. Stack: **Tailwind v4 (utilities + theme, no preflight) + shadcn-style primitives (Radix via `radix-ui`, `class-variance-authority`, `cn`) + `motion` + lucide**. Legacy class-based CSS in `globals.css` still styles screens that have not migrated to utilities; new components use tokens through Tailwind (`bg-card`, `text-muted`, `rounded-lg`…) or the CSS variables directly. Never hard-code colors.

## 1. Color (neutral + amber signal)
| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | #ffffff | #1c1c1b | page |
| `--side` | #f7f7f5 | #161615 | sidebar, panel |
| `--card` | #f7f7f5 | #242423 | cards, inset lists, composer, tool group (fills, no border) |
| `--panel` | #ffffff | #262625 | inputs, sheet, composer inside a card |
| `--panel2` | #efefeb | #2f2f2d | hover, user bubble, segmented track, active nav |
| `--line` | #e8e8e3 | #363634 | hairlines (sparingly) |
| `--text` / `--muted` | #1a1a18 / #6d6d66 | #ececea / #9d9d96 | text |
| `--accent2` + `--on-ink` | #1a1a18 / #fff | #ececea / #1a1a18 | **primary action = ink** (buttons, send, selected segment) |
| `--accent` / `--accentbg` | #f2b01e / #fdf3d6 | #f5c04a / #3a3014 | **signal**: agent face, "needs you", badge, progress ring, live step |
| `--link` | #8a5a00 | #f5c04a | text links (amber dark enough for contrast) |
| `--ok` / `--err` | #2f7d57 / #c0392b | #6fbf92 / #ef7b70 | status only (done step, Do it, Never, errors) |

Rules: ink = what you do; amber = the agent is alive / needs you; green/red = status. Amber is never used for body text on white.

## 2. Type
Geist Sans (`geist` package, self-hosted via `next/font/local`; no network). No serif. Headings weight 600, tracking -0.02em. Scale (px): greeting 32 (28 mobile) · page title 28 (26) · card title 19 · chat title 15 · body 15 (16 mobile) · markdown 15.5 (16) · small 12.5 · meta 11.5–12. Mono: ui-monospace 13.

## 3. Shape, depth, spacing
Radii: `--r-sm` 10 · `--r-md` 14 · `--r-lg` 20 · `--r-sheet` 28 · composer 28 · pills/avatars full. Depth by **fill contrast**, not borders; `--shadow` only on floating controls, `--shadow-up` on the sheet. Glass (`--glass` + blur) only on the mobile tab bar. Page padding 34/24 (18/16 mobile); stack gap 16; card padding 18/20.

## 4. Layout
`.app` = sidebar (268 px, collapsible) + `.main`. Chat: thread (max 760 px) + optional plan/files panel (340 px, inset 8 px, radius 20, animated width). ≤ 800 px: tab bar (56 px + safe-area), drawer, bottom sheet (72dvh). z-index: tab bar 30 · scrim 35 · drawer 40 · sheet 50 · tooltip 80.

## 5. Components (`src/components/ui/*` and patterns)
- **AgentDots** (`ui/AgentDots.tsx`): the agent's face; shapes `flower|scallop|squircle|pebble` from original polar curves; states `idle|working|waiting|paused` told by motion (see UX §1.2). Used in sidebar (36), chat header (26), hero (72), Home greeting (56), PWA icon.
- **ProgressRing** (`ui/ProgressRing.tsx`): n/total ring, spring-filled, pulses while running.
- **Segmented** (`ui/Segmented.tsx`): sliding pill (`layoutId`); tones `ink|ok|err`; `role=group|tablist`.
- **Tip** (`ui/Tip.tsx`): Radix tooltip for icon buttons (provider in Shell).
- **Card / Inset list / Pill / Banner / Question card / Tool group / Composer / Step list** (legacy classes: `.card`, `.inset`, `.pill`, `.banner`, `.qcard`, `.group`, `.composer`, `.steps`). Tool group and panel sections animate height; step check draws with a spring.
- **Sheet** (`ui/Sheet.tsx`, Radix Dialog + motion): the modal surface. Desktop: centered card (scale+fade 220 ms). ≤800 px: bottom sheet (spring, drag the handle > 90 px to close). Focus trap, Esc and outside-press come from Radix. Used by Connectors (`ConnectSheet`, `ServerSheet`).
- **Connectors patterns** (`.cx-*`): search field (fill, no border) · inset list rows (tile + name + one-line status + dot + chevron) · suggestion cards (tile, name, 2-line blurb, `+`) · tile = lucide category icon or monogram, never brand logos · status is a dot (green/red/none), words only for errors · disclosure (`details`) for anything secondary.
- **Drawer / Sheet / Tab bar**: sheet is draggable (`motion` drag, close on drag > 90 px).
- New shadcn-style primitives are added in `components/ui/` hand-written on Radix (the shadcn CLI/registry is not reachable from the authoring sandbox; copy-in is the same pattern).

## 6. Icons
`components/Icons.tsx` maps short names to **lucide** (stroke 1.75, `currentColor`). Never emoji, never a second icon set.

## 7. Motion tokens
Micro 120–180 ms · disclosure/panel 220–280 ms · out-expo `cubic-bezier(.16,1,.3,1)` · sheet spring 380/38 · segmented spring 500/38 · ambient loops 4–8 s. Reduced motion → static.

## 8. PWA assets
`public/icons/*` and `src/app/favicon.ico` are generated from the flower-shaped amber face (same geometry as `AgentDots`). `manifest.ts` theme/background `#ffffff`; `viewport` sets dark theme color `#1c1c1b`. Offline page follows the tokens.

## 9. Second pass (2026-12-16)
Styles for the redesigned screens live in `src/app/ds.css` (`.x*` classes, imported after `globals.css`, which still wins over Tailwind utilities for legacy classes). Tokens only.
Primitives in `components/ui/`: `Tile` (icon / publisher logo / monogram), `List` (`Group`, `Row`, `Section`; a row is a link or a button, its `right` slot sits outside the tap area so controls never nest), `Switch` (Radix), `Tri` (allow · ask · block, sliding pill), `Choice` (picture cards), `Chips` (sliding-fill filter), `Trail` (`StepTrail`, `RunStrip`), `Wave` (mic level), `Bar` (stacked usage), `Confirm` (`useConfirm`, replaces `window.confirm`), `Sheet` (dialog on desktop, draggable bottom sheet on mobile).
Voice: `components/voice/*` and `lib/voice/*`. Engine choice is per device (`localStorage` key `voice.v1`).
