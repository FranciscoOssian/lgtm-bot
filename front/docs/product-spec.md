# Frontend — Product Spec (UX of a proactive agent)

Whole-product spec: `/docs/product-spec.md`. This file fixes the **UX decisions** of the web app (Dots/Duet-style, from public descriptions).

**Principles:** the agent comes to you (Home, Inbox, brief), not only the reverse · calm, editorial look (warm neutrals, serif headings, one accent) in light and dark · rules once, not a prompt per action · show work as a quiet "Worked · N steps" block, not a log · never hide cost or what it did.

**Navigation:** agent header with live status (Working / Waiting for you / Idle / Paused) and Pause · Home · Main thread · Inbox (badge) · Scheduled · Channels · Connectors · Memory · Activity · Usage · Settings.

**Home:** greeting · *Needs you* (inline Approve/Decline) · morning brief (or one-click "turn on") · *Working now* · *Hand something off* (starts a channel) · *Coming up* · recent updates.

**Conversation:** hero when empty · streaming markdown · grouped step activity with inline approvals ("Approve / Approve all like this / Decline") · question card from `ask_user` · side panel *Progress* (plan) and *Its files* (preview/download) · copy/retry · background-posted messages are marked · model picker per conversation.

**Settings → Autonomy:** per category *Do it / Ask me / Never*, agent name. **Scheduled:** presets (daily/weekdays/weekly/hourly), one-time, manual; delivery target; pause/resume; history with link to the trace.

**Out of scope for now:** landing page, mobile native app, multi-user.
