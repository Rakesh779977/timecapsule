import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  Clock,
  GitCompare,
  Play,
  Trash2,
} from 'lucide-react';
import { api } from '../services/apiClient';
import { CopyButton } from '../components/CopyButton';
import { JsonViewer } from '../components/JsonViewer';
import { WaterfallTimeline } from '../components/WaterfallTimeline';
import { useToast } from '../hooks/useToast';
import type { FaultProfile, SpanRecord } from '../types/api';
import {
  formatDuration,
  formatTimestamp,
  methodColorClass,
  statusColorClass,
} from '../utils/format';

export function TraceDetailPage() {
  const { traceId = '' } = useParams<{ traceId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { pushToast } = useToast();

  const [selectedSpan, setSelectedSpan] = useState<SpanRecord | null>(null);
  const [quickProfile, setQuickProfile] = useState<FaultProfile>('normal');

  const { data: trace, isLoading, isError, error } = useQuery({
    queryKey: ['trace-detail', traceId],
    queryFn: () => api.getTraceDetail(traceId),
    enabled: Boolean(traceId),
    refetchInterval: (query) => {
      const jobs = query.state.data?.replay_jobs || [];
      return jobs.some((j) => j.status === 'pending' || j.status === 'running') ? 1500 : false;
    },
  });

  const replayMutation = useMutation({
    mutationFn: () =>
      api.createReplay(traceId, {
        target_app: trace?.service_name || 'checkout-service',
        fault_configuration: { profile: quickProfile },
      }),
    onSuccess: (job) => {
      pushToast({
        type: 'success',
        title: 'Replay job queued',
        message: `Job ${job.id.slice(0, 8)} created with profile '${quickProfile}'.`,
      });
      void queryClient.invalidateQueries({ queryKey: ['trace-detail', traceId] });
      navigate(`/app/replays?job=${job.id}&trace=${traceId}`);
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Failed to queue replay', message: err.message });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteTrace(traceId),
    onSuccess: () => {
      pushToast({ type: 'info', title: 'Trace deleted' });
      void queryClient.invalidateQueries({ queryKey: ['traces'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-metrics'] });
      navigate('/app/traces');
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Delete failed', message: err.message });
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-10 w-72 rounded bg-[#171c28]" />
        <div className="h-64 rounded-xl bg-[#11151e] border border-[#1e2433]" />
      </div>
    );
  }

  if (isError || !trace) {
    return (
      <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-6">
        <p className="text-sm text-rose-300">
          Could not load trace: {error instanceof Error ? error.message : 'Not found'}
        </p>
        <Link to="/app/traces" className="mt-3 inline-block text-xs text-cyan-400">
          ← Back to Traces
        </Link>
      </div>
    );
  }

  const activeSpan = selectedSpan || trace.spans[0] || null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <Link
            to="/app/traces"
            className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-cyan-300"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Traces
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`rounded border px-2 py-0.5 text-xs font-mono ${methodColorClass(trace.request_method)}`}
            >
              {trace.request_method}
            </span>
            <h1 className="text-xl font-semibold font-mono text-slate-100">
              {trace.request_path}
            </h1>
            <span
              className={`rounded border px-2 py-0.5 text-xs font-mono ${statusColorClass(trace.request_status)}`}
            >
              HTTP {trace.request_status}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
            <span>
              Service: <strong className="text-slate-200">{trace.service_name}</strong> (
              {trace.environment})
            </span>
            <span className="inline-flex items-center gap-1 font-mono">
              <Clock className="h-3.5 w-3.5 text-cyan-400" />
              {formatDuration(trace.duration_ms)}
            </span>
            <span>{formatTimestamp(trace.started_at)}</span>
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-slate-500">Trace ID:</span>
              <code className="font-mono text-slate-300">{trace.trace_id}</code>
              <CopyButton value={trace.trace_id} />
            </div>
          </div>
        </div>

        {/* Replay Action Bar */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Replay fault profile"
            value={quickProfile}
            onChange={(e) => setQuickProfile(e.target.value as FaultProfile)}
            className="rounded-lg border border-[#242b3a] bg-[#11151e] px-3 py-2 text-xs text-slate-200"
          >
            <option value="normal">Normal Replay (Recorded Fixtures)</option>
            <option value="http_500">Fault: Simulated HTTP 500</option>
            <option value="connection_error">Fault: Connection Error</option>
            <option value="timeout">Fault: Upstream Timeout</option>
            <option value="injected_latency">Fault: Injected Latency</option>
            <option value="custom_status">Fault: Custom HTTP 503</option>
            <option value="selected_dependency_failure">Fault: Targeted Dependency Failure</option>
          </select>

          <button
            type="button"
            disabled={replayMutation.isPending}
            onClick={() => replayMutation.mutate()}
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50 transition"
          >
            <Play className="h-3.5 w-3.5" />
            <span>{replayMutation.isPending ? 'Queuing...' : 'Replay Trace'}</span>
          </button>

          <Link
            to={`/app/replays?trace=${trace.id}`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#242b3a] bg-[#11151e] px-3 py-2 text-xs text-slate-200 hover:border-cyan-500/40"
          >
            <GitCompare className="h-3.5 w-3.5" />
            <span>Advanced Replay</span>
          </Link>

          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => deleteMutation.mutate()}
            title="Delete trace"
            className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2 text-rose-400 hover:bg-rose-500/20"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Waterfall */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">
            Execution Waterfall ({trace.spans.length} spans)
          </h2>
          <span className="text-xs text-slate-400">Click any span to inspect snapshots</span>
        </div>
        <WaterfallTimeline
          spans={trace.spans}
          traceStartedAt={trace.started_at}
          traceDurationMs={trace.duration_ms}
          selectedSpanId={activeSpan?.span_id || null}
          onSelectSpan={(span) => setSelectedSpan(span)}
        />
      </div>

      {/* Selected Span Inspector */}
      {activeSpan && (
        <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e2433] pb-3">
            <div>
              <h3 className="text-sm font-semibold font-mono text-slate-100">{activeSpan.name}</h3>
              <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-400 mt-1">
                <span>span_id: {activeSpan.span_id}</span>
                {activeSpan.parent_span_id && (
                  <span>parent_span_id: {activeSpan.parent_span_id}</span>
                )}
                <span>kind: {activeSpan.kind}</span>
                <span>duration: {formatDuration(activeSpan.duration_ms)}</span>
              </div>
            </div>
            <CopyButton value={activeSpan.span_id} label="Copy Span ID" />
          </div>

          {activeSpan.error_details && (
            <div className="rounded-lg border border-rose-500/35 bg-rose-950/25 p-3 flex items-start gap-2.5">
              <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
              <div className="text-xs font-mono text-rose-200 space-y-1">
                <p className="font-semibold">
                  {String(activeSpan.error_details.type || 'Error')}:{' '}
                  {String(activeSpan.error_details.message || '')}
                </p>
              </div>
            </div>
          )}

          <div className="grid lg:grid-cols-2 gap-4">
            <JsonViewer
              title="Span Request / Attributes"
              data={activeSpan.request_snapshot || activeSpan.attributes}
            />
            <JsonViewer
              title="Span Response / Error Snapshot"
              data={activeSpan.response_snapshot || activeSpan.error_details || {}}
            />
          </div>
        </div>
      )}

      {/* Root Inbound Request & Response Snapshots */}
      <div className="grid lg:grid-cols-2 gap-4">
        <JsonViewer
          title="Sanitized Inbound Request Snapshot"
          data={trace.sanitized_request_snapshot}
        />
        <JsonViewer
          title="Sanitized Inbound Response Snapshot"
          data={trace.sanitized_response_snapshot}
        />
      </div>

      {/* Previous Replays for this Trace */}
      {trace.replay_jobs.length > 0 && (
        <div className="rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
          <div className="border-b border-[#242b3a] px-5 py-3">
            <h2 className="text-sm font-semibold text-slate-100">Replay History</h2>
          </div>
          <div className="divide-y divide-[#1b2130]">
            {trace.replay_jobs.map((job) => (
              <Link
                key={job.id}
                to={`/app/replays?job=${job.id}&trace=${trace.id}`}
                className="px-5 py-3 flex items-center justify-between hover:bg-[#161c28] transition text-xs"
              >
                <div className="flex items-center gap-3">
                  <span className="font-mono text-cyan-300">{job.id.slice(0, 8)}</span>
                  <span className="rounded border border-[#242b3a] bg-[#0b0e14] px-2 py-0.5 font-mono text-slate-300">
                    {job.fault_configuration?.profile || 'normal'}
                  </span>
                  <span className="text-slate-400">{formatTimestamp(job.created_at)}</span>
                </div>
                <div className="flex items-center gap-3">
                  {job.result && (
                    <span
                      className={`font-mono ${
                        job.result.response_match ? 'text-emerald-400' : 'text-amber-300'
                      }`}
                    >
                      {job.result.original_status} → {job.result.replayed_status} (
                      {job.result.response_match ? 'MATCH' : `${job.result.differences.length} diffs`})
                    </span>
                  )}
                  <span className="font-mono uppercase text-slate-300">{job.status}</span>
                </div>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
