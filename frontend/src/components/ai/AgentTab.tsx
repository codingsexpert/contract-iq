"use client";

import { useEffect, useRef, useState } from "react";
import { AlertIcon, CheckIcon, SendIcon } from "@/components/layout/icons";
import { postJson } from "@/lib/api";
import { toneForLevel } from "@/lib/format";
import type { AgentToolTrace, CopilotAgentResponse, ProposedAction } from "@/types/contract";
import FormattedText from "./FormattedText";

const AGENT_PRESETS = [
  { label: "Full deal check", query: "Check conflicts, pro-rata billing, and renewal risk for this deal" },
  { label: "Audit & lineage", query: "Verify audit ledger chain and document lineage" },
  { label: "3-yr ramp + PDF", query: "Simulate 3-year ramp at $50,000 with 6% uplift and draft memo PDF" },
  { label: "Stripe preview", query: "Prepare a Stripe invoice preview after checking billing terms" },
];

interface AgentTabProps {
  apiUrl: string;
  dealId: string;
  onOpenFinanceTab?: () => void;
  onNotify?: (msg: string) => void;
}

export default function AgentTab({
  apiUrl,
  dealId,
  onOpenFinanceTab,
  onNotify,
}: AgentTabProps) {
  const [agentQuestion, setAgentQuestion] = useState("");
  const [isRunning, setIsRunning] = useState(false);
  const [liveStage, setLiveStage] = useState<string | null>(null);
  const [liveTraces, setLiveTraces] = useState<AgentToolTrace[]>([]);
  const [result, setResult] = useState<CopilotAgentResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionStatus, setActionStatus] = useState<string | null>(null);
  const runCtrlRef = useRef<AbortController | null>(null);
  const activeDealRef = useRef(dealId);
  activeDealRef.current = dealId;

  useEffect(() => {
    runCtrlRef.current?.abort();
    runCtrlRef.current = null;
    setIsRunning(false);
    setResult(null);
    setLiveTraces([]);
    setLiveStage(null);
    setError(null);
    setActionStatus(null);
    return () => {
      runCtrlRef.current?.abort();
    };
  }, [dealId]);

  async function runCopilot(q: string) {
    const trimmed = q.trim();
    if (!trimmed || isRunning) return;
    runCtrlRef.current?.abort();
    const ctrl = new AbortController();
    runCtrlRef.current = ctrl;
    setAgentQuestion(trimmed);
    setIsRunning(true);
    setLiveStage("Planning tool calls...");
    setLiveTraces([]);
    setResult(null);
    setError(null);
    setActionStatus(null);
    try {
      const payload = {
        question: trimmed,
        deal_id: dealId || null,
        max_steps: 5,
        use_llm: true,
      };
      // Prefer real-time SSE trace stream with graceful fallback to standard POST
      const streamResp = await fetch(`${apiUrl}/api/v1/ai/agent/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
      if (
        streamResp.ok &&
        streamResp.body &&
        (streamResp.headers.get("content-type") ?? "").includes("text/event-stream")
      ) {
        const reader = streamResp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let gotComplete = false;
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            const dataLine = frame.split("\n").find((ln) => ln.startsWith("data:"));
            if (!dataLine) continue;
            const evt = JSON.parse(dataLine.slice(5).trim());
            if (evt.stage === "error") throw new Error(evt.message || "Agent stream failed.");
            if (evt.stage === "planning") {
              setLiveStage(`Planning with ${evt.model ?? "agent"}...`);
            } else if (evt.stage === "synthesizing") {
              setLiveStage("Synthesizing verified report...");
            } else if (evt.stage === "tool_result" && evt.trace) {
              setLiveTraces((prev) => [...prev, evt.trace as AgentToolTrace]);
              setLiveStage(`Ran ${evt.trace.tool} (${evt.trace.latency_ms}ms)`);
            } else if (evt.stage === "complete" && evt.result) {
              gotComplete = true;
              setResult(evt.result as CopilotAgentResponse);
            }
          }
        }
        if (!gotComplete && !ctrl.signal.aborted) {
          throw new Error("Agent stream closed before completing.");
        }
      } else {
        const data = await postJson<CopilotAgentResponse>(
          `${apiUrl}/api/v1/ai/agent`,
          payload,
          ctrl.signal,
        );
        if (!ctrl.signal.aborted) setResult(data);
      }
    } catch (err) {
      if ((err as Error)?.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Failed to run Copilot agent.");
    } finally {
      if (runCtrlRef.current === ctrl) {
        setIsRunning(false);
        setLiveStage(null);
      }
    }
  }

  async function handleProposedAction(action: ProposedAction) {
    const targetDeal = action.deal_id || dealId;
    if (action.action_type === "OPEN_FINANCE_TAB") {
      onOpenFinanceTab?.();
      return;
    }
    if (action.action_type === "DOWNLOAD_MEMO_PDF" && targetDeal) {
      const url = `${apiUrl}/api/v1/deals/${encodeURIComponent(targetDeal)}/memo.pdf`;
      window.open(url, "_blank", "noopener,noreferrer");
      const msg = `Opened approval memo PDF for ${targetDeal}.`;
      setActionStatus(msg);
      onNotify?.(msg);
      return;
    }
    if (action.action_type === "PREVIEW_STRIPE_SYNC" && targetDeal) {
      try {
        setActionStatus("Generating Stripe dry-run preview...");
        const data = await postJson<{ mode: string; idempotency_key: string }>(
          `${apiUrl}/api/v1/integrations/stripe/sync/${encodeURIComponent(targetDeal)}`,
          {},
        );
        const msg = `Stripe ${data.mode} ready · idempotency ${data.idempotency_key}`;
        if (activeDealRef.current !== targetDeal) return;
        setActionStatus(msg);
        onNotify?.(msg);
      } catch (err) {
        if (activeDealRef.current !== targetDeal) return;
        setActionStatus(err instanceof Error ? err.message : "Stripe preview failed.");
      }
    }
  }

  const report = result?.structured_report;

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 10 }}>
        <div>
          <p className="sectionLabel">Read-only · 13 tools</p>
          <h2>Finance Agent</h2>
        </div>
        <span className="badge neutral">Max 5 steps</span>
      </div>

      <form
        className="ragForm"
        onSubmit={(e) => {
          e.preventDefault();
          void runCopilot(agentQuestion);
        }}
      >
        <input
          className="ragInput"
          value={agentQuestion}
          onChange={(e) => setAgentQuestion(e.target.value)}
          placeholder="Ask about conflicts, pro-rata, renewals, or Stripe..."
          aria-label="Ask ContractIQ Agent"
        />
        <button
          type="submit"
          className="smallPrimaryBtn"
          disabled={isRunning || agentQuestion.trim().length < 3}
        >
          <SendIcon size={13} /> {isRunning ? "Running..." : "Ask"}
        </button>
      </form>

      <div className="presetRow">
        {AGENT_PRESETS.map((pq) => (
          <button
            key={pq.label}
            type="button"
            className="presetChip"
            onClick={() => void runCopilot(pq.query)}
            disabled={isRunning}
          >
            {pq.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="issueRow" role="alert" style={{ marginTop: 12 }}>
          <AlertIcon size={14} /> {error}
        </div>
      )}

      {isRunning && !result && (
        <div className="ragAnswerBox">
          <div className="ragMetaRow">
            <span className="badge accent">{liveStage ?? "Running..."}</span>
          </div>
          {liveTraces.length > 0 && (
            <div className="toolTraceList">
              {liveTraces.map((step) => (
                <div key={`${step.step}-${step.tool}`} className="toolTraceCard">
                  <div className="toolTraceHead">
                    <div style={{ display: "inline-flex", alignItems: "center" }}>
                      <span className="toolStepNum">{step.step}</span>
                      <span className="toolMonoName">{step.tool}</span>
                    </div>
                    <span className="sourceChip">{step.latency_ms}ms</span>
                  </div>
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>{step.summary}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {result && (
        <div className="ragAnswerBox">
          <div className="ragMetaRow">
            <span className="badge accent">{result.model_used}</span>
            <span className="sourceChip">{result.steps_taken} tools</span>
            <span className="sourceChip">{result.latency_ms}ms</span>
            {result.prompt_injection_flagged && (
              <span className="badge danger">Injection flagged</span>
            )}
            {report?.grounding_checks && report.grounding_checks.length > 0 && (
              <span className="badge success">Fact-checked</span>
            )}
          </div>

          {report ? (
            <div className="agentReportWrap">
              <div className={`agentSummaryBanner tone-${toneForLevel(report.overall_status)}`}>
                <div className="agentSummaryHead">
                  <span className={`badge ${toneForLevel(report.overall_status)}`}>
                    {report.overall_status.replace(/_/g, " ")}
                  </span>
                </div>
                <p>{report.executive_summary}</p>
              </div>

              {report.key_metrics.length > 0 && (
                <div className="agentKpiGrid">
                  {report.key_metrics.map((m, idx) => (
                    <div key={`${m.label}-${idx}`} className={`agentKpiCard kpi-${m.tone}`}>
                      <span>{m.label}</span>
                      <strong>{m.value}</strong>
                      {m.sublabel && <small>{m.sublabel}</small>}
                    </div>
                  ))}
                </div>
              )}

              {report.sections.length > 0 && (
                <div className="agentSectionsStack">
                  {report.sections.map((sec, idx) => {
                    const hasDetail = sec.items.length > 0 || Boolean(sec.recommendation);
                    const openByDefault = sec.severity === "CRITICAL";
                    return (
                      <div key={`${sec.title}-${idx}`} className="agentSectionCard">
                        <div className="aiRowHead">
                          <strong style={{ fontSize: 13 }}>{sec.title}</strong>
                          <span className={`badge ${toneForLevel(sec.severity)}`}>
                            {sec.severity}
                          </span>
                        </div>
                        {sec.summary && <p className="agentSectionSummary">{sec.summary}</p>}
                        {hasDetail && (
                          <details className="compactDisclosure" open={openByDefault}>
                            <summary>Details</summary>
                            {sec.items.length > 0 && (
                              <ul className="agentBulletList">
                                {sec.items.map((item, i) => (
                                  <li key={i}>{item}</li>
                                ))}
                              </ul>
                            )}
                            {sec.recommendation && (
                              <div className="agentRecBox" style={{ marginTop: 6 }}>
                                <span>Action:</span> {sec.recommendation}
                              </div>
                            )}
                          </details>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {report.next_steps.length > 0 && (
                <div className="agentNextSteps">
                  <p className="sectionLabel" style={{ marginBottom: 6 }}>
                    Next steps
                  </p>
                  <ol>
                    {report.next_steps.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ol>
                </div>
              )}
            </div>
          ) : (
            <FormattedText text={result.answer} className="ragAnswerBoxFormatted" />
          )}

          {result.proposed_actions.length > 0 && (
            <div>
              <p className="sectionLabel" style={{ marginBottom: 6 }}>
                Quick actions
              </p>
              <div className="actionProposalGrid">
                {result.proposed_actions.map((act) => (
                  <div key={act.id} className="actionProposalCard">
                    <div className="aiRowHead">
                      <strong style={{ fontSize: 12.5 }}>{act.label}</strong>
                      {act.requires_human_approval && (
                        <span className="badge warning">Confirm</span>
                      )}
                    </div>
                    <button
                      type="button"
                      className={
                        act.requires_human_approval
                          ? "smallPrimaryBtn actionCardBtn"
                          : "ghostBtn actionCardBtn"
                      }
                      onClick={() => void handleProposedAction(act)}
                    >
                      {act.label}
                    </button>
                  </div>
                ))}
              </div>
              {actionStatus && (
                <div className="actionStatusBanner">
                  <CheckIcon size={13} /> {actionStatus}
                </div>
              )}
            </div>
          )}

          <details className="compactDisclosure">
            <summary>Tool trace ({result.tool_trace.length})</summary>
            <div className="toolTraceList" style={{ marginTop: 8 }}>
              {result.tool_trace.map((step) => (
                <div key={`${step.step}-${step.tool}`} className="toolTraceCard">
                  <div className="toolTraceHead">
                    <div style={{ display: "inline-flex", alignItems: "center" }}>
                      <span className="toolStepNum">{step.step}</span>
                      <span className="toolMonoName">{step.tool}</span>
                    </div>
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <span className={`badge ${step.status === "OK" ? "success" : "danger"}`}>
                        {step.status}
                      </span>
                      <span className="sourceChip">{step.latency_ms}ms</span>
                    </div>
                  </div>
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>{step.summary}</span>
                  {Object.keys(step.arguments).length > 0 && (
                    <span className="toolTraceArgs">args: {JSON.stringify(step.arguments)}</span>
                  )}
                </div>
              ))}
            </div>
          </details>

          {result.citations.length > 0 && (
            <details className="compactDisclosure">
              <summary>Citations ({result.citations.length})</summary>
              <div className="citationList" style={{ marginTop: 8 }}>
                {result.citations.map((c) => (
                  <div key={`${c.doc}-${c.page}-${c.index}`} className="citationCard">
                    <div className="citationHead">
                      <strong>
                        [{c.index}] {c.deal_id}
                      </strong>
                      <span className="sourceChip">
                        {c.doc} · p.{c.page}
                      </span>
                    </div>
                    <p className="citationSnippet">{c.excerpt.slice(0, 120)}</p>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
