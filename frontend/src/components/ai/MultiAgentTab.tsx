"use client";

import { useEffect, useRef, useState } from "react";
import { AlertIcon, CheckIcon } from "@/components/layout/icons";
import { postJson } from "@/lib/api";
import { toneForLevel } from "@/lib/format";
import type { MultiAgentReport } from "@/types/contract";

export default function MultiAgentTab({
  apiUrl,
  dealId,
}: {
  apiUrl: string;
  dealId: string;
}) {
  const [report, setReport] = useState<MultiAgentReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const ctrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    ctrlRef.current?.abort();
    ctrlRef.current = null;
    setIsRunning(false);
    setReport(null);
    setError(null);
    return () => {
      ctrlRef.current?.abort();
    };
  }, [dealId]);

  async function runAudit() {
    if (!dealId || isRunning) return;
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setIsRunning(true);
    setError(null);
    try {
      const data = await postJson<MultiAgentReport>(
        `${apiUrl}/api/v1/ai/multi-agent/${encodeURIComponent(dealId)}`,
        {},
        ctrl.signal,
      );
      if (!ctrl.signal.aborted) setReport(data);
    } catch (err) {
      if ((err as Error)?.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Failed to run multi-agent audit.");
    } finally {
      if (ctrlRef.current === ctrl) setIsRunning(false);
    }
  }

  return (
    <section className="card">
      <div className="cardHead" style={{ marginBottom: 12 }}>
        <div>
          <p className="sectionLabel">LangGraph</p>
          <h2>4-Agent audit</h2>
        </div>
        <button className="smallPrimaryBtn" onClick={() => void runAudit()} disabled={isRunning}>
          {isRunning ? "Running..." : report ? "Re-run" : "Run Audit"}
        </button>
      </div>

      {error && (
        <div className="issueRow" role="alert" style={{ marginBottom: 12 }}>
          <AlertIcon size={14} /> {error}
        </div>
      )}

      {!report ? (
        <p className="cardNote">
          Verifies hierarchy, pricing math, legal risks, and faithfulness.
        </p>
      ) : (
        <>
          <div className="aiStatGrid" style={{ marginBottom: 12 }}>
            <div className="aiStat">
              <span>Verdict</span>
              <strong>{report.verdict.replace(/_/g, " ")}</strong>
            </div>
            <div className="aiStat">
              <span>Faithfulness</span>
              <strong>{Math.round(report.faithfulness_score * 100)}%</strong>
            </div>
            <div className="aiStat">
              <span>Total Latency</span>
              <strong>{report.total_latency_ms}ms</strong>
            </div>
            <div className="aiStat">
              <span>Cache Hits</span>
              <strong>
                {report.context_cache.hits} ({report.context_cache.estimated_tokens_saved} tok)
              </strong>
            </div>
          </div>

          <div className="aiList">
            {report.steps.map((step) => (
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
                {step.findings.length > 0 && (
                  <details className="compactDisclosure">
                    <summary>Details ({step.findings.length})</summary>
                    <ul className="agentFindingList" style={{ marginTop: 6 }}>
                      {step.findings.map((line, i) => (
                        <li key={i}>{line}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
