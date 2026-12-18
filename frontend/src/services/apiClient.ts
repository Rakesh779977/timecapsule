import type {
  APIKey,
  APIKeyCreated,
  DashboardMetrics,
  DemoTriggerResponse,
  FaultConfiguration,
  HealthStatus,
  Project,
  ReplayJob,
  ServiceInfo,
  SessionInfo,
  TraceDetail,
  TraceListResponse,
} from '../types/api';

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://localhost:8000';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

let inMemoryCsrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token;
}

function getCookie(name: string): string | null {
  const parts = document.cookie ? document.cookie.split('; ') : [];
  for (const part of parts) {
    const idx = part.indexOf('=');
    if (idx > -1 && part.slice(0, idx) === name) {
      return decodeURIComponent(part.slice(idx + 1));
    }
  }
  return null;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase();
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }

  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = inMemoryCsrfToken || getCookie('timecapsule_csrf');
    if (csrf) {
      headers.set('X-CSRF-Token', csrf);
    }
  }

  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    method,
    headers,
    credentials: 'include',
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore non-json error bodies
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthStatus>('/health'),

  getSession: async (): Promise<SessionInfo> => {
    const s = await request<SessionInfo>('/auth/session');
    if (s.csrf_token) setCsrfToken(s.csrf_token);
    return s;
  },

  login: async (email: string, password: string): Promise<{ email: string; csrf_token: string }> => {
    const res = await request<{ email: string; csrf_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setCsrfToken(res.csrf_token);
    return res;
  },

  logout: async (): Promise<void> => {
    await request<void>('/auth/logout', { method: 'POST' });
    setCsrfToken(null);
  },

  getDashboardMetrics: (projectId?: string) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return request<DashboardMetrics>(`/dashboard/metrics${qs}`);
  },

  listProjects: () => request<Project[]>('/projects'),

  createProject: (payload: {
    name: string;
    description?: string;
    retention_days?: number;
  }) =>
    request<Project>('/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateProject: (
    projectId: string,
    payload: {
      name?: string;
      description?: string;
      retention_days?: number;
      capture_config?: Record<string, unknown>;
    },
  ) =>
    request<Project>(`/projects/${projectId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  listApiKeys: (projectId: string) => request<APIKey[]>(`/projects/${projectId}/api-keys`),

  createApiKey: (projectId: string, name: string) =>
    request<APIKeyCreated>(`/projects/${projectId}/api-keys`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),

  revokeApiKey: (projectId: string, keyId: string) =>
    request<APIKey>(`/projects/${projectId}/api-keys/${keyId}`, {
      method: 'DELETE',
    }),

  purgeExpiredTraces: (projectId: string) =>
    request<{ deleted_traces: number }>(`/projects/${projectId}/retention/purge`, {
      method: 'POST',
    }),

  listServices: (projectId?: string) => {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return request<ServiceInfo[]>(`/services${qs}`);
  },

  listTraces: (params: {
    project_id?: string;
    service_id?: string;
    status?: string;
    search?: string;
    date_from?: string;
    date_to?: string;
    page?: number;
    page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params.project_id) sp.set('project_id', params.project_id);
    if (params.service_id) sp.set('service_id', params.service_id);
    if (params.status) sp.set('status', params.status);
    if (params.search) sp.set('search', params.search);
    if (params.date_from) sp.set('date_from', params.date_from);
    if (params.date_to) sp.set('date_to', params.date_to);
    if (params.page) sp.set('page', String(params.page));
    if (params.page_size) sp.set('page_size', String(params.page_size));
    const qs = sp.toString();
    return request<TraceListResponse>(`/traces${qs ? `?${qs}` : ''}`);
  },

  getTraceDetail: (traceId: string) => request<TraceDetail>(`/traces/${traceId}`),

  deleteTrace: (traceId: string) =>
    request<void>(`/traces/${traceId}`, { method: 'DELETE' }),

  createReplay: (
    traceId: string,
    payload: { target_app: string; fault_configuration: FaultConfiguration },
  ) =>
    request<ReplayJob>(`/traces/${traceId}/replays`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listReplays: (limit = 50) => request<ReplayJob[]>(`/replays?limit=${limit}`),

  getReplayJob: (jobId: string) => request<ReplayJob>(`/replays/${jobId}`),

  triggerDemoScenario: (scenarioName: string) =>
    request<DemoTriggerResponse>(`/demo/trigger/${encodeURIComponent(scenarioName)}`, {
      method: 'POST',
    }),
};
