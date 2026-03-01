import { Message } from "@/app/types";
import ReactMarkdown from "react-markdown";

interface MessageListProps {
  messages: Message[];
  streamingContent?: string;
  isStreaming?: boolean;
}

export function MessageList({
  messages,
  streamingContent,
  isStreaming,
}: MessageListProps) {
  return (
    <div className="space-y-6">
      {messages.map((msg) => (
        <MessageBubble key={msg.id} message={msg} />
      ))}

      {isStreaming && streamingContent !== undefined && (
        <div className="flex gap-3">
          <div className="w-7 h-7 bg-blue-600 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5">
            <span className="text-white text-xs font-bold">A</span>
          </div>
          <div className="flex-1 min-w-0">
            <div className="prose prose-sm max-w-none text-gray-800">
              {streamingContent ? (
                <ReactMarkdown>{streamingContent}</ReactMarkdown>
              ) : (
                <span className="inline-flex gap-1 pt-1">
                  <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:0ms]" />
                  <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:150ms]" />
                  <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:300ms]" />
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function MessageBubble({ message }: { message: Message }) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex gap-3 flex-row-reverse">
        <div className="w-7 h-7 bg-gray-200 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5">
          <span className="text-gray-600 text-xs font-bold">U</span>
        </div>
        <div className="flex-1 min-w-0 flex justify-end">
          <div className="max-w-[80%] bg-blue-600 text-white rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm">
            {message.content}
          </div>
        </div>
      </div>
    );
  }

  if (message.role === "tool") {
    return (
      <div className="flex justify-center">
        <div className="text-xs text-gray-400 bg-gray-50 border border-gray-200 rounded-full px-3 py-1">
          Tool result: {message.content.slice(0, 80)}
          {message.content.length > 80 && "…"}
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <div className="w-7 h-7 bg-blue-600 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5">
        <span className="text-white text-xs font-bold">A</span>
      </div>
      <div className="flex-1 min-w-0">
        <div className="prose prose-sm max-w-none text-gray-800">
          <ReactMarkdown>{message.content}</ReactMarkdown>
        </div>
        {message.token_count > 0 && (
          <p className="text-xs text-gray-400 mt-1">
            {message.token_count} tokens
          </p>
        )}
      </div>
    </div>
  );
}
