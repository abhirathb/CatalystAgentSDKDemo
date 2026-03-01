"use client";

import { useState } from "react";
import { ToolCallEvent, ToolResultEvent } from "@/app/types";

interface ToolCallCardProps {
  toolCall: ToolCallEvent;
  toolResult?: ToolResultEvent;
}

export function ToolCallCard({ toolCall, toolResult }: ToolCallCardProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="flex justify-center my-2">
      <div className="w-full max-w-lg">
        <button
          onClick={() => setExpanded((e) => !e)}
          className="w-full flex items-center gap-2 px-3 py-2 bg-gray-50 border border-gray-200 rounded-xl text-left hover:bg-gray-100 transition-colors"
        >
          <div className="w-5 h-5 bg-purple-100 rounded flex items-center justify-center flex-shrink-0">
            <svg
              className="w-3 h-3 text-purple-600"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"
              />
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
              />
            </svg>
          </div>

          <div className="flex-1 min-w-0">
            <span className="text-xs font-medium text-gray-700">
              Tool: <span className="text-purple-700">{toolCall.tool}</span>
            </span>
            {toolResult && (
              <span className="ml-2 text-xs text-gray-400">
                {toolResult.summary}
              </span>
            )}
          </div>

          <svg
            className={`w-4 h-4 text-gray-400 transition-transform ${expanded ? "rotate-180" : ""}`}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M19 9l-7 7-7-7"
            />
          </svg>
        </button>

        {expanded && (
          <div className="mt-1 px-3 py-2 bg-gray-50 border border-gray-200 border-t-0 rounded-b-xl">
            <p className="text-xs font-medium text-gray-500 mb-1">Input</p>
            <pre className="text-xs text-gray-700 bg-white border border-gray-200 rounded-lg p-2 overflow-auto max-h-40">
              {JSON.stringify(toolCall.input, null, 2)}
            </pre>

            {toolResult && (
              <>
                <p className="text-xs font-medium text-gray-500 mt-2 mb-1">
                  Result
                </p>
                <p className="text-xs text-gray-700">{toolResult.summary}</p>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
