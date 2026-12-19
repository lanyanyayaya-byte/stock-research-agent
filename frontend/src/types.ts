export type HorizonType = '1w' | '1m';
export type AnalysisFocusType = 'comprehensive' | 'technical' | 'fundamental';

export interface KlineBar {
  date: string;
  open: number;
  close: number;
  high: number;
  low: number;
  volume: number;
  amount: number;
  ma5?: number | null;
  ma20?: number | null;
  ma60?: number | null;
}

export interface FactSheet {
  symbol: string;
  stock_name: string;
  market: string;
  fetched_at: string;
  adjustment_mode: string;
  latest_price: number;
  change_pct: number;
  open_price: number;
  high_price: number;
  low_price: number;
  prev_close: number;
  turnover_rate_pct?: number | null;
  volume_ratio?: number | null;
  amplitude_pct?: number | null;
  pe_ttm?: number | null;
  pb?: number | null;
  total_market_cap_yi?: number | null;
  ma5?: number | null;
  ma20?: number | null;
  ma60?: number | null;
  rsi14?: number | null;
  macd_status: string;
  atr14?: number | null;
  support_ref?: number | null;
  resistance_ref?: number | null;
  latest_report_period?: string | null;
  revenue_yoy_pct?: number | null;
  net_profit_yoy_pct?: number | null;
  roe_pct?: number | null;
  main_net_inflow_5d_wan?: number | null;
  missing_fields: string[];
}

export interface EvidenceItem {
  evidence_id: string;
  category: string;
  title: string;
  source: string;
  captured_at: string;
  status: string;
  summary: string;
  metrics: Record<string, unknown>;
  raw_items: Array<Record<string, unknown>>;
}

export interface EvidenceSnapshot {
  snapshot_id: string;
  session_id: string;
  symbol?: string;
  stock_name?: string;
  created_at: string;
  fact_sheet: FactSheet;
  evidences: EvidenceItem[];
  kline_series: KlineBar[];
  missing_fields: string[];
}

export interface SubAgentReport {
  agent_id: string;
  agent_name: string;
  stance: string;
  confidence_score: number;
  core_finding: string;
  detailed_analysis: string;
  key_points: string[];
  risk_notes: string;
  cited_evidence_ids: string[];
}

export interface SubAgentRun {
  attempt_round: number;
  agent_id: string;
  agent_name: string;
  assigned_task: string;
  assigned_evidence_ids: string[];
  local_context_preview: Record<string, unknown>;
  report: SubAgentReport;
  duration_ms: number;
  model_used?: string;
  status?: 'pending' | 'running' | 'done';
}

export interface QualityReview {
  attempt_round: number;
  passed: boolean;
  review_summary: string;
  issues: string[];
  retry_agents: string[];
}

export interface DebateTurnItem {
  round_no: number;
  speaker: 'bull' | 'bear';
  stance_title: string;
  argument_text: string;
  rebuttal_points: string[];
  cited_evidence_ids: string[];
  model_used?: string;
}

export interface EvidenceBackedFactor {
  point: string;
  evidence_ids: string[];
}

export interface FinalVerdict {
  direction_rating: '看涨' | '震荡偏强' | '中性震荡' | '震荡偏弱' | '看跌' | string;
  confidence: string;
  executive_summary: string;
  bull_factors: EvidenceBackedFactor[];
  bear_factors: EvidenceBackedFactor[];
  support_level?: number | null;
  resistance_level?: number | null;
  invalidation_conditions: string[];
  risk_warning: string;
}

export interface SessionSummary {
  id: string;
  query: string;
  symbol: string;
  stock_name: string;
  market: string;
  horizon: HorizonType;
  analysis_focus: AnalysisFocusType;
  debate_rounds: number;
  status: 'running' | 'completed' | 'failed' | 'cancelled' | 'idle';
  current_stage: number;
  direction_rating?: string | null;
  confidence?: string | null;
  reanalysis_count: number;
  selected_agents?: string[];
  trace_id?: string | null;
  duration_ms: number;
  error_message?: string | null;
  created_at: string;
}

export interface SessionDetail {
  session: SessionSummary;
  snapshot: EvidenceSnapshot | null;
  subagent_runs: SubAgentRun[];
  quality_reviews: QualityReview[];
  debate_rounds: DebateTurnItem[];
  verdict: FinalVerdict | null;
  markdown_report: string;
  supervisor_rationale?: string;
}
