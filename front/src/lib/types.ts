import type { S } from "./api/client";

export type Conv = S["ConversationOut"];
export type ConvDetail = S["ConversationDetail"];
/** access (read|write|exec) is not stored on ToolCallOut; it comes with approval_request so the card can hide "always allow" for exec. */
export type ToolCall = S["ToolCallOut"] & { awaiting?: boolean; access?: string; reason?: string };
type Raw = S["MessageOut"];
/** UI-side message: optional server fields normalised so components don't null-check everywhere. */
export type Msg = Omit<Raw, "tool_calls" | "attachments" | "reasoning" | "created_at"> & { reasoning: string; tool_calls: ToolCall[]; attachments: { name?: string | null }[]; created_at?: string };
export const toMsg = (m: Raw): Msg => ({ ...m, reasoning: m.reasoning ?? "", tool_calls: m.tool_calls ?? [], attachments: m.attachments ?? [] });
export type Todo = S["Todo"];
export type RunEvent = S["RunEvent"];
export type Question = { id: string; question: string; options: string[] };
export type ModelCfg = S["ModelOut"];
