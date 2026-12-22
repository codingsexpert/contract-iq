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
