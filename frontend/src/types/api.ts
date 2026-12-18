export interface HealthStatus {
  status: string;
  database: string;
  env: string;
  version: string;
}

export interface SessionInfo {
  authenticated: boolean;
  email: string | null;
  csrf_token: string | null;
}

export interface CaptureConfig {
  capture_request_body?: boolean;
  capture_response_body?: boolean;
  max_payload_bytes?: number;
  redacted_fields?: string[];
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  capture_config: CaptureConfig;
  retention_days: number;
  created_at: string;
}

export interface APIKey {
  id: string;
  project_id: string;
  key_prefix: string;
  name: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface APIKeyCreated extends APIKey {
  raw_key: string;
}

export interface ServiceInfo {
  id: string;
  project_id: string;
  name: string;
  environment: string;
  sdk_version: string;
  last_seen_at: string;
  trace_count: number;
  error_count: number;
  avg_duration_ms: number;
}

export interface SnapshotBody {
  captured?: boolean;
  reason?: string;
  size_bytes?: number;
  truncated?: boolean;
  json?: unknown;
  text?: string | null;
}

export interface HttpSnapshot {
  method?: string;
  path?: string;
  url?: string;
  query_string?: string;
  status_code?: number;
  headers?: Record<string, string>;
  body?: SnapshotBody;
}

export interface SpanRecord {
  id: string;
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  name: string;
  kind: 'server' | 'client' | 'internal' | string;
  status: 'ok' | 'error' | string;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  attributes: Record<string, unknown>;
  request_snapshot: HttpSnapshot | null;
  response_snapshot: HttpSnapshot | null;
  error_details: Record<string, unknown> | null;
}

export interface TraceListItem {
  id: string;
  project_id: string;
  service_id: string;
  service_name: string;
  environment: string;
  trace_id: string;
  root_span_id: string;
  request_method: string;
  request_path: string;
  request_status: number;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  status: 'ok' | 'error' | string;
  span_count: number;
  replay_count: number;
}

export interface TraceListResponse {
  items: TraceListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export type FaultProfile =
  | 'normal'
  | 'http_500'
  | 'connection_error'
  | 'timeout'
  | 'injected_latency'
  | 'custom_status'
  | 'selected_dependency_failure';

export interface FaultConfiguration {
  profile: FaultProfile;
  target_url_contains?: string | null;
  target_span_index?: number | null;
  custom_status_code?: number | null;
  custom_response_body?: Record<string, unknown> | string | null;
  delay_ms?: number;
  failure_mode?: 'http_status' | 'connection_error' | 'timeout';
  ignored_json_paths?: string[];
}

export interface JsonDifference {
  path: string;
  type: 'status_changed' | 'changed' | 'missing' | 'unexpected' | 'type_mismatch' | string;
  original: unknown;
  replayed: unknown;
}

export interface DependencyMatchDetail {
  call_index: number;
  method: string;
  url: string;
  matched: boolean;
  fixture_span_id: string | null;
  match_strategy: string;
  fault_applied: string | null;
  status_code: number | null;
  error: string | null;
  duration_ms: number;
}

export interface ReplayExecutionMetadata {
  target_app?: string;
  fault_profile?: string;
  original_duration_ms?: number;
  replayed_duration_ms?: number;
  duration_delta_ms?: number;
  fixtures_total?: number;
  fixtures_consumed?: number;
  dependency_calls_count?: number;
  unmatched_dependency_calls?: number;
  original_exception?: Record<string, unknown> | null;
  replayed_exception?: Record<string, unknown> | null;
  network_isolated?: boolean;
}

export interface ReplayResult {
  id: string;
  replay_job_id: string;
  original_status: number;
  replayed_status: number;
  original_response: HttpSnapshot;
  replayed_response: HttpSnapshot;
  response_match: boolean;
  differences: JsonDifference[];
  dependency_matches: DependencyMatchDetail[];
  execution_metadata: ReplayExecutionMetadata;
  created_at: string;
}

export interface ReplayJob {
  id: string;
  trace_id: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | string;
  fault_configuration: FaultConfiguration & { target_app?: string };
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  worker_id: string | null;
  attempts: number;
  max_attempts: number;
  lease_expires_at: string | null;
  last_heartbeat_at: string | null;
  error_message: string | null;
  result: ReplayResult | null;
}

export interface TraceDetail {
  id: string;
  project_id: string;
  service_id: string;
  service_name: string;
  environment: string;
  trace_id: string;
  root_span_id: string;
  request_method: string;
  request_path: string;
  request_status: number;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  status: string;
  sanitized_request_snapshot: HttpSnapshot;
  sanitized_response_snapshot: HttpSnapshot;
  spans: SpanRecord[];
  replay_jobs: ReplayJob[];
}

export interface SlowOperationMetric {
  name: string;
  kind: string;
  call_count: number;
  avg_duration_ms: number;
  max_duration_ms: number;
  error_count: number;
}

export interface ServiceHealthSummary {
  service_id: string;
  service_name: string;
  environment: string;
  sdk_version: string;
  last_seen_at: string;
  total_traces: number;
  error_traces: number;
  avg_duration_ms: number;
  health: 'healthy' | 'degraded' | 'failing';
}

export interface TraceVolumePoint {
  bucket: string;
  total: number;
  ok: number;
  error: number;
  avg_duration_ms: number;
}

export interface DashboardMetrics {
  total_traces: number;
  successful_traces: number;
  failed_traces: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_replays: number;
  slowest_operations: SlowOperationMetric[];
  recent_traces: TraceListItem[];
  service_health: ServiceHealthSummary[];
  trace_volume: TraceVolumePoint[];
}

export interface DemoTriggerResponse {
  scenario: string;
  status_code: number;
  trace_record_id?: string | null;
  trace_id?: string | null;
  response: Record<string, unknown>;
}
