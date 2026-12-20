export type TargetEnvironment = "local" | "development" | "staging" | "production";
export type LoadProfile = "step_ramp" | "steady";

export interface TestAccountInput {
  role: string;
  username?: string | null;
  password?: string | null;
  token?: string | null;
}

export interface TargetConfig {
  name: string;
  target_url: string;
  openapi_url?: string | null;
  postman_collection?: Record<string, unknown> | null;
  environment: TargetEnvironment;
  allow_production: boolean;
  objective: string;
  allowed_domains: string[];
  credential_refs: Record<string, string>;
  load_profile?: LoadProfile;
  max_virtual_users: number;
  max_requests_per_second: number;
  max_duration_seconds: number;
}

export interface CampaignRecord {
  id: string;
  name: string;
  target: TargetConfig;
  status: string;
  current_stage: string;
  retry_count: number;
  created_at: string;
  updated_at: string;
  error?: string | null;
}

export interface DiscoveryEvidence {
  evidence_type: "observed" | "inferred";
  source: string;
  description: string;
  confidence: number;
}

export interface PageInfo {
  name: string;
  url: string;
  title?: string | null;
  description?: string | null;
  elements: string[];
  evidence: DiscoveryEvidence[];
}

export interface APIEndpoint {
  path: string;
  method: string;
  description?: string | null;
  request_content_type?: string | null;
  response_content_type?: string | null;
  authentication_required?: boolean | null;
  evidence: DiscoveryEvidence[];
}

export interface WorkflowInfo {
  name: string;
  description: string;
  steps: string[];
  related_pages: string[];
  related_endpoints: string[];
}

export interface WebSocketInfo {
  url: string;
  purpose?: string | null;
  message_types: string[];
}

export interface AuthenticationInfo {
  authentication_type: string;
  login_url?: string | null;
  token_location?: string | null;
  session_based: boolean;
}

export interface ApplicationMap {
  application_name: string;
  base_url: string;
  pages: PageInfo[];
  api_endpoints: APIEndpoint[];
  workflows: WorkflowInfo[];
  websocket_connections: WebSocketInfo[];
  authentication?: AuthenticationInfo | null;
  discovery_summary?: string | null;
}

export interface ScenarioStep {
  action: string;
  description: string;
  expected_result: string;
  operation?: "navigate" | "fill" | "click" | "select" | "assert_visible" | "assert_text";
  selector?: string | null;
  value?: string | null;
  credential_field?: "username" | "password" | "token" | null;
}

export interface ScenarioItem {
  name: string;
  description: string;
  scenario_type: "functional" | "load" | "stress" | "negative" | "edge_case";
  priority: "low" | "medium" | "high" | "critical";
  steps: ScenarioStep[];
  preconditions: string[];
  depends_on: string[];
  required_persona?: string | null;
  target_workflow?: string | null;
  target_pages: string[];
  target_endpoints: string[];
  expected_outcome: string;
  source_evidence: string[];
}

export interface PersonaItem {
  name: string;
  persona_type: string;
  description: string;
  role?: string | null;
  credential_role?: string | null;
  authentication_required: boolean;
  target_virtual_users: number;
  scenarios: string[];
  behavior_description: string;
}

export interface WorkflowDependency {
  workflow_name: string;
  depends_on: string[];
  execution_order: number;
  rationale?: string | null;
}

export interface PersonaWorkloadAllocation {
  persona_name: string;
  credential_role?: string | null;
  virtual_users: number;
  requests_per_second: number;
  think_time_ms: number;
  scenario_names: string[];
}

export interface WorkloadModel {
  total_virtual_users: number;
  target_requests_per_second: number;
  duration_seconds: number;
  persona_allocations: PersonaWorkloadAllocation[];
  notes?: string | null;
}

export interface PlanningResult {
  application_name: string;
  scenarios: ScenarioItem[];
  personas: PersonaItem[];
  workflow_dependencies: WorkflowDependency[];
  workload_model: WorkloadModel;
  rejected_scenarios: string[];
  planning_summary?: string | null;
}

export interface CampaignPlanResponse {
  campaign: CampaignRecord;
  application_map: ApplicationMap | null;
  scenarios: ScenarioItem[];
  personas: PersonaItem[];
  workflow_dependencies: WorkflowDependency[];
  workload_model: WorkloadModel | null;
  planning_result: PlanningResult | null;
  stage_status: Record<string, string>;
}

export interface SafetyCheckResult {
  approved: boolean;
  checks: string[];
  violations: string[];
  checked_at: string;
}

export interface EndpointExecutionMetrics {
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
}

export interface ConcurrencyStageMetrics {
  virtual_users: number;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  error_rate: number;
  requests_per_second: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  passed: boolean;
}

export interface CapacityProfile {
  load_profile: LoadProfile;
  max_tested_users: number;
  recommended_max_concurrent_users: number;
  breaking_point_users?: number | null;
  capacity_verdict: string;
  stages: ConcurrencyStageMetrics[];
}

export interface ExecutionSummary {
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  browser_runs: number;
  http_requests: number;
  websocket_connections: number;
  websocket_messages: number;
  duration_seconds: number;
  requests_per_second: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  status_code_counts: Record<string, number>;
  endpoint_metrics: Record<string, EndpointExecutionMetrics>;
  capacity_profile?: CapacityProfile | null;
  errors: string[];
}

export interface ValidationCheck {
  check_name: string;
  category: string;
  passed: boolean;
  severity: "info" | "warning" | "critical";
  details: string;
  observed_value?: string | null;
  expected_value?: string | null;
}

export interface ValidationSummary {
  overall_passed: boolean;
  total_checks: number;
  passed_checks: number;
  failed_checks: number;
  checks: ValidationCheck[];
  failed_scenarios: string[];
  slow_endpoints: string[];
  server_error_count: number;
  error_rate: number;
}

export interface CampaignReport {
  campaign_id: string;
  campaign_name: string;
  application_name: string;
  overall_verdict: "pass" | "degraded" | "fail";
  executive_summary: string;
  key_findings: string[];
  bottlenecks: string[];
  root_causes: string[];
  recommendations: string[];
  metrics_snapshot: Record<string, unknown>;
  validation_summary: ValidationSummary;
  generated_at: string;
}

export interface CampaignResultsResponse {
  campaign: CampaignRecord;
  safety_result: SafetyCheckResult | null;
  execution_results: ExecutionSummary | null;
  validation_results: ValidationSummary | null;
  final_report: CampaignReport | null;
  stage_status: Record<string, string>;
}

export interface CampaignReportResponse {
  campaign: CampaignRecord;
  report: CampaignReport | null;
  validation_results: ValidationSummary | null;
  stage_status: Record<string, string>;
}

export interface ProviderHealthStatus {
  provider: string;
  circuit_state: "closed" | "open" | "half_open";
  is_healthy: boolean;
  is_available: boolean;
  failure_count: number;
  success_count: number;
  cooldown_remaining: number;
  probe_in_progress: boolean;
}

export interface ProviderMetrics {
  provider: string;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  average_latency_ms: number;
  total_tokens: number;
  retry_count: number;
  fallback_count: number;
}

export interface LLMObservabilityResponse {
  health: Record<string, ProviderHealthStatus>;
  provider_metrics: Record<string, ProviderMetrics>;
  request_metrics: {
    total_requests: number;
    successful_requests: number;
    failed_requests: number;
    total_provider_attempts: number;
    failed_provider_attempts: number;
    successful_provider_attempts: number;
    total_fallbacks: number;
    average_latency_ms: number;
  };
}
