"use client";

import { useMemo, useState } from "react";
import { CheckIcon, DownloadIcon } from "@/components/layout/icons";
import { downloadFile } from "@/lib/format";
import type { DealAnalysisResponse } from "@/types/contract";

interface ExportJsonTabProps {
  deal: DealAnalysisResponse;
  onNotify: (msg: string) => void;
  onGoToTerms?: () => void;
}

export default function ExportJsonTab({ deal, onNotify, onGoToTerms }: ExportJsonTabProps) {
  const [copied, setCopied] = useState(false);
  const payload = deal.billing_config?.stripe_payload;
  const formattedJson = useMemo(
    () => (payload ? JSON.stringify(payload, null, 2) : ""),
    [payload],
  );

  return (
    <section className="card tabPanelEnter">
      <div className="cardHead">
        <div>
          <p className="sectionLabel">Integration</p>
          <h2>Stripe / ERP JSON</h2>
        </div>
        {payload && (
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="ghostBtn small"
              onClick={() => {
                downloadFile(
                  `${deal.deal_id}-stripe-payload.json`,
                  formattedJson,
                  "application/json",
                );
                onNotify("Downloaded JSON.");
              }}
            >
              Download
            </button>
            <button
              className="smallPrimaryBtn"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(formattedJson);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1800);
                  onNotify("Copied JSON!");
                } catch {
                  onNotify("Clipboard copy blocked by browser.");
                }
              }}
            >
              {copied ? <><CheckIcon size={13} /> Copied</> : "Copy JSON"}
            </button>
          </div>
        )}
      </div>

      {payload ? (
        <pre className="jsonPre">{formattedJson}</pre>
      ) : (
        <div className="emptyState">
          <span className="emptyIcon">
            <DownloadIcon size={20} />
          </span>
          <strong>Payload not generated</strong>
          <p>Approve this deal first to emit its Stripe-ready JSON.</p>
          {onGoToTerms && (
            <button className="ghostBtn small" onClick={onGoToTerms}>
              Review Terms
            </button>
          )}
        </div>
      )}
    </section>
  );
}
