# UX Guidelines

> The bar: **refined, calm, and self-explanatory.** Show the information that matters in the least visually noisy way; let shape and motion say what text would otherwise say.
> Structure is inspired by the current generation of AI chat products (quiet sidebar, plain assistant text, pill composer); color is our own (neutral + amber). Tokens/anatomy: [design-system.md](design-system.md). Product rules: [/docs/product-spec.md](../../docs/product-spec.md).

## 0. Information language (highest priority)
When deciding how to say something, go down this list and stop at the first level that works: **movement > shape > image > text.**
1. **Movement** carries information (a dot that slides to the new value, a run that fills in, a pill that moves to the chosen option). It is never decoration; if a motion says nothing, remove it.
2. **Shape / geometry** says what it is and how much: connected circles for steps, a stacked bar for who used what, a strip of dots for the last runs, a tri-state pill for allow / ask / block.
3. **Image**: icon, tile, picture, publisher logo.
4. **Text** only for what nothing above can say (a name, a number, one short line of help). Titles are one or two words; helper lines are one short line; paragraphs live behind a disclosure.
Tools: `motion`, SVG, lucide, small hand-made shapes (`components/ui/*`).

### Waits and scrolling (hard rules, checked by `npm run verify`)
- **A wait always moves.** One indicator: `ui/Spinner` (CSS, so it keeps turning while JS is busy). It never stops, not even with reduced motion (slower then): a still spinner reads as "frozen". After 3 s it shows elapsed seconds. Every request ends: the API client gives up after 60 s and says whether the server was slow ("No answer after 60 s") or unreachable ("Can't reach the app server") or the agent behind the app is down (502–504).
- **State changes are continuous.** An icon that changes (idle → working → done) turns out and the new one turns in (`ui/Tile`); "done" is a check that draws itself.
- **Hidden content is visible as shape, and reachable.** Every scroll container fades the edge where content is hidden (`useScrollEdges`); horizontal rows also scroll with the mouse wheel. A sheet never clips: its body scrolls, and opening a disclosure scrolls the new content into view.

## 1. Principles
1. **Least visual friction.** Every element earns its pixels. Prefer fills over borders, spacing over dividers, one accent over many. If something can be understood without reading, don't write it.
2. **Show, don't tell (shape & motion as language).** State is communicated by the agent's face and by small animated components, with text only as backup: *idle* = floats and blinks · *working* = wobbles, eyes dart · *needs you* = wide eyes, small hop, ring pulse · *paused* = eyes closed, still, desaturated. Progress is a ring that fills, a step is a dot that checks itself.
3. **One thing needs me, or nothing does.** Approvals/questions are the loudest thing on screen (amber surface). Everything else is quiet.
4. **Detail on demand.** Tool activity = one collapsed line per turn; plan/files live in a panel that is **closed by default and collapsible**; reasoning and usage are disclosures. No permanent chrome that cannot be dismissed.
5. **Stable layout.** Nothing shifts under the reader: panels open only on user action, streaming appends below, auto-scroll sticks only when already at the bottom, expanding blocks animate height instead of popping.
6. **Trust through control.** Explicit autonomy (Do it / Ask me / Never), approvals show the exact command, destructive actions confirmed, Pause one tap away.
7. **Forgiving & consistent.** Retry on the last reply, dismissible actionable errors, runs reattach after reload; same gesture/word/pattern everywhere. Sentence case, verbs on buttons, no exclamation marks, no emoji.

## 2. Motion rules
- **Purpose first**: motion must explain (state change, cause→effect, spatial origin) or confirm (check draws, pill slides). Never decorate.
- Durations: micro 120–180 ms, disclosure/panel 220–280 ms, sheet/drawer spring (stiffness ~380, damping ~38). Easing: `cubic-bezier(.16,1,.3,1)` (out-expo) for entrances, springs for direct manipulation.
- **Animate size/position (layout), not just opacity**: panels slide and reflow the thread smoothly; selected segment is a pill that slides (`layoutId`); list items `layout`.
- Ambient loops (avatar float/blink, ring pulse) are slow and low-amplitude; the only fast loop is "working".
- **`prefers-reduced-motion`**: avatar and ring become static; transitions near-instant (global CSS + `useReducedMotion`).
- Never animate content the user is reading (no shifting text while streaming); never block input on an animation.
- Library: `motion` (`motion/react`). Keep animated components small and reusable (`components/ui/*`).

## 3. Interaction rules
- **Hover is an enhancement, never the only path.** On touch (`hover:none`) secondary actions are always visible.
- **Tap targets ≥ 44×44 px on touch** (≥ 32 px on desktop). Inputs ≥ 16 px on mobile. `enterKeyHint="send"`; **Enter sends on desktop, newline on mobile**.
- **Navigation** — desktop: sidebar (collapsible). Both: five destinations — Home · Chat · Tasks · Memory · Connectors. Desktop: sidebar (collapsible) with channels, Settings, Pause and theme at the foot. Mobile: the same five in the bottom tab bar, hidden inside chats; the drawer (channels) opens from the avatar on Home. Notifications are a **bell** that opens a sheet, not a destination: a notification is never as important as a chat. Settings is a master-detail screen (list → detail on mobile).
- **Theme** — three explicit modes: Light, Dark and System (the default when nothing is stored). System follows the device appearance live; the selected mode is always visible (Settings → Agent segmented control; the sidebar icon and tooltip show the current mode and cycle through them).
- **Overlays** — drawer and sheet share one scrim; tap scrim / Esc / drag down closes. Bottom sheets are draggable by the handle. No modal on modal.
- **Plan & files panel**: icon button in the chat header carrying a **progress ring** (n/total steps, pulses while running). Desktop: slides in from the right (340 px), thread reflows. Mobile: draggable bottom sheet. Never opens by itself.
- **Approvals** inline in the tool group, which expands while something waits. Primary *Approve*, secondary *Approve all like this (this chat)*, *Decline*. Buttons stretch on mobile.
- **Empty states** teach the next step in one sentence. Never a blank panel. Never a raw ID.
- Icon-only buttons have an `aria-label` and (desktop) a tooltip.
- Mic/dictation and PWA install need a secure context (HTTPS or localhost).

## 4. Mobile rules
Design at **390×844**, test 360. No horizontal scroll (tables scroll in `.tablewrap`). `100dvh`, `viewport-fit=cover`, safe-area insets on tab bar, composer, drawer; `interactive-widget=resizes-content`. Single-column forms, 16 px side padding. Segmented controls fill the row. z-order: tab bar 30 < scrim 35 < drawer 40 < sheet 50.

## 5. PWA rules
Installable (manifest, icons incl. maskable, service worker). The SW only serves the offline page and **never caches `/api`**. Install needs HTTPS (localhost exempt): on a phone use a TLS tunnel/reverse proxy.

## 6. Copy
Short, concrete, calm. State what happens and what the user can do. Avoid "Oops!"/"Awesome!" and avoid explaining what an icon or animation already says.

## 7. Anti-patterns
- Emoji or mixed icon sets (use lucide via `Icons.tsx`); gradient blobs, glow shadows, glass on content.
- Everything in a bordered card; cards in cards; many radii; serif "brand voice" headings; decorative color.
- Fixed, non-dismissible panels; tabs where a single scroll with sections works.
- Status shown only as text ("Working…") when a component could show it; spinners without meaning.
- Hover-only actions; sub-44 px touch targets; inputs that zoom on focus; layout jumps while streaming.
- Raw JSON/IDs on the surface; placeholder-quality empty states.

## 8. Review checklist
- [ ] Light + dark, 390×844 + desktop, no horizontal scroll
- [ ] Could any text here be replaced by shape/motion, or any chrome removed?
- [ ] Touch ≥ 44, nothing hover-only, 16-px inputs; keyboard + focus ring + Esc
- [ ] Motion has a purpose, respects reduced-motion, doesn't move content being read
- [ ] Tokens only; icons from `Icons.tsx`
- [ ] `npm run typecheck && npm run build && npm run verify` green; screenshots looked at
- [ ] Docs updated if a rule/token/behavior changed

## 9. Change policy
Don't change existing visuals/behavior unless it is a considerable quality jump (layout shifts between LLM rounds erode trust). Free: additive features, accessibility/bug fixes, mobile adaptations. Needs a `decisions.md` entry: navigation structure, token values, meaning of a color. Ideas go to `decisions.md` §Backlog.
*Exception, 2026-12-16:* the owner asked for a complete redesign of every screen ("as if nothing was built"), so that pass was allowed to restructure navigation and screens. The default rule applies again from here on.
