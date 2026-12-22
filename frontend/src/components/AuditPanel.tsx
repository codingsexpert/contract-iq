"use client";

import React from "react";
import type { AuditEntry } from "@/types/contract";

interface AuditPanelProps {
  logs: AuditEntry[];
}

export function AuditPanel({ logs }: AuditPanelProps) {
  if (logs.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-xs text-slate-500">
        No audit entries recorded yet.
      </div>
    );
  }

  return (
    <ol className="relative ml-2 space-y-3 border-l border-slate-200 pl-4">
      {logs.map((log, i) => (
        <li key={`${log.created_at}-${i}`} className="relative">
          <span className="absolute -left-[21px] top-2 h-2.5 w-2.5 rounded-full border-2 border-white bg-slate-900" />
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-800">
                {log.action}
              </span>
              <span className="font-mono text-[10px] text-slate-500">
                {new Date(log.created_at).toLocaleTimeString()}
              </span>
            </div>
            <p className="mt-1.5 text-slate-700">
              <strong className="font-medium text-slate-900">{log.actor}</strong>
              {log.field_name ? (
                <>
                  {" "}
                  updated <code className="font-mono text-slate-900">{log.field_name}</code>:{" "}
                  <span className="text-slate-500">{String(log.old_value)}</span> →{" "}
                  <span className="font-medium text-slate-900">{String(log.new_value)}</span>
                </>
              ) : log.note ? (
                <> — {log.note}</>
              ) : null}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
