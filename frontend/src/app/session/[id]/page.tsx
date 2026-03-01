"use client";

import { useState, useEffect, useRef, useCallback, use } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";
import { listMessages } from "@/lib/api";
import { streamAgentResponse } from "@/lib/agent-stream";
import { MessageList } from "@/components/chat/MessageList";
import { MessageInput } from "@/components/chat/MessageInput";
import { StreamingMessage } from "@/components/chat/StreamingMessage";
import { ToolCallCard } from "@/components/chat/ToolCallCard";
import {
  Message,
  StatusEvent,
  ToolCallEvent,
  ToolResultEvent,
} from "@/app/types";

interface ToolCallRecord {
  toolCall: ToolCallEvent;
  toolResult?: ToolResultEvent;
}

export default function SessionPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id: sessionId } = use(params);
  const router = useRouter();

  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Streaming state
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [streamStatus, setStreamStatus] = useState<
    StatusEvent["type"] | null
  >(null);
  const [toolCalls, setToolCalls] = useState<ToolCallRecord[]>([]);

  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const scrollToBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  useEffect(() => {
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const data = await listMessages(sessionId);
        setMessages(data);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load messages"
        );
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [sessionId]);

  useEffect(() => {
    scrollToBottom();
  }, [messages, streamingContent, scrollToBottom]);

  async function getAccessToken(): Promise<string | null> {
    const supabase = createClient();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    return session?.access_token ?? null;
  }

  async function handleSend(content: string) {
    if (isStreaming) return;

    const accessToken = await getAccessToken();
    if (!accessToken) {
      router.push("/login");
      return;
    }

    // Optimistically add user message to the list
    const tempUserMsg: Message = {
      id: `temp-${Date.now()}`,
      session_id: sessionId,
      role: "user",
      content,
      tool_calls: null,
      token_count: 0,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    setIsStreaming(true);
    setStreamingContent("");
    setStreamStatus(null);
    setToolCalls([]);
    setError(null);

    abortRef.current = new AbortController();

    await streamAgentResponse({
      content,
      sessionId,
      accessToken,
      signal: abortRef.current.signal,
      onEvent(event, data) {
        if (event === "status") {
          const s = data as StatusEvent;
          setStreamStatus(s.type);
        } else if (event === "text_delta") {
          const td = data as { content: string };
          setStreamingContent((prev) => prev + td.content);
          setStreamStatus(null);
        } else if (event === "tool_call") {
          const tc = data as ToolCallEvent;
          setToolCalls((prev) => [...prev, { toolCall: tc }]);
          setStreamStatus("tool_calling");
        } else if (event === "tool_result") {
          const tr = data as ToolResultEvent;
          setToolCalls((prev) => {
            const updated = [...prev];
            const last = updated.findLastIndex(
              (tc) => tc.toolCall.tool === tr.tool && !tc.toolResult
            );
            if (last >= 0) updated[last] = { ...updated[last], toolResult: tr };
            return updated;
          });
          setStreamStatus(null);
        } else if (event === "error") {
          const e = data as { message: string };
          setError(e.message);
        } else if (event === "done") {
          // Messages will be re-fetched to get the saved assistant message
        }
      },
      onError(err) {
        setError(err.message);
      },
      async onDone() {
        setIsStreaming(false);
        setStreamStatus(null);
        // Refresh messages from server to get the persisted assistant message
        try {
          const fresh = await listMessages(sessionId);
          setMessages(fresh);
        } catch {
          // Keep optimistic state if refresh fails
        }
        setStreamingContent("");
        setToolCalls([]);
      },
    });
  }

  function handleAbort() {
    abortRef.current?.abort();
    setIsStreaming(false);
    setStreamStatus(null);
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="w-6 h-6 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full max-w-3xl mx-auto">
      {/* Header */}
      <div className="flex-shrink-0 flex items-center gap-3 px-6 py-4 border-b border-gray-200 bg-white">
        <button
          onClick={() => router.push("/dashboard")}
          className="p-1.5 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
        >
          <svg
            className="w-4 h-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M15 19l-7-7 7-7"
            />
          </svg>
        </button>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-gray-900 truncate">
            Session
          </p>
          <p className="text-xs text-gray-400 truncate">{sessionId}</p>
        </div>
        {isStreaming && (
          <button
            onClick={handleAbort}
            className="flex items-center gap-1.5 text-xs text-red-500 hover:text-red-600 border border-red-200 hover:border-red-300 rounded-lg px-2.5 py-1 transition-colors"
          >
            <div className="w-2 h-2 bg-red-500 rounded-sm" />
            Stop
          </button>
        )}
      </div>

      {/* Error banner */}
      {error && (
        <div className="flex-shrink-0 px-6 py-3 bg-red-50 border-b border-red-200">
          <p className="text-sm text-red-600">{error}</p>
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {messages.length === 0 && !isStreaming ? (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <div className="w-12 h-12 bg-blue-50 rounded-2xl flex items-center justify-center mb-4">
              <svg
                className="w-6 h-6 text-blue-600"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z"
                />
              </svg>
            </div>
            <p className="text-gray-500 text-sm">
              Start the conversation below
            </p>
          </div>
        ) : (
          <>
            <MessageList messages={messages} />

            {/* Inline tool call cards during streaming */}
            {toolCalls.map((tc, i) => (
              <div key={i} className="mt-4">
                <ToolCallCard
                  toolCall={tc.toolCall}
                  toolResult={tc.toolResult}
                />
              </div>
            ))}

            {/* Streaming assistant message */}
            {isStreaming && (
              <div className="mt-6">
                <StreamingMessage
                  content={streamingContent}
                  status={streamStatus}
                />
              </div>
            )}
          </>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="flex-shrink-0 px-6 py-4 border-t border-gray-200 bg-white">
        <MessageInput
          onSend={handleSend}
          disabled={isStreaming}
          placeholder={
            isStreaming ? "Agent is responding..." : "Message BeanLoop..."
          }
        />
        <p className="mt-2 text-center text-xs text-gray-400">
          Press Enter to send, Shift+Enter for new line
        </p>
      </div>
    </div>
  );
}
