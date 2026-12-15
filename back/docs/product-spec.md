# Backend — Product Spec (what the backend must make possible)

Source of truth for the whole product is `/docs/product-spec.md`; this file lists what the **backend** owes the experience.

- **A persistent agent, not a chat.** One *main thread* (`GET /api/main`) plus *channels* (conversations). Work continues after the browser closes (runs are server-side tasks; clients attach to a replayable SSE stream).
- **Proactivity.** Scheduled tasks (cron in the user's timezone / once / interval / condition / webhook), an optional *morning brief* (`POST /api/brief`), agent-set *follow-ups* (`follow_up` tool, ≤7 days, ≤10 pending), results posted to the main thread and the Inbox.
- **Autonomy rules, set once.** Seven categories (files read/write, commands, web, connectors read/write, schedule), each `allow | ask | block`. Applies to chats, scheduled and background runs alike. Blocked tools are hidden from the model.
- **Unattended approvals.** A background run that needs approval waits (up to 24 h) and appears in `GET /api/approvals`; the task shows `waiting_for_approval`. The user answers from Home, Inbox or the chat.
- **Asking the user.** `ask_user(question, options)` in interactive runs.
- **Memory** the user can inspect and edit; hybrid retrieval; facts the user stated, never secrets.
- **Pause.** One switch stops all scheduled/background work.
- **Workspace.** The agent's own folder, browsable/downloadable (`/api/files*`), path-confined.
- **Cost transparency.** Per-message token usage and cost, usage summary.
