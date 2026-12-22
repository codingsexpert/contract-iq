"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  MapPin,
  Minus,
  Plus,
  RotateCcw,
} from "lucide-react";
import type { ClauseEvidence, ExtractedContractTerms } from "@/types/contract";

interface PdfEvidenceViewerProps {
  apiUrl: string;
  dealId: string;
  isSampleDeal: boolean;
  documents: ExtractedContractTerms[];
  activeFilename: string;
  activePage: number;
  highlight: ClauseEvidence | null;
  highlightLabel?: string | null;
  onSelectDocument: (filename: string) => void;
  onSelectPage: (page: number) => void;
}

const ZOOM_STEPS = [75, 100, 125, 150];

export function PdfEvidenceViewer({
  apiUrl,
  dealId,
  isSampleDeal,
  documents,
  activeFilename,
  activePage,
  highlight,
  highlightLabel,
  onSelectDocument,
  onSelectPage,
}: PdfEvidenceViewerProps) {
  const [zoom, setZoom] = useState(100);
  const [imgLoaded, setImgLoaded] = useState(false);
  const [imgError, setImgError] = useState(false);
  const highlightRef = useRef<HTMLDivElement | null>(null);

  const activeDocObj = documents.find((d) => d.source_doc_id === activeFilename);
  const totalPages = Math.max(1, activeDocObj?.page_count ?? 1);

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

  useEffect(() => {
    setImgLoaded(false);
    setImgError(false);
  }, [pageImageUrl]);

  useEffect(() => {
    if (showHighlight && imgLoaded && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [showHighlight, imgLoaded, highlight]);

  function stepZoom(direction: -1 | 1) {
    const idx = ZOOM_STEPS.indexOf(zoom);
    const nextIdx = Math.max(0, Math.min(ZOOM_STEPS.length - 1, idx + direction));
    setZoom(ZOOM_STEPS[nextIdx]);
  }

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* Toolbar: Document Tabs + Page Controls + Zoom */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5 overflow-x-auto">
          {documents.map((doc) => {
            const isActive = doc.source_doc_id === activeFilename;
            return (
              <button
                key={doc.source_doc_id}
                onClick={() => onSelectDocument(doc.source_doc_id)}
                className={`flex shrink-0 items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                  isActive
                    ? "border-slate-900 bg-slate-900 text-white"
                    : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900"
                }`}
              >
                <FileText className="h-3.5 w-3.5 shrink-0" />
                <span className="max-w-[140px] truncate">{doc.source_doc_id}</span>
                <span
                  className={`rounded px-1 py-0.5 text-[9px] uppercase ${
                    isActive ? "bg-white/15 text-slate-100" : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {doc.doc_type.replace("_", " ")}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {/* Zoom */}
          <div className="hidden items-center gap-0.5 rounded-md border border-slate-200 bg-white p-0.5 sm:flex">
            <button
              onClick={() => stepZoom(-1)}
              disabled={zoom <= ZOOM_STEPS[0]}
              className="rounded p-1 text-slate-600 hover:bg-slate-100 disabled:opacity-35"
              title="Zoom out"
              aria-label="Zoom out"
            >
              <Minus className="h-3 w-3" />
            </button>
            <span className="w-10 text-center font-mono text-[10px] text-slate-600">{zoom}%</span>
            <button
              onClick={() => stepZoom(1)}
              disabled={zoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1]}
              className="rounded p-1 text-slate-600 hover:bg-slate-100 disabled:opacity-35"
              title="Zoom in"
              aria-label="Zoom in"
            >
              <Plus className="h-3 w-3" />
            </button>
            {zoom !== 100 && (
              <button
                onClick={() => setZoom(100)}
                className="rounded p-1 text-slate-500 hover:bg-slate-100"
                title="Reset zoom"
                aria-label="Reset zoom"
              >
                <RotateCcw className="h-3 w-3" />
              </button>
            )}
          </div>

          {/* Pagination */}
          <div className="flex items-center gap-1">
            <button
              onClick={() => onSelectPage(Math.max(1, activePage - 1))}
              disabled={activePage <= 1}
              className="rounded-md border border-slate-200 bg-white p-1 text-slate-600 transition hover:bg-slate-100 disabled:opacity-35"
              title="Previous page"
              aria-label="Previous page"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <span className="px-1.5 font-mono text-xs text-slate-600">
              {activePage} / {totalPages}
            </span>
            <button
              onClick={() => onSelectPage(Math.min(totalPages, activePage + 1))}
              disabled={activePage >= totalPages}
              className="rounded-md border border-slate-200 bg-white p-1 text-slate-600 transition hover:bg-slate-100 disabled:opacity-35"
              title="Next page"
              aria-label="Next page"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Rendered PDF Page + Normalized BBox Highlight Overlay */}
      <div className="flex flex-1 flex-col items-center overflow-auto bg-slate-100/80 p-4">
        {pageImageUrl && !imgError ? (
          <div
            className="relative overflow-hidden rounded-lg border border-slate-300 bg-white shadow-sm transition-all duration-150"
            style={{ width: `${Math.round((680 * zoom) / 100)}px`, maxWidth: zoom === 100 ? "100%" : "none" }}
          >
            {!imgLoaded && (
              <div className="flex aspect-[8.5/11] w-full animate-pulse items-center justify-center bg-slate-100 text-xs text-slate-400">
                Rendering PDF page...
              </div>
            )}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              key={pageImageUrl}
              src={pageImageUrl}
              alt={`${activeFilename} page ${activePage}`}
              onLoad={() => setImgLoaded(true)}
              onError={() => setImgError(true)}
              className={`block h-auto w-full select-none ${imgLoaded ? "opacity-100" : "hidden"}`}
            />
            {imgLoaded && showHighlight && highlight?.bbox_norm && (
              <div
                ref={highlightRef}
                className="bbox-highlight pointer-events-none absolute rounded-sm border-2 border-amber-700 bg-amber-300/25"
                style={{
                  left: `${highlight.bbox_norm.x0 * 100}%`,
                  top: `${highlight.bbox_norm.y0 * 100}%`,
                  width: `${Math.max((highlight.bbox_norm.x1 - highlight.bbox_norm.x0) * 100, 4)}%`,
                  height: `${Math.max((highlight.bbox_norm.y1 - highlight.bbox_norm.y0) * 100, 2.2)}%`,
                }}
              >
                {highlightLabel && (
                  <span className="absolute -top-5 left-0 whitespace-nowrap rounded bg-amber-800 px-1.5 py-0.5 font-mono text-[9px] font-medium text-white shadow-sm">
                    {highlightLabel}
                  </span>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center text-slate-500">
            <FileText className="mb-3 h-9 w-9 text-slate-400" />
            <p className="text-sm font-medium text-slate-700">
              {imgError
                ? "Could not render this PDF page."
                : isSampleDeal
                ? "Select a sample deal or click any term to inspect."
                : "Uploaded PDF processed via live extraction pipeline."}
            </p>
            {highlight?.verbatim_quote && (
              <p className="mt-3 max-w-md rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                &ldquo;{highlight.verbatim_quote}&rdquo;
              </p>
            )}
          </div>
        )}
      </div>

      {/* Active Evidence Bar */}
      <div className="border-t border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
        {highlight ? (
          <div className="flex items-start gap-2">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
            <div className="min-w-0">
              <span className="font-mono font-medium text-slate-800">
                {highlight.source_doc_id} · p.{highlight.page_number} ·{" "}
                {Math.round(highlight.confidence * 100)}% conf
              </span>
              <p className="mt-0.5 truncate text-slate-600">
                &ldquo;{highlight.verbatim_quote}&rdquo;
              </p>
            </div>
          </div>
        ) : (
          <span className="text-slate-500">
            Select any extracted field or conflict on the right to jump to its exact clause bounding box.
          </span>
        )}
      </div>
    </div>
  );
}
