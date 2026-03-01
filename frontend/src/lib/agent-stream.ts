import { SSEEventName, SSEEventPayload } from "@/app/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type StreamEventHandler = (
  event: SSEEventName,
  data: SSEEventPayload,
  id?: string
) => void;

export interface StreamOptions {
  content: string;
  sessionId: string;
  accessToken: string;
  onEvent: StreamEventHandler;
  onError?: (err: Error) => void;
  onDone?: () => void;
  signal?: AbortSignal;
}

/**
 * Streams agent responses via SSE using fetch() + ReadableStream.
 * Uses POST (not native EventSource) because we need to send a request body.
 */
export async function streamAgentResponse(opts: StreamOptions): Promise<void> {
  const { content, sessionId, accessToken, onEvent, onError, onDone, signal } =
    opts;

  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/agent/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ content, session_id: sessionId }),
      signal,
    });
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") return;
    onError?.(err instanceof Error ? err : new Error(String(err)));
    return;
  }

  if (!response.ok) {
    const text = await response.text();
    onError?.(new Error(`Stream request failed ${response.status}: ${text}`));
    return;
  }

  const reader = response.body?.getReader();
  if (!reader) {
    onError?.(new Error("No response body"));
    return;
  }

  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      // Last element may be incomplete — keep it in buffer
      buffer = parts.pop() ?? "";

      for (const block of parts) {
        if (!block.trim()) continue;
        const parsed = parseSSEBlock(block);
        if (parsed) {
          onEvent(parsed.event, parsed.data, parsed.id);
          if (parsed.event === "done") {
            onDone?.();
          }
        }
      }
    }
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") return;
    onError?.(err instanceof Error ? err : new Error(String(err)));
  } finally {
    reader.cancel();
  }
}

interface ParsedSSEBlock {
  id?: string;
  event: SSEEventName;
  data: SSEEventPayload;
}

function parseSSEBlock(block: string): ParsedSSEBlock | null {
  const lines = block.split("\n");
  let id: string | undefined;
  let event: string | undefined;
  let dataStr: string | undefined;

  for (const line of lines) {
    if (line.startsWith("id:")) {
      id = line.slice(3).trim();
    } else if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataStr = line.slice(5).trim();
    }
  }

  if (!event || !dataStr) return null;

  try {
    const data = JSON.parse(dataStr) as SSEEventPayload;
    return { id, event: event as SSEEventName, data };
  } catch {
    return null;
  }
}
