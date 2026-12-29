export type DocumentType = "MSA" | "ORDER_FORM" | "AMENDMENT" | "UNKNOWN";

export type FieldStatus =
  | "VALID"
  | "CONFLICT"
  | "LOW_CONFIDENCE"
  | "MISSING"
  | "HUMAN_OVERRIDDEN";

export interface BoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface ClauseEvidence {
  source_doc_id: string;
  doc_type: DocumentType;
  page_number: number;
  bbox_norm: BoundingBox | null;
  verbatim_quote: string;
  confidence: number;
}

export interface ExtractedField<T = unknown> {
  field_name: string;
  value: T | null;
  evidence: ClauseEvidence | null;
  status: FieldStatus;
  conflict_note: string | null;
  human_override: T | null;
}

export interface LineItem {
  description: string;
  quantity: number | string | null;
  unit_price: number | string | null;
  billing_cycle: string | null;
  annual_amount: number | string | null;
  evidence: ClauseEvidence | null;
}

export interface ExtractedContractTerms {
  source_doc_id: string;
  doc_type: DocumentType;
  page_count?: number;
  vendor_name?: ExtractedField<string> | null;
  customer_name?: ExtractedField<string> | null;
  effective_date?: ExtractedField<string> | null;
  end_date?: ExtractedField<string> | null;
  term_months?: ExtractedField<number> | null;
  currency?: ExtractedField<string> | null;
  billing_cycle?: ExtractedField<string> | null;
  payment_terms_days?: ExtractedField<number> | null;
  late_fee_percent?: ExtractedField<number | string> | null;
  total_contract_value?: ExtractedField<number | string> | null;
  annual_recurring_revenue?: ExtractedField<number | string> | null;
  minimum_annual_commitment?: ExtractedField<number | string> | null;
  auto_renew?: ExtractedField<boolean> | null;
  renewal_notice_days?: ExtractedField<number> | null;
  line_items: LineItem[];
}

export interface ValidationIssue {
  rule: string;
  severity: "INFO" | "WARNING" | "ERROR";
  message: string;
  source_doc_id: string | null;
  field_name: string | null;
  expected: unknown;
  actual: unknown;
}

export interface ConflictIssue {
  field_name: string;
  lower_doc_id: string;
  lower_doc_type: DocumentType;
  lower_value: unknown;
  lower_page: number | null;
  higher_doc_id: string;
  higher_doc_type: DocumentType;
  higher_value: unknown;
  higher_page: number | null;
  recommended_value: unknown;
  note: string;
}

export interface ValidationReport {
  deal_id: string;
  requires_human_review: boolean;
  should_retry_extraction: boolean;
  risk_score: number;
  issues: ValidationIssue[];
  conflicts: ConflictIssue[];
  resolved_terms: Record<string, unknown>;
}

export interface BillingScheduleEntry {
  period_index: number;
  label: string;
  amount: string | number;
  currency: string;
  payment_terms_days: number;
}

export interface BillingConfig {
  deal_id: string;
  customer_name: string;
  vendor_name: string | null;
  currency: string;
  billing_cycle: string;
  payment_terms_days: number;
  effective_date: string | null;
  end_date: string | null;
  auto_renew: boolean | null;
  renewal_notice_days: number | null;
  total_contract_value: string | number | null;
  annual_recurring_revenue: string | number | null;
  minimum_annual_commitment: string | number | null;
  line_items: LineItem[];
  schedule: BillingScheduleEntry[];
  stripe_payload: Record<string, unknown>;
  approved_by: string;
  approved_at: string;
}

export interface DealAnalysisResponse {
  thread_id: string;
  deal_id: string;
  status: string;
  retry_count: number;
  models_used: string[];
  documents: ExtractedContractTerms[];
  validation: ValidationReport;
  billing_config: BillingConfig | null;
}

export interface SampleDealMeta {
  deal_id: string;
  title: string;
  customer: string;
  summary: string;
  tag: string;
  documents: string[];
}

export interface AuditEntry {
  deal_id: string;
  action: string;
  actor: string;
  field_name: string | null;
  old_value: unknown;
  new_value: unknown;
  note: string | null;
  created_at: string;
}

export interface ClauseChunk {
  id: string;
  deal_id: string;
  customer_name: string | null;
  source_doc_id: string;
  doc_type: DocumentType;
  page_number: number;
  section_title: string | null;
  content: string;
  bbox_norm: BoundingBox | null;
  metadata: Record<string, unknown>;
}

export interface RetrievalHit {
  chunk: ClauseChunk;
  bm25_score: number;
  vector_score: number;
  rrf_score: number;
  rerank_score: number;
  final_score: number;
  citation_index: number;
}

export interface RagAnswerResponse {
  question: string;
  answer: string;
  model_used: string;
  retrieval_mode: string;
  embedding_backend: string;
  latency_ms: number;
  citations: RetrievalHit[];
  deals_searched: number;
  chunks_searched: number;
  cache_hit?: boolean;
  citation_grounded?: boolean;
  invalid_citations?: number[];
  claim_support_rate?: number;
  unsupported_claims?: string[];
}

export interface CalibratedFieldScore {
  field_name: string;
  source_doc_id: string;
  raw_confidence: number;
  calibrated_confidence: number;
  field_penalty: number;
  has_bbox_grounding: boolean;
  routing_band: "auto_pass" | "spot_check" | "needs_review";
}

export interface CalibrationSummary {
  deal_id: string;
  temperature: number;
  auto_fitted?: boolean;
  brier_score: number;
  ece: number;
  auto_pass_count: number;
  spot_check_count: number;
  needs_review_count: number;
  fields: CalibratedFieldScore[];
  note: string;
}

export interface DealInsightsResponse {
  deal_id: string;
  calibration: CalibrationSummary;
  anomalies: AnomalyReport;
  diff: SemanticDiffReport;
  feedback: FeedbackStats;
  latency_ms: number;
}

export interface AnomalyFinding {
  field_name: string;
  value: number;
  baseline_median: number;
  baseline_min: number;
  baseline_max: number;
  modified_z_score: number;
  severity: "LOW" | "MEDIUM" | "HIGH";
  method: string;
  reason: string;
}

export interface AnomalyReport {
  deal_id: string;
  baseline_deal_count: number;
  overall_anomaly_score: number;
  findings: AnomalyFinding[];
  summary: string;
}

export interface RiskTrapFinding {
  rule: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  source_doc_id: string;
  doc_type: DocumentType;
  page_number: number;
  excerpt: string;
  explanation: string;
}

export interface ClauseDiffItem {
  topic: string;
  status: "ADDED" | "MODIFIED" | "SUPERSEDED" | "UNCHANGED";
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  similarity: number;
  lower_doc_id: string | null;
  lower_doc_type: DocumentType | null;
  lower_excerpt: string | null;
  higher_doc_id: string;
  higher_doc_type: DocumentType;
  higher_excerpt: string;
  risk_flags: string[];
  impact_note: string;
}

export interface SemanticDiffReport {
  deal_id: string;
  documents_compared: string[];
  diff_items: ClauseDiffItem[];
  risk_traps: RiskTrapFinding[];
  summary: string;
}

export interface ContextCacheStats {
  hits: number;
  misses: number;
  skipped_short_docs: number;
  local_entries: number;
  live_remote_caches: number;
  estimated_tokens_saved: number;
  min_chars_for_remote_cache: number;
}

export interface AgentStepTrace {
  agent: string;
  role: string;
  status: "OK" | "WARNING" | "FLAGGED";
  latency_ms: number;
  summary: string;
  findings: string[];
}

export interface MultiAgentReport {
  deal_id: string;
  verdict: "PASS" | "PASS_WITH_WARNINGS" | "NEEDS_HUMAN_REVIEW";
  faithfulness_score: number;
  total_latency_ms: number;
  steps: AgentStepTrace[];
  context_cache: ContextCacheStats;
}

export interface FeedbackStats {
  total_examples: number;
  by_field: Record<string, number>;
  by_doc_type: Record<string, number>;
  active_few_shot_enabled: boolean;
}

export interface AgentToolTrace {
  step: number;
  tool: string;
  arguments: Record<string, unknown>;
  status: "OK" | "ERROR";
  latency_ms: number;
  summary: string;
  result_preview: string;
}

export interface AgentCitation {
  index: number;
  deal_id: string;
  doc: string;
  page: number;
  score: number;
  excerpt: string;
}

export interface ProposedAction {
  id: string;
  label: string;
  action_type: "DOWNLOAD_MEMO_PDF" | "PREVIEW_STRIPE_SYNC" | "OPEN_FINANCE_TAB";
  deal_id: string | null;
  description: string;
  requires_human_approval: boolean;
}

export interface AgentMetric {
  label: string;
  value: string;
  tone: "neutral" | "accent" | "success" | "warning" | "danger";
  sublabel?: string | null;
}

export interface AgentSection {
  title: string;
  category: string;
  severity: "CRITICAL" | "WARNING" | "OK" | "INFO";
  summary: string;
  items: string[];
  recommendation?: string | null;
}

export interface AgentStructuredReport {
  overall_status: "CRITICAL" | "NEEDS_REVIEW" | "WARNING" | "OK";
  executive_summary: string;
  key_metrics: AgentMetric[];
  sections: AgentSection[];
  next_steps: string[];
  note?: string | null;
  grounding_checks?: string[];
}

export interface CopilotAgentResponse {
  question: string;
  deal_id: string | null;
  answer: string;
  structured_report?: AgentStructuredReport | null;
  mode: "gemini_tool_calling" | "deterministic_planner";
  model_used: string;
  steps_taken: number;
  max_steps: number;
  latency_ms: number;
  prompt_injection_flagged: boolean;
  tool_trace: AgentToolTrace[];
  citations: AgentCitation[];
  proposed_actions: ProposedAction[];
}
