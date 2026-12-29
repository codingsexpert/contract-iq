"use client";

import { useEffect, useRef, useState } from "react";
import { AlertIcon, SendIcon } from "@/components/layout/icons";
import { postJson } from "@/lib/api";
import type { ClauseEvidence, RagAnswerResponse } from "@/types/contract";
import FormattedText from "./FormattedText";

const PRESET_QUESTIONS = [
  { label: "Payment terms", query: "Compare payment terms across all deals" },
  { label: "Auto-renewals", query: "Which customers auto-renew and what is their notice window?" },
  { label: "Globex override", query: "What pricing override happened in Globex?" },
];

interface RagTabProps {
  apiUrl: string;
  dealId: string;
  activeDealDocs: string[];
  sampleDealIds: string[];
  onJumpToCitation: (ev: ClauseEvidence, label: string) => void;
  onJumpCrossDeal: (targetDealId: string, ev: ClauseEvidence, label: string) => void;
}

export default function RagTab({
  apiUrl,
  dealId,
  activeDealDocs,
  sampleDealIds,
  onJumpToCitation,
  onJumpCrossDeal,
}: RagTabProps) {
  const [question, setQuestion] = useState("");
  const [scopeThisDeal, setScopeThisDeal] = useState(false);
  const [isAsking, setIsAsking] = useState(false);
  const [ragResult, setRagResult] = useState<RagAnswerResponse | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);
  const ctrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    ctrlRef.current?.abort();
    ctrlRef.current = null;
    setIsAsking(false);
    if (scopeThisDeal) {
      setRagResult(null);
      setRagError(null);
    }
    return () => {
      ctrlRef.current?.abort();
    };
  }, [dealId, scopeThisDeal]);

  async function runAsk(q: string) {
    const trimmed = q.trim();
    if (!trimmed || isAsking) return;
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setQuestion(trimmed);
    setIsAsking(true);
    setRagError(null);
    try {
      const data = await postJson<RagAnswerResponse>(
        `${apiUrl}/api/v1/rag/ask`,
        {
          question: trimmed,
          deal_id: scopeThisDeal ? dealId : null,
          top_k: 5,
        },
        ctrl.signal,
      );
      if (!ctrl.signal.aborted) setRagResult(data);
    } catch (err) {
      if ((err as Error)?.name === "AbortError") return;
      setRagError(err instanceof Error ? err.message : "Failed to query contracts.");
    } finally {
      if (ctrlRef.current === ctrl) setIsAsking(false);
    }
  }

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 10 }}>
        <div>
          <p className="sectionLabel">Hybrid search</p>
          <h2>Ask contracts</h2>
        </div>
        <label className="scopeToggle">
          <input
            type="checkbox"
            checked={scopeThisDeal}
            onChange={(e) => setScopeThisDeal(e.target.checked)}
          />
          This deal only
        </label>
      </div>

      <form
        className="ragForm"
        onSubmit={(e) => {
          e.preventDefault();
          void runAsk(question);
        }}
      >
        <input
          className="ragInput"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about renewal notices, payment terms, overrides..."
          aria-label="Ask contracts"
        />
        <button
          type="submit"
          className="smallPrimaryBtn"
          disabled={isAsking || question.trim().length < 3}
        >
          <SendIcon size={13} /> {isAsking ? "Searching..." : "Ask"}
        </button>
      </form>

      <div className="presetRow">
        {PRESET_QUESTIONS.map((pq) => (
          <button
            key={pq.label}
            className="presetChip"
            onClick={() => void runAsk(pq.query)}
            disabled={isAsking}
          >
            {pq.label}
          </button>
        ))}
      </div>

      {ragError && (
        <div className="issueRow" role="alert" style={{ marginTop: 12 }}>
          <AlertIcon size={14} /> {ragError}
        </div>
      )}

      {ragResult && (
        <div className="ragAnswerBox">
          <div className="ragMetaRow">
            <span className="badge accent">{ragResult.model_used}</span>
            <span className="sourceChip">{ragResult.latency_ms}ms</span>
            {ragResult.cache_hit && <span className="badge success">Cached</span>}
            {ragResult.citation_grounded !== undefined && (
              <span className={ragResult.citation_grounded ? "badge success" : "badge warning"}>
                {ragResult.citation_grounded ? "Verified" : "Check citations"}
              </span>
            )}
            {ragResult.claim_support_rate !== undefined && (
              <span className={ragResult.claim_support_rate >= 0.8 ? "badge success" : "badge warning"}>
                {Math.round(ragResult.claim_support_rate * 100)}% grounded
              </span>
            )}
          </div>

          <FormattedText text={ragResult.answer} className="ragAnswerBoxFormatted" />

          <details className="compactDisclosure">
            <summary>Sources ({ragResult.citations.length})</summary>
            <div className="citationList" style={{ marginTop: 8 }}>
              {ragResult.citations.map((hit) => {
                const inCurrentDeal = activeDealDocs.includes(hit.chunk.source_doc_id);
                const canSwitchDeal = !inCurrentDeal && sampleDealIds.includes(hit.chunk.deal_id);
                const clickable = inCurrentDeal || canSwitchDeal;
                return (
                  <button
                    key={hit.chunk.id}
                    type="button"
                    className={clickable ? "citationCard clickable" : "citationCard"}
                    onClick={() => {
                      if (!clickable) return;
                      const ev: ClauseEvidence = {
                        source_doc_id: hit.chunk.source_doc_id,
                        doc_type: hit.chunk.doc_type,
                        page_number: hit.chunk.page_number,
                        bbox_norm: hit.chunk.bbox_norm,
                        verbatim_quote: hit.chunk.content.slice(0, 140),
                        confidence: hit.final_score,
                      };
                      const label = `[${hit.citation_index}] ${hit.chunk.section_title ?? "Citation"}`;
                      if (inCurrentDeal) {
                        onJumpToCitation(ev, label);
                      } else {
                        onJumpCrossDeal(hit.chunk.deal_id, ev, label);
                      }
                    }}
                  >
                    <div className="citationHead">
                      <strong>
                        [{hit.citation_index}] {hit.chunk.customer_name ?? hit.chunk.deal_id}
                      </strong>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        {canSwitchDeal && <span className="badge accent">Open →</span>}
                        <span className="sourceChip">
                          {hit.chunk.doc_type.replace("_", " ")} · p.{hit.chunk.page_number}
                        </span>
                      </div>
                    </div>
                    <p className="citationSnippet">
                      {hit.chunk.content.slice(0, 110)}
                      {hit.chunk.content.length > 110 ? "..." : ""}
                    </p>
                  </button>
                );
              })}
            </div>
          </details>
        </div>
      )}
    </section>
  );
}
