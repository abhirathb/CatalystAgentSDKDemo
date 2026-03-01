// TypeScript types matching contracts/models.py

export type SessionStatus = "active" | "completed" | "error" | "cancelled";
export type MessageRole = "user" | "assistant" | "system" | "tool";

export interface CreateSessionRequest {
  title?: string;
}

export interface SessionSummary {
  id: string;
  title: string;
  status: SessionStatus;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail extends SessionSummary {}

export interface CreateSessionResponse {
  id: string;
  title: string;
  status: SessionStatus;
  created_at: string;
}

export interface Message {
  id: string;
  session_id: string;
  role: MessageRole;
  content: string;
  tool_calls: Record<string, unknown> | null;
  token_count: number;
  created_at: string;
}

export interface SendMessageRequest {
  content: string;
  session_id: string;
}

export interface UsageResponse {
  messages_used: number;
  messages_limit: number;
}

export interface CheckoutResponse {
  url: string;
}

export interface PortalResponse {
  url: string;
}

// SSE event types matching contracts/sse_events.py

export interface StatusEvent {
  type: "thinking" | "routing" | "tool_calling";
}

export interface TextDeltaEvent {
  content: string;
}

export interface ToolCallEvent {
  tool: string;
  input: Record<string, unknown>;
}

export interface ToolResultEvent {
  tool: string;
  summary: string;
}

export interface ErrorEvent {
  message: string;
  code: string;
}

export interface DoneEvent {
  tokens_used: number;
  session_id: string;
}

export type SSEEventName =
  | "status"
  | "text_delta"
  | "tool_call"
  | "tool_result"
  | "error"
  | "done";

export type SSEEventPayload =
  | StatusEvent
  | TextDeltaEvent
  | ToolCallEvent
  | ToolResultEvent
  | ErrorEvent
  | DoneEvent;

export interface SSEEvent {
  id?: string;
  event: SSEEventName;
  data: SSEEventPayload;
}
