"use client";

import React from "react";
import { ChevronLeft, ChevronRight, FileText, MapPin } from "lucide-react";
import type { ClauseEvidence, ExtractedContractTerms } from "@/types/contract";

interface PdfEvidenceViewerProps {
  apiUrl: string;
  dealId: string;
  isSampleDeal: boolean;
  documents: ExtractedContractTerms[];
  activeFilename: string;
  activePage: number;
  highlight: ClauseEvidence | null;
  onSelectDocument: (filename: string) => void;
  onSelectPage: (page: number) => void;
}

const DOC_BADGE: Record<string, string> = {
  MSA: "bg-slate-700/80 text-slate-200 border-slate-600",
  ORDER_FORM: "bg-blue-500/20 text-blue-300 border-blue-500/40",
  AMENDMENT: "bg-purple-500/20 text-purple-300 border-purple-500/40",
  UNKNOWN: "bg-slate-800 text-slate-400 border-slate-700",
};

export function PdfEvidenceViewer({
  apiUrl,
  dealId,
  isSampleDeal,
  documents,
  activeFilename,
  activePage,
  highlight,
  onSelectDocument,
  onSelectPage,
}: PdfEvidenceViewerProps) {
  const showHighlight =
    highlight &&
    highlight.source_doc_id === activeFilename &&
    highlight.page_number === activePage &&
    highlight.bbox_norm !== null;

  const pageImageUrl =
    isSampleDeal && activeFilename
      ? `${apiUrl}/api/v1/samples/${encodeURIComponent(dealId)}/page/${encodeURIComponent(
          activeFilename
        )}/${activePage}`
      : null;

  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-800 bg-slate-950/70 overflow-hidden">
      {/* Document Tabs */}
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/70 px-3 py-2">
        <div className="flex items-center gap-1.5 overflow-x-auto">
          {documents.map((doc) => {
            const isActive = doc.source_doc_id === activeFilename;
            return (
              <button
                key={doc.source_doc_id}
                onClick={() => onSelectDocument(doc.source_doc_id)}
                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition whitespace-nowrap ${
                  isActive
                    ? "border-amber-400/60 bg-amber-400/10 text-amber-200"
                    : "border-slate-800 bg-slate-900 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                <span className="max-w-[160px] truncate">{doc.source_doc_id}</span>
                <span
                  className={`rounded border px-1 py-0.2 text-[10px] ${
                    DOC_BADGE[doc.doc_type] ?? DOC_BADGE.UNKNOWN
                  }`}
                >
                  {doc.doc_type.replace("_", " ")}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            onClick={() => onSelectPage(Math.max(1, activePage - 1))}
            disabled={activePage <= 1}
            className="rounded-md border border-slate-700 bg-slate-800 p-1 text-slate-300 disabled:opacity-35 hover:bg-slate-700"
            title="Previous page"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <span className="px-2 text-xs font-mono text-slate-300">P.{activePage}</span>
          <button
            onClick={() => onSelectPage(activePage + 1)}
            className="rounded-md border border-slate-700 bg-slate-800 p-1 text-slate-300 hover:bg-slate-700"
            title="Next page"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Rendered PDF Page + Normalized BBox Highlight Overlay */}
      <div className="flex-1 overflow-auto bg-slate-900/40 p-4 flex flex-col items-center">
        {pageImageUrl ? (
          <div className="relative w-full max-w-[680px] rounded-lg border border-slate-700 bg-white shadow-2xl overflow-hidden">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              key={pageImageUrl}
              src={pageImageUrl}
              alt={`${activeFilename} page ${activePage}`}
              className="block w-full h-auto select-none"
            />
            {showHighlight && highlight?.bbox_norm && (
              <div
                className="bbox-highlight pointer-events-none absolute rounded-sm border-2 border-amber-400 bg-amber-300/25"
                style={{
                  left: `${highlight.bbox_norm.x0 * 100}%`,
                  top: `${highlight.bbox_norm.y0 * 100}%`,
                  width: `${Math.max((highlight.bbox_norm.x1 - highlight.bbox_norm.x0) * 100, 4)}%`,
                  height: `${Math.max((highlight.bbox_norm.y1 - highlight.bbox_norm.y0) * 100, 2.2)}%`,
                }}
              />
            )}
          </div>
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center rounded-lg border border-dashed border-slate-700 p-8 text-center text-slate-400">
            <FileText className="mb-3 h-10 w-10 text-slate-600" />
            <p className="text-sm font-medium text-slate-300">
              {isSampleDeal
                ? "Select a sample deal or click any term to inspect."
                : "Uploaded PDF processed via live Gemini pipeline."}
            </p>
            {highlight?.verbatim_quote && (
              <p className="mt-3 max-w-md rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 text-xs text-amber-200">
                &ldquo;{highlight.verbatim_quote}&rdquo;
              </p>
            )}
          </div>
        )}
      </div>

      {/* Active Evidence Bar */}
      <div className="border-t border-slate-800 bg-slate-900/90 px-3 py-2 text-xs">
        {highlight ? (
          <div className="flex items-start gap-2">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
            <div className="min-w-0">
              <span className="font-mono text-amber-300">
                {highlight.source_doc_id} · p.{highlight.page_number} ·{" "}
                {Math.round(highlight.confidence * 100)}% conf
              </span>
              <p className="mt-0.5 truncate text-slate-300">
                &ldquo;{highlight.verbatim_quote}&rdquo;
              </p>
            </div>
          </div>
        ) : (
          <span className="text-slate-500">
            Click any extracted field or conflict on the right to jump to its exact clause bounding box.
          </span>
        )}
      </div>
    </div>
  );
}
