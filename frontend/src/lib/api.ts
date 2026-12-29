import type { DealAnalysisResponse } from "@/types/contract";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function postJson<T>(
  url: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!resp.ok) {
    const errBody = await resp.json().catch(() => ({}));
    throw new Error(errBody.detail || `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

export async function uploadDealWithProgress(
  apiUrl: string,
  files: FileList,
  onProgress: (stage: { label: string; pct: number }) => void,
  signal?: AbortSignal,
): Promise<DealAnalysisResponse> {
  const formData = new FormData();
  formData.append("deal_id", `upload-${Date.now().toString().slice(-5)}`);
  Array.from(files).forEach((file) => formData.append("files", file));

  let data: DealAnalysisResponse | null = null;
  let usedStream = false;

  // Prefer real-time SSE streaming endpoint for live stage progress
  const streamResp = await fetch(`${apiUrl}/api/v1/analyze/stream`, {
    method: "POST",
    body: formData,
    signal,
  });

  if (
    streamResp.ok &&
    streamResp.body &&
    (streamResp.headers.get("content-type") ?? "").includes("text/event-stream")
  ) {
    usedStream = true;
    const reader = streamResp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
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
        if (evt.stage === "error") {
          throw new Error(evt.message || "Analysis pipeline failed.");
        }
        if (evt.label && typeof evt.pct === "number") {
          onProgress({ label: evt.label, pct: evt.pct });
        }
        if (evt.stage === "complete" && evt.result) {
          data = evt.result as DealAnalysisResponse;
        }
      }
    }
    if (!data) {
      throw new Error("Analysis stream interrupted before completion. Please retry.");
    }
  } else if (!streamResp.ok && streamResp.status !== 404 && streamResp.status !== 405) {
    const body = await streamResp.json().catch(() => ({}));
    throw new Error(body.detail || `Upload failed (${streamResp.status})`);
  }

  // Fallback to standard POST /analyze only when streaming endpoint is unavailable (404/405/non-SSE)
  if (!usedStream && !data) {
    onProgress({ label: "Analyzing contract with Gemini...", pct: 55 });
    const resp = await fetch(`${apiUrl}/api/v1/analyze`, {
      method: "POST",
      body: formData,
      signal,
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.detail || `Upload failed (${resp.status})`);
    }
    data = (await resp.json()) as DealAnalysisResponse;
  }

  if (!data) {
    throw new Error("Analysis completed without returning deal data.");
  }
  return data;
}
