import ReactMarkdown from "react-markdown";
import { StatusEvent } from "@/app/types";

interface StreamingMessageProps {
  content: string;
  status?: StatusEvent["type"] | null;
}

const STATUS_LABELS: Record<StatusEvent["type"], string> = {
  thinking: "Thinking...",
  routing: "Routing to agent...",
  tool_calling: "Calling tool...",
};

export function StreamingMessage({ content, status }: StreamingMessageProps) {
  return (
    <div className="flex gap-3">
      <div className="w-7 h-7 bg-blue-600 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5 relative">
        <span className="text-white text-xs font-bold">A</span>
        <span className="absolute -bottom-0.5 -right-0.5 w-3 h-3 bg-green-400 rounded-full border-2 border-white animate-pulse" />
      </div>

      <div className="flex-1 min-w-0">
        {status && !content && (
          <div className="flex items-center gap-2 text-sm text-gray-500 mb-2">
            <div className="flex gap-1">
              <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:0ms]" />
              <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:150ms]" />
              <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:300ms]" />
            </div>
            <span>{STATUS_LABELS[status]}</span>
          </div>
        )}

        {content && (
          <div className="prose prose-sm max-w-none text-gray-800">
            <ReactMarkdown>{content}</ReactMarkdown>
            <span className="inline-block w-0.5 h-4 bg-gray-700 animate-pulse ml-0.5 align-middle" />
          </div>
        )}
      </div>
    </div>
  );
}
