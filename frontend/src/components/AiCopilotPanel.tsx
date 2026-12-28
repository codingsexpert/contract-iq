"use client";

import { useEffect, useState } from "react";
import {
  AlertIcon,
  CheckIcon,
  CpuIcon,
  DiffIcon,
  SendIcon,
  ShieldIcon,
  SparklesIcon,
} from "./icons";
import type {
  AnomalyReport,
  CalibrationSummary,
  ClauseEvidence,
  DealInsightsResponse,
  FeedbackStats,
  MultiAgentReport,
  RagAnswerResponse,
  SemanticDiffReport,
} from "@/types/contract";

// Client-side cache per dealId so switching back renders in 0ms
const INSIGHTS_CACHE = new Map<string, DealInsightsResponse>();

type AiSubTab = "rag" | "risks" | "diff" | "agents";

interface AiCopilotPanelProps {
  apiUrl: string;
  dealId: string;
  insightsVersion: number;
  activeDealDocs: string[];
  sampleDealIds: string[];
  onJumpToCitation: (ev: ClauseEvidence, label: string) => void;
  onJumpCrossDeal: (targetDealId: string, ev: ClauseEvidence, label: string) => void;
}

const PRESET_QUESTIONS = [
  "Compare payment terms across all deals",
  "Which customers auto-renew and what is their notice window?",
  "What pricing override happened in Globex?",
];

function toneForLevel(level: string): string {
  if (level === "HIGH" || level === "FLAGGED" || level === "NEEDS_HUMAN_REVIEW") return "danger";
  if (level === "MEDIUM" || level === "WARNING" || level === "PASS_WITH_WARNINGS" || level === "SUPERSEDED" || level === "MODIFIED") return "warning";
  return "success";
}

export default function AiCopilotPanel({
  apiUrl,
  dealId,
  insightsVersion,
  activeDealDocs,
  sampleDealIds,
  onJumpToCitation,
  onJumpCrossDeal,
}: AiCopilotPanelProps) {
  const [subTab, setSubTab] = useState<AiSubTab>("rag");
  const [question, setQuestion] = useState("");
  const [scopeThisDeal, setScopeThisDeal] = useState(false);
  const [isAsking, setIsAsking] = useState(false);
  const [ragResult, setRagResult] = useState<RagAnswerResponse | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);

  const [anomalies, setAnomalies] = useState<AnomalyReport | null>(null);
  const [calibration, setCalibration] = useState<CalibrationSummary | null>(null);
  const [diffReport, setDiffReport] = useState<SemanticDiffReport | null>(null);
  const [feedback, setFeedback] = useState<FeedbackStats | null>(null);
  const [isLoadingInsights, setIsLoadingInsights] = useState(false);

  const [agentReport, setAgentReport] = useState<MultiAgentReport | null>(null);
  const [agentError, setAgentError] = useState<string | null>(null);
  const [isRunningAgents, setIsRunningAgents] = useState(false);

  useEffect(() => {
    setAgentReport(null);
    setAgentError(null);
    if (!dealId) return;

    const cacheKey = `${dealId}:v${insightsVersion}`;
    const cached = INSIGHTS_CACHE.get(cacheKey);
    if (cached) {
      setAnomalies(cached.anomalies);
      setCalibration(cached.calibration);
      setDiffReport(cached.diff);
      setFeedback(cached.feedback);
      setIsLoadingInsights(false);
      return;
    }

    setAnomalies(null);
    setCalibration(null);
    setDiffReport(null);

    let cancelled = false;
    setIsLoadingInsights(true);

    fetch(`${apiUrl}/api/v1/ai/insights/${encodeURIComponent(dealId)}`)
      .then((r) => (r.ok ? (r.json() as Promise<DealInsightsResponse>) : null))
      .then((data) => {
        if (cancelled || !data) return;
        INSIGHTS_CACHE.set(cacheKey, data);
        setAnomalies(data.anomalies);
        setCalibration(data.calibration);
        setDiffReport(data.diff);
        setFeedback(data.feedback);
      })
      .catch(() => {
        // leave empty gracefully on offline sample switch
      })
      .finally(() => {
        if (!cancelled) setIsLoadingInsights(false);
      });

    return () => {
      cancelled = true;
    };
  }, [apiUrl, dealId, insightsVersion]);

  async function runAsk(q: string) {
    const trimmed = q.trim();
    if (!trimmed || isAsking) return;
    setQuestion(trimmed);
    setIsAsking(true);
    setRagError(null);
    try {
      const resp = await fetch(`${apiUrl}/api/v1/rag/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: trimmed,
          deal_id: scopeThisDeal ? dealId : null,
          top_k: 5,
        }),
      });
      if (!resp.ok) throw new Error(`RAG query failed (${resp.status})`);
      setRagResult(await resp.json());
    } catch (err) {
      setRagError(err instanceof Error ? err.message : "Failed to query contracts.");
    } finally {
      setIsAsking(false);
    }
  }

  async function runMultiAgent() {
    if (!dealId || isRunningAgents) return;
    setIsRunningAgents(true);
    setAgentError(null);
    try {
      const resp = await fetch(`${apiUrl}/api/v1/ai/multi-agent/${encodeURIComponent(dealId)}`, {
        method: "POST",
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.detail || `Multi-agent audit failed (${resp.status})`);
      }
      setAgentReport(await resp.json());
    } catch (err) {
      setAgentError(err instanceof Error ? err.message : "Failed to run multi-agent audit.");
    } finally {
      setIsRunningAgents(false);
    }
  }

  return (
    <div className="aiStack">
      <div className="aiSubTabs" role="tablist" aria-label="AI Intelligence sections">
        <button
          role="tab"
          aria-selected={subTab === "rag"}
          className={subTab === "rag" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("rag")}
        >
          <SparklesIcon size={14} /> Ask RAG
        </button>
        <button
          role="tab"
          aria-selected={subTab === "risks"}
          className={subTab === "risks" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("risks")}
        >
          <ShieldIcon size={14} /> Risks ({(anomalies?.findings.length ?? 0) + (diffReport?.risk_traps.length ?? 0)})
        </button>
        <button
          role="tab"
          aria-selected={subTab === "diff"}
          className={subTab === "diff" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("diff")}
        >
          <DiffIcon size={14} /> Clause Diff ({diffReport?.diff_items.length ?? 0})
        </button>
        <button
          role="tab"
          aria-selected={subTab === "agents"}
          className={subTab === "agents" ? "aiSubTab active" : "aiSubTab"}
          onClick={() => setSubTab("agents")}
        >
          <CpuIcon size={14} /> Multi-Agent
        </button>
      </div>

      {subTab === "rag" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 10 }}>
            <div>
              <p className="sectionLabel">Hybrid RAG · BM25 + Vector + RRF</p>
              <h2>Ask across contracts</h2>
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
            <button type="submit" className="smallPrimaryBtn" disabled={isAsking || question.trim().length < 3}>
              <SendIcon size={13} /> {isAsking ? "Searching..." : "Ask"}
            </button>
          </form>

          <div className="presetRow">
            {PRESET_QUESTIONS.map((pq) => (
              <button key={pq} className="presetChip" onClick={() => void runAsk(pq)} disabled={isAsking}>
                {pq}
              </button>
            ))}
          </div>

          {ragError && (
            <div className="issueRow" style={{ marginTop: 12 }}>
              <AlertIcon size={14} /> {ragError}
            </div>
          )}

          {ragResult && (
            <div className="ragAnswerBox">
              <div className="ragMetaRow">
                <span className="badge accent">{ragResult.retrieval_mode}</span>
                <span className="sourceChip">{ragResult.embedding_backend}</span>
                <span className="sourceChip">{ragResult.model_used}</span>
                <span className="sourceChip">{ragResult.latency_ms}ms</span>
                {ragResult.cache_hit && <span className="badge success">Cached</span>}
                {ragResult.citation_grounded !== undefined && (
                  <span className={ragResult.citation_grounded ? "badge success" : "badge warning"}>
                    {ragResult.citation_grounded ? "Citations verified" : "Check citations"}
                  </span>
                )}
                <span className="sourceChip">
                  {ragResult.deals_searched} deals · {ragResult.chunks_searched} chunks
                </span>
              </div>
              <p className="ragAnswerText">{ragResult.answer}</p>

              <div className="citationList">
                {ragResult.citations.map((hit) => {
                  const inCurrentDeal = activeDealDocs.includes(hit.chunk.source_doc_id);
                  const canSwitchDeal =
                    !inCurrentDeal && sampleDealIds.includes(hit.chunk.deal_id);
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
                          {canSwitchDeal && <span className="badge accent">Open deal →</span>}
                          <span className="sourceChip">
                            {hit.chunk.doc_type.replace("_", " ")} · p.{hit.chunk.page_number}
                          </span>
                        </div>
                      </div>
                      <p className="citationSnippet">{hit.chunk.content.slice(0, 180)}{hit.chunk.content.length > 180 ? "..." : ""}</p>
                      <div className="scoreRow">
                        <span>BM25 {hit.bm25_score.toFixed(2)}</span>
                        <span>Vec {hit.vector_score.toFixed(2)}</span>
                        <span>RRF {hit.rrf_score.toFixed(3)}</span>
                        <span>Rerank {hit.rerank_score.toFixed(2)}</span>
                        <strong>Score {hit.final_score.toFixed(2)}</strong>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      )}

      {subTab === "risks" && (
        <>
          <section className="card">
            <div className="cardHead" style={{ marginBottom: 10 }}>
              <div>
                <p className="sectionLabel">Confidence calibration &amp; feedback loop</p>
                <h2>Model reliability</h2>
              </div>
              {feedback && (
                <span className={feedback.active_few_shot_enabled ? "badge success" : "badge neutral"}>
                  {feedback.total_examples} override{feedback.total_examples === 1 ? "" : "s"} learned
                </span>
              )}
            </div>
            {isLoadingInsights && !calibration ? (
              <p className="cardNote">Computing calibration metrics...</p>
            ) : calibration ? (
              <>
                <div className="aiStatGrid">
                  <div className="aiStat">
                    <span>Auto-Pass</span>
                    <strong>{calibration.auto_pass_count}</strong>
                  </div>
                  <div className="aiStat">
                    <span>Spot-Check</span>
                    <strong>{calibration.spot_check_count}</strong>
                  </div>
                  <div className="aiStat">
                    <span>Needs Review</span>
                    <strong>{calibration.needs_review_count}</strong>
                  </div>
                  <div className="aiStat">
                    <span>Brier / ECE</span>
                    <strong>
                      {calibration.brier_score.toFixed(3)} / {calibration.ece.toFixed(3)}
                    </strong>
                  </div>
                </div>
                <p className="cardNote">{calibration.note}</p>
              </>
            ) : (
              <p className="cardNote">Calibration unavailable.</p>
            )}
          </section>

          <section className="card">
            <div className="cardHead" style={{ marginBottom: 10 }}>
              <div>
                <p className="sectionLabel">Statistical outlier detection (MAD)</p>
                <h2>Term anomalies</h2>
              </div>
              {anomalies && (
                <span className={`badge ${anomalies.overall_anomaly_score >= 0.45 ? "danger" : anomalies.overall_anomaly_score > 0 ? "warning" : "success"}`}>
                  Score {anomalies.overall_anomaly_score.toFixed(2)}
                </span>
              )}
            </div>
            {anomalies && anomalies.findings.length > 0 ? (
              <div className="aiList">
                {anomalies.findings.map((f, idx) => (
                  <div key={`${f.field_name}-${idx}`} className="aiRowCard">
                    <div className="aiRowHead">
                      <strong>{f.field_name.replace(/_/g, " ")}</strong>
                      <span className={`badge ${toneForLevel(f.severity)}`}>{f.severity}</span>
                    </div>
                    <p>{f.reason}</p>
                    <span className="sourceChip">
                      method: {f.method} · z={f.modified_z_score.toFixed(2)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="cardNote">{anomalies?.summary ?? "No anomalies detected."}</p>
            )}
          </section>

          <section className="card">
            <div className="cardHead" style={{ marginBottom: 10 }}>
              <div>
                <p className="sectionLabel">Commercial trap scanner</p>
                <h2>Legal billing risks</h2>
              </div>
            </div>
            {diffReport && diffReport.risk_traps.length > 0 ? (
              <div className="aiList">
                {diffReport.risk_traps.map((t, idx) => (
                  <div key={`${t.rule}-${idx}`} className="aiRowCard">
                    <div className="aiRowHead">
                      <strong>{t.rule.replace(/_/g, " ")}</strong>
                      <span className={`badge ${toneForLevel(t.risk_level)}`}>{t.risk_level}</span>
                    </div>
                    <p>{t.explanation}</p>
                    <span className="sourceChip">
                      {t.doc_type.replace("_", " ")} · p.{t.page_number}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="cardNote">No commercial billing traps flagged.</p>
            )}
          </section>
        </>
      )}

      {subTab === "diff" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 10 }}>
            <div>
              <p className="sectionLabel">Semantic clause redlining</p>
              <h2>Precedence diff</h2>
            </div>
            {diffReport && (
              <span className="sourceChip">{diffReport.documents_compared.length} docs</span>
            )}
          </div>
          {diffReport && diffReport.diff_items.length > 0 ? (
            <div className="aiList">
              {diffReport.diff_items.map((item, idx) => (
                <div key={`${item.topic}-${idx}`} className="aiRowCard">
                  <div className="aiRowHead">
                    <strong>{item.topic}</strong>
                    <div style={{ display: "flex", gap: 6 }}>
                      <span className={`badge ${toneForLevel(item.status)}`}>{item.status}</span>
                      <span className="sourceChip">{Math.round(item.similarity * 100)}% sim</span>
                    </div>
                  </div>
                  <p>{item.impact_note}</p>
                  <div className="diffExcerpt">
                    <span>{item.higher_doc_type.replace("_", " ")}:</span> {item.higher_excerpt}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="cardNote">{diffReport?.summary ?? "Upload 2+ documents to compare clauses."}</p>
          )}
        </section>
      )}

      {subTab === "agents" && (
        <section className="card">
          <div className="cardHead" style={{ marginBottom: 12 }}>
            <div>
              <p className="sectionLabel">LangGraph multi-agent audit</p>
              <h2>4-Agent verification trace</h2>
            </div>
            <button className="smallPrimaryBtn" onClick={() => void runMultiAgent()} disabled={isRunningAgents}>
              {isRunningAgents ? "Running..." : agentReport ? "Re-run Audit" : "Run Audit"}
            </button>
          </div>

          {agentError && (
            <div className="issueRow" style={{ marginBottom: 12 }}>
              <AlertIcon size={14} /> {agentError}
            </div>
          )}

          {!agentReport ? (
            <p className="cardNote">
              Runs Classifier, Pricing Table, Legal Risk, and Evidence Critic agents sequentially over this deal and reports faithfulness and context cache stats.
            </p>
          ) : (
            <>
              <div className="aiStatGrid" style={{ marginBottom: 12 }}>
                <div className="aiStat">
                  <span>Verdict</span>
                  <strong>{agentReport.verdict.replace(/_/g, " ")}</strong>
                </div>
                <div className="aiStat">
                  <span>Faithfulness</span>
                  <strong>{Math.round(agentReport.faithfulness_score * 100)}%</strong>
                </div>
                <div className="aiStat">
                  <span>Total Latency</span>
                  <strong>{agentReport.total_latency_ms}ms</strong>
                </div>
                <div className="aiStat">
                  <span>Cache Hits</span>
                  <strong>
                    {agentReport.context_cache.hits} ({agentReport.context_cache.estimated_tokens_saved} tok)
                  </strong>
                </div>
              </div>

              <div className="aiList">
                {agentReport.steps.map((step) => (
                  <div key={step.agent} className="aiRowCard">
                    <div className="aiRowHead">
                      <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        {step.status === "OK" ? <CheckIcon size={13} /> : <AlertIcon size={13} />}
                        {step.role}
                      </strong>
                      <div style={{ display: "flex", gap: 6 }}>
                        <span className={`badge ${toneForLevel(step.status)}`}>{step.status}</span>
                        <span className="sourceChip">{step.latency_ms}ms</span>
                      </div>
                    </div>
                    <p>{step.summary}</p>
                    <ul className="agentFindingList">
                      {step.findings.map((line, i) => (
                        <li key={i}>{line}</li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </>
          )}
        </section>
      )}
    </div>
  );
}
