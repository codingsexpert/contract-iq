"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ClauseEvidence, ExtractedContractTerms } from "@/types/contract";

interface PdfViewerProps {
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

const RANK_ORDER: Record<string, number> = {
  AMENDMENT: 1,
  ORDER_FORM: 2,
  MSA: 3,
  UNKNOWN: 4,
};

const ZOOM_STEPS = [75, 100, 125, 150];

function buildPageUrl(
  apiUrl: string,
  dealId: string,
  isSampleDeal: boolean,
  filename: string,
  page: number,
): string {
  const base = isSampleDeal ? "samples" : "deals";
  return `${apiUrl}/api/v1/${base}/${encodeURIComponent(dealId)}/page/${encodeURIComponent(
    filename,
  )}/${page}`;
}

export default function PdfViewer({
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
}: PdfViewerProps) {
  const [zoom, setZoom] = useState(100);
  // Track loaded/errored URL directly instead of resetting booleans in useEffect
  // (avoids the classic Safari/Chrome race where cached onLoad fires before effect resets state).
  const [loadedUrl, setLoadedUrl] = useState<string | null>(null);
  const [errorUrl, setErrorUrl] = useState<string | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const highlightRef = useRef<HTMLDivElement | null>(null);

  const rankedDocs = useMemo(
    () =>
      [...documents].sort(
        (a, b) => (RANK_ORDER[a.doc_type] ?? 4) - (RANK_ORDER[b.doc_type] ?? 4),
      ),
    [documents],
  );
  const activeDocObj = documents.find((d) => d.source_doc_id === activeFilename);
  const totalPages = Math.max(1, activeDocObj?.page_count ?? 1);

  const showHighlight =
    Boolean(activeDocObj) &&
    highlight !== null &&
    highlight.source_doc_id === activeFilename &&
    highlight.page_number === activePage &&
    highlight.bbox_norm !== null;

  const pageImageUrl = activeFilename
    ? buildPageUrl(apiUrl, dealId, isSampleDeal, activeFilename, activePage)
    : null;

  const imgLoaded = Boolean(pageImageUrl) && loadedUrl === pageImageUrl;
  const imgError = Boolean(pageImageUrl) && errorUrl === pageImageUrl;

  // Handle already-cached images whose onLoad won't re-fire on Safari/Chrome
  useEffect(() => {
    if (!pageImageUrl) return;
    const el = imgRef.current;
    if (el && el.complete && el.naturalWidth > 0) {
      setLoadedUrl(pageImageUrl);
    }
  }, [pageImageUrl]);

  // Prefetch sibling contract doc first pages + adjacent pages so switching tabs is instant
  useEffect(() => {
    if (!dealId || documents.length === 0) return;
    const urls = new Set<string>();
    for (const doc of documents) {
      if (doc.source_doc_id !== activeFilename) {
        urls.add(buildPageUrl(apiUrl, dealId, isSampleDeal, doc.source_doc_id, 1));
      }
    }
    if (activeFilename && activePage + 1 <= totalPages) {
      urls.add(buildPageUrl(apiUrl, dealId, isSampleDeal, activeFilename, activePage + 1));
    }
    if (activeFilename && activePage - 1 >= 1) {
      urls.add(buildPageUrl(apiUrl, dealId, isSampleDeal, activeFilename, activePage - 1));
    }
    const imgs: HTMLImageElement[] = [];
    urls.forEach((u) => {
      const pre = new Image();
      pre.decoding = "async";
      pre.src = u;
      imgs.push(pre);
    });
    return () => {
      imgs.forEach((im) => {
        im.src = "";
      });
    };
  }, [apiUrl, dealId, isSampleDeal, documents, activeFilename, activePage, totalPages]);

  useEffect(() => {
    if (showHighlight && imgLoaded && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [showHighlight, imgLoaded, highlight]);

  function stepZoom(delta: -1 | 1) {
    const idx = ZOOM_STEPS.indexOf(zoom);
    const next = Math.max(0, Math.min(ZOOM_STEPS.length - 1, idx + delta));
    setZoom(ZOOM_STEPS[next]);
  }

  return (
    <section className="panel pdfPanel">
      <div className="precedenceBar">
        <span className="sectionLabel">Legal precedence</span>
        <span className="precedenceText">Amendment &gt; Order Form &gt; MSA</span>
      </div>

      <div className="docTabs">
        {rankedDocs.map((doc) => {
          const active = doc.source_doc_id === activeFilename;
          const rank = RANK_ORDER[doc.doc_type] ?? 3;
          const title =
            doc.doc_type === "AMENDMENT"
              ? "Amendment"
              : doc.doc_type === "ORDER_FORM"
              ? "Order Form"
              : doc.doc_type === "MSA"
              ? "MSA"
              : "Document";
          const roleTag =
            doc.doc_type === "AMENDMENT"
              ? "Highest"
              : doc.doc_type === "ORDER_FORM"
              ? "Overrides MSA"
              : doc.doc_type === "MSA"
              ? "Base"
              : "";
          return (
            <button
              key={doc.source_doc_id}
              title={doc.source_doc_id}
              className={active ? "docTab active" : "docTab"}
              onClick={() => onSelectDocument(doc.source_doc_id)}
            >
              <span className="docRank">{rank}</span>
              <span className="docTabText">
                <span className="docFile">
                  {title}
                  {roleTag && <span className="docRoleTag">{roleTag}</span>}
                </span>
                <span className="docType">{doc.source_doc_id}</span>
              </span>
            </button>
          );
        })}
      </div>

      <div className="pdfToolbar">
        <button
          className="toolBtn"
          disabled={zoom <= ZOOM_STEPS[0]}
          onClick={() => stepZoom(-1)}
          aria-label="Zoom out"
        >
          −
        </button>
        <span>{zoom}%</span>
        <button
          className="toolBtn"
          disabled={zoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1]}
          onClick={() => stepZoom(1)}
          aria-label="Zoom in"
        >
          +
        </button>
        {zoom !== 100 && (
          <button
            className="textBtn"
            style={{ fontSize: 11.5, padding: "0 4px" }}
            onClick={() => setZoom(100)}
          >
            Reset
          </button>
        )}
        <span className="toolbarSep" />
        <button
          className="toolBtn"
          disabled={activePage <= 1}
          onClick={() => onSelectPage(Math.max(1, activePage - 1))}
          aria-label="Previous page"
        >
          ‹
        </button>
        <span>
          Page {activePage} of {totalPages}
        </span>
        <button
          className="toolBtn"
          disabled={activePage >= totalPages}
          onClick={() => onSelectPage(Math.min(totalPages, activePage + 1))}
          aria-label="Next page"
        >
          ›
        </button>
        <span className="toolbarRight">
          {highlightLabel ? highlightLabel : activeDocObj?.doc_type.replace("_", " ") ?? ""}
        </span>
      </div>

      <div className="pdfCanvas">
        {pageImageUrl && !imgError ? (
          <div
            className="pdfImageWrap"
            style={{
              width: `${Math.round((640 * zoom) / 100)}px`,
              maxWidth: zoom === 100 ? "100%" : "none",
              minHeight: imgLoaded ? undefined : 380,
            }}
          >
            {!imgLoaded && <div className="pdfSkeletonOverlay">Rendering PDF page...</div>}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              ref={imgRef}
              key={pageImageUrl}
              src={pageImageUrl}
              alt={`${activeFilename} page ${activePage}`}
              loading="eager"
              fetchPriority="high"
              decoding="async"
              onLoad={() => setLoadedUrl(pageImageUrl)}
              onError={() => setErrorUrl(pageImageUrl)}
              style={{
                opacity: imgLoaded ? 1 : 0,
                transition: "opacity 0.14s ease",
              }}
            />
            {imgLoaded && showHighlight && highlight?.bbox_norm && (
              <div
                ref={highlightRef}
                className="bboxHighlight"
                style={{
                  left: `${Math.max(0, highlight.bbox_norm.x0 * 100 - 0.3)}%`,
                  top: `${Math.max(0, highlight.bbox_norm.y0 * 100 - 0.25)}%`,
                  width: `${Math.min(
                    100,
                    Math.max((highlight.bbox_norm.x1 - highlight.bbox_norm.x0) * 100 + 0.6, 3),
                  )}%`,
                  height: `${Math.max(
                    (highlight.bbox_norm.y1 - highlight.bbox_norm.y0) * 100 + 0.5,
                    1.8,
                  )}%`,
                }}
              />
            )}
          </div>
        ) : (
          <div className="pdfSkeleton" style={{ background: "var(--surface)", borderRadius: 8 }}>
            {imgError ? "Could not render this PDF page." : "Select a contract to preview."}
          </div>
        )}
      </div>

      <div className="evidenceBar">
        <div className="evidenceTop">
          <strong>
            {highlightLabel ? `${highlightLabel} · ` : ""}
            {highlight?.source_doc_id ?? "Clause evidence"}
          </strong>
          <span>
            {highlight
              ? `Page ${highlight.page_number} · ${Math.round(
                  highlight.confidence * 100,
                )}% confidence`
              : "Click any term or conflict on the right"}
          </span>
        </div>
        {highlight?.verbatim_quote && (
          <p className="evidenceQuote">&ldquo;{highlight.verbatim_quote}&rdquo;</p>
        )}
      </div>
    </section>
  );
}
