import React from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ToastProvider } from '../hooks/useToast';
import { LandingPage } from '../pages/LandingPage';
import { DashboardPage } from '../pages/DashboardPage';
import { TracesPage } from '../pages/TracesPage';
import { TraceDetailPage } from '../pages/TraceDetailPage';
import { ReplayWorkspacePage } from '../pages/ReplayWorkspacePage';
import { api } from '../services/apiClient';

function renderWithProviders(ui: React.ReactElement, initialEntries = ['/']) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('TimeCapsule Frontend', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders public landing page with tagline and CTA', () => {
    renderWithProviders(<LandingPage />);
    expect(screen.getByText(/Replay the bug,/i)).toBeInTheDocument();
    expect(screen.getByText(/Launch Replay Console/i)).toBeInTheDocument();
  });

  it('displays dashboard loading, metrics data, and handles API error state', async () => {
    vi.spyOn(api, 'getDashboardMetrics').mockResolvedValueOnce({
      total_traces: 12,
      successful_traces: 10,
      failed_traces: 2,
      avg_latency_ms: 42.5,
      p95_latency_ms: 110.2,
      total_replays: 3,
      slowest_operations: [
        {
          name: 'HTTP POST pricing.internal/v1/pricing/calculate',
          kind: 'client',
          call_count: 12,
          avg_duration_ms: 28.0,
          max_duration_ms: 95.0,
          error_count: 1,
        },
      ],
      recent_traces: [],
      service_health: [],
      trace_volume: [],
    });

    renderWithProviders(<DashboardPage />);
    await waitFor(() => expect(screen.getByText('12')).toBeInTheDocument());
    expect(screen.getByText('10')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();

    // Error state test
    vi.spyOn(api, 'getDashboardMetrics').mockRejectedValueOnce(new Error('Backend unreachable'));
    renderWithProviders(<DashboardPage />);
    await waitFor(() =>
      expect(screen.getByText(/Failed to load dashboard metrics: Backend unreachable/i)).toBeInTheDocument(),
    );
  });

  it('renders traces page with filters and empty state', async () => {
    vi.spyOn(api, 'listServices').mockResolvedValue([]);
    const listTracesSpy = vi.spyOn(api, 'listTraces').mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });

    renderWithProviders(<TracesPage />);
    await waitFor(() =>
      expect(screen.getByText(/No traces matched your filters/i)).toBeInTheDocument(),
    );

    const statusSelect = screen.getByLabelText('Filter by status');
    await userEvent.selectOptions(statusSelect, 'error');
    await waitFor(() => expect(listTracesSpy).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'error' })));
  });

  it('renders trace detail waterfall and submits replay', async () => {
    vi.spyOn(api, 'getTraceDetail').mockResolvedValue({
      id: 'trace-rec-1',
      project_id: 'proj-1',
      service_id: 'svc-1',
      service_name: 'checkout-service',
      environment: 'development',
      trace_id: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
      root_span_id: 'bbbbbbbbbbbbbbbb',
      request_method: 'POST',
      request_path: '/orders/checkout',
      request_status: 503,
      started_at: '2026-12-12T10:00:00Z',
      finished_at: '2026-12-12T10:00:00.050Z',
      duration_ms: 50,
      status: 'error',
      sanitized_request_snapshot: { method: 'POST', path: '/orders/checkout' },
      sanitized_response_snapshot: { status_code: 503 },
      spans: [
        {
          id: 'sp-1',
          trace_id: 'trace-rec-1',
          span_id: 'bbbbbbbbbbbbbbbb',
          parent_span_id: null,
          name: 'POST /orders/checkout',
          kind: 'server',
          status: 'error',
          started_at: '2026-12-12T10:00:00Z',
          finished_at: '2026-12-12T10:00:00.050Z',
          duration_ms: 50,
          attributes: {},
          request_snapshot: null,
          response_snapshot: null,
          error_details: null,
        },
        {
          id: 'sp-2',
          trace_id: 'trace-rec-1',
          span_id: 'cccccccccccccccc',
          parent_span_id: 'bbbbbbbbbbbbbbbb',
          name: 'HTTP POST inventory.internal/v1/inventory/check',
          kind: 'client',
          status: 'error',
          started_at: '2026-12-12T10:00:00.010Z',
          finished_at: '2026-12-12T10:00:00.040Z',
          duration_ms: 30,
          attributes: {},
          request_snapshot: null,
          response_snapshot: null,
          error_details: { type: 'HTTPStatusError', message: 'Upstream 503' },
        },
      ],
      replay_jobs: [],
    });

    const createReplaySpy = vi.spyOn(api, 'createReplay').mockResolvedValue({
      id: 'job-123',
      trace_id: 'trace-rec-1',
      status: 'pending',
      fault_configuration: { profile: 'normal' },
      created_at: '2026-12-12T10:01:00Z',
      started_at: null,
      finished_at: null,
      worker_id: null,
      attempts: 0,
      max_attempts: 3,
      lease_expires_at: null,
      last_heartbeat_at: null,
      error_message: null,
      result: null,
    });

    renderWithProviders(
      <Routes>
        <Route path="/app/traces/:traceId" element={<TraceDetailPage />} />
        <Route path="/app/replays" element={<div>Replay Route</div>} />
      </Routes>,
      ['/app/traces/trace-rec-1'],
    );

    await waitFor(() =>
      expect(screen.getByText('HTTP POST inventory.internal/v1/inventory/check')).toBeInTheDocument(),
    );
    await userEvent.click(screen.getByRole('button', { name: /Replay Trace/i }));
    await waitFor(() => expect(createReplaySpy).toHaveBeenCalledTimes(1));
  });

  it('renders replay workspace comparison differences', async () => {
    vi.spyOn(api, 'listTraces').mockResolvedValue({
      items: [
        {
          id: 'trace-rec-1',
          project_id: 'proj-1',
          service_id: 'svc-1',
          service_name: 'checkout-service',
          environment: 'development',
          trace_id: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
          root_span_id: 'bbbbbbbbbbbbbbbb',
          request_method: 'POST',
          request_path: '/orders/checkout',
          request_status: 200,
          started_at: '2026-12-12T10:00:00Z',
          finished_at: '2026-12-12T10:00:00.050Z',
          duration_ms: 50,
          status: 'ok',
          span_count: 3,
          replay_count: 1,
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
      total_pages: 1,
    });
    vi.spyOn(api, 'listReplays').mockResolvedValue([]);
    vi.spyOn(api, 'getReplayJob').mockResolvedValue({
      id: 'job-999',
      trace_id: 'trace-rec-1',
      status: 'completed',
      fault_configuration: { profile: 'http_500' },
      created_at: '2026-12-12T10:01:00Z',
      started_at: '2026-12-12T10:01:01Z',
      finished_at: '2026-12-12T10:01:02Z',
      worker_id: 'worker-1',
      attempts: 1,
      max_attempts: 3,
      lease_expires_at: null,
      last_heartbeat_at: null,
      error_message: null,
      result: {
        id: 'res-1',
        replay_job_id: 'job-999',
        original_status: 200,
        replayed_status: 500,
        original_response: { status_code: 200, body: { json: { status: 'success', total: 1200 } } },
        replayed_response: { status_code: 500, body: { json: { status: 'failed', total: 0 } } },
        response_match: false,
        differences: [
          { path: '$.http.status_code', type: 'status_changed', original: 200, replayed: 500 },
          { path: '$.status', type: 'changed', original: 'success', replayed: 'failed' },
        ],
        dependency_matches: [
          {
            call_index: 0,
            method: 'POST',
            url: 'http://inventory.internal/v1/inventory/check',
            matched: true,
            fixture_span_id: 'sp-c1',
            match_strategy: 'exact_method_url_body_fifo',
            fault_applied: 'http_500',
            status_code: 500,
            error: 'Injected HTTP 500',
            duration_ms: 2.4,
          },
        ],
        execution_metadata: {
          original_duration_ms: 50,
          replayed_duration_ms: 12,
          fixtures_total: 2,
          fixtures_consumed: 1,
        },
        created_at: '2026-12-12T10:01:02Z',
      },
    });

    renderWithProviders(<ReplayWorkspacePage />, ['/app/replays?job=job-999&trace=trace-rec-1']);
    await waitFor(() => expect(screen.getByText('BEHAVIOR DIVERGED')).toBeInTheDocument());
    expect(screen.getByText('$.http.status_code')).toBeInTheDocument();
    expect(screen.getByText('$.status')).toBeInTheDocument();
    expect(screen.getByText('exact_method_url_body_fifo')).toBeInTheDocument();
  });
});
