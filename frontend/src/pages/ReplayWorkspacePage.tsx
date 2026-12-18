import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  GitCompare,
  Play,
  RefreshCw,
  Shield,
} from 'lucide-react';
import { api } from '../services/apiClient';
import { JsonViewer } from '../components/JsonViewer';
import { useToast } from '../hooks/useToast';
import type { FaultConfiguration, FaultProfile } from '../types/api';
import { formatDuration, formatTimestamp, statusColorClass } from '../utils/format';

export function ReplayWorkspacePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { pushToast } = useToast();

  const initialJobId = searchParams.get('job') || '';
  const initialTraceId = searchParams.get('trace') || '';

  const [selectedTraceId, setSelectedTraceId] = useState(initialTraceId);
  const [selectedJobId, setSelectedJobId] = useState(initialJobId);

  const [profile, setProfile] = useState<FaultProfile>('normal');
  const [targetUrlContains, setTargetUrlContains] = useState('');
  const [targetSpanIndex, setTargetSpanIndex] = useState('');
  const [customStatusCode, setCustomStatusCode] = useState(503);
  const [delayMs, setDelayMs] = useState(250);
  const [failureMode, setFailureMode] = useState<'http_status' | 'connection_error' | 'timeout'>(
    'http_status',
  );
  const [ignoredPathsInput, setIgnoredPathsInput] = useState('');

  const { data: tracesList } = useQuery({
    queryKey: ['traces', 'replay-picker'],
    queryFn: () => api.listTraces({ page: 1, page_size: 25 }),
  });

  const { data: recentJobs, refetch: refetchJobs } = useQuery({
    queryKey: ['replays-list'],
    queryFn: () => api.listReplays(30),
    refetchInterval: 4000,
  });

  useEffect(() => {
    if (!selectedTraceId && tracesList?.items.length) {
      setSelectedTraceId(tracesList.items[0].id);
    }
  }, [selectedTraceId, tracesList]);

  useEffect(() => {
    if (!selectedJobId && recentJobs?.length) {
      setSelectedJobId(recentJobs[0].id);
    }
  }, [selectedJobId, recentJobs]);

  const { data: activeJob } = useQuery({
    queryKey: ['replay-job', selectedJobId],
    queryFn: () => api.getReplayJob(selectedJobId),
    enabled: Boolean(selectedJobId),
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st === 'pending' || st === 'running' ? 1000 : false;
    },
  });

  const createReplay = useMutation({
    mutationFn: () => {
      if (!selectedTraceId) {
        throw new Error('Select a trace to replay first.');
      }
      const faultConfig: FaultConfiguration = {
        profile,
        target_url_contains: targetUrlContains.trim() || null,
        target_span_index: targetSpanIndex !== '' ? Number(targetSpanIndex) : null,
        custom_status_code:
          profile === 'custom_status' || profile === 'selected_dependency_failure'
            ? customStatusCode
            : null,
        delay_ms: profile === 'injected_latency' ? delayMs : 0,
        failure_mode: failureMode,
        ignored_json_paths: ignoredPathsInput
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      };

      const traceItem = tracesList?.items.find((t) => t.id === selectedTraceId);
      return api.createReplay(selectedTraceId, {
        target_app: traceItem?.service_name || 'checkout-service',
        fault_configuration: faultConfig,
      });
    },
    onSuccess: (job) => {
      setSelectedJobId(job.id);
      setSearchParams({ job: job.id, trace: selectedTraceId });
      pushToast({
        type: 'success',
        title: 'Replay job submitted',
        message: `Worker will process job ${job.id.slice(0, 8)} shortly.`,
      });
      void queryClient.invalidateQueries({ queryKey: ['replays-list'] });
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Replay submission failed', message: err.message });
    },
  });

  const result = activeJob?.result;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Replay Workspace</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Replay recorded executions against isolated ASGI adapters with deterministic fault
            injection and structural JSON diffing.
          </p>
        </div>
        <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-mono text-emerald-300">
          <Shield className="h-3.5 w-3.5" />
          <span>External Network Blocked</span>
        </div>
      </div>

      {/* Configuration Panel + Job Selector */}
      <div className="grid lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-4">
          <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-cyan-400" />
            <span>Configure & Launch Replay</span>
          </h2>

          <div>
            <label htmlFor="replay-trace" className="block text-xs text-slate-400 mb-1">
              Target Trace
            </label>
            <select
              id="replay-trace"
              value={selectedTraceId}
              onChange={(e) => setSelectedTraceId(e.target.value)}
              className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-2 text-xs font-mono text-slate-100"
            >
              {!tracesList?.items.length && <option value="">No traces available</option>}
              {tracesList?.items.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.request_method} {t.request_path} ({t.request_status}) — {t.trace_id.slice(0, 10)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="fault-profile" className="block text-xs text-slate-400 mb-1">
              Fault Injection Profile
            </label>
            <select
              id="fault-profile"
              value={profile}
              onChange={(e) => setProfile(e.target.value as FaultProfile)}
              className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-2 text-xs text-slate-100"
            >
              <option value="normal">1. Normal Replay (Recorded Fixtures)</option>
              <option value="http_500">2. Simulated HTTP 500</option>
              <option value="connection_error">3. Simulated Connection Error</option>
              <option value="timeout">4. Simulated Timeout</option>
              <option value="injected_latency">5. Injected Latency</option>
              <option value="custom_status">6. Custom Response Status</option>
              <option value="selected_dependency_failure">7. Selected Dependency Failure</option>
            </select>
          </div>

          {profile === 'injected_latency' && (
            <div>
              <label htmlFor="delay-ms" className="block text-xs text-slate-400 mb-1">
                Injected Delay (ms, max 10000)
              </label>
              <input
                id="delay-ms"
                type="number"
                min={0}
                max={10000}
                value={delayMs}
                onChange={(e) => setDelayMs(Number(e.target.value))}
                className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
              />
            </div>
          )}

          {(profile === 'custom_status' || profile === 'selected_dependency_failure') && (
            <div className="grid grid-cols-2 gap-3">
              {profile === 'selected_dependency_failure' && (
                <div>
                  <label htmlFor="failure-mode" className="block text-xs text-slate-400 mb-1">
                    Failure Mode
                  </label>
                  <select
                    id="failure-mode"
                    value={failureMode}
                    onChange={(e) =>
                      setFailureMode(
                        e.target.value as 'http_status' | 'connection_error' | 'timeout',
                      )
                    }
                    className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-2.5 py-1.5 text-xs text-slate-100"
                  >
                    <option value="http_status">HTTP Status</option>
                    <option value="connection_error">Connection Error</option>
                    <option value="timeout">Timeout</option>
                  </select>
                </div>
              )}
              <div>
                <label htmlFor="custom-status" className="block text-xs text-slate-400 mb-1">
                  HTTP Status Code
                </label>
                <input
                  id="custom-status"
                  type="number"
                  min={100}
                  max={599}
                  value={customStatusCode}
                  onChange={(e) => setCustomStatusCode(Number(e.target.value))}
                  className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
                />
              </div>
            </div>
          )}

          {profile === 'selected_dependency_failure' && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="target-url" className="block text-xs text-slate-400 mb-1">
                  Target URL Substring
                </label>
                <input
                  id="target-url"
                  type="text"
                  placeholder="e.g. pricing"
                  value={targetUrlContains}
                  onChange={(e) => setTargetUrlContains(e.target.value)}
                  className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
                />
              </div>
              <div>
                <label htmlFor="target-idx" className="block text-xs text-slate-400 mb-1">
                  Or Call Index (0-based)
                </label>
                <input
                  id="target-idx"
                  type="number"
                  min={0}
                  placeholder="0"
                  value={targetSpanIndex}
                  onChange={(e) => setTargetSpanIndex(e.target.value)}
                  className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
                />
              </div>
            </div>
          )}

          <div>
            <label htmlFor="ignored-paths" className="block text-xs text-slate-400 mb-1">
              Ignored Nondeterministic JSON Paths (comma-separated)
            </label>
            <input
              id="ignored-paths"
              type="text"
              placeholder="$.timestamp, $.request_id"
              value={ignoredPathsInput}
              onChange={(e) => setIgnoredPathsInput(e.target.value)}
              className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>

          <button
            type="button"
            disabled={createReplay.isPending || !selectedTraceId}
            onClick={() => createReplay.mutate()}
            className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-cyan-500 py-2.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50 transition"
          >
            <Play className="h-3.5 w-3.5" />
            <span>{createReplay.isPending ? 'Submitting Job...' : 'Run Replay Job'}</span>
          </button>
        </div>

        {/* Recent Jobs List */}
        <div className="lg:col-span-7 rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden flex flex-col">
          <div className="border-b border-[#242b3a] px-5 py-3.5 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">Recent Replay Jobs</h2>
            <button
              type="button"
              onClick={() => refetchJobs()}
              className="text-xs text-slate-400 hover:text-cyan-300 inline-flex items-center gap-1"
            >
              <RefreshCw className="h-3 w-3" /> Refresh
            </button>
          </div>
          {!recentJobs?.length ? (
            <div className="p-8 text-center text-xs text-slate-500">
              No replay jobs queued yet. Select a trace and run your first replay.
            </div>
          ) : (
            <div className="divide-y divide-[#1b2130] max-h-80 overflow-y-auto">
              {recentJobs.map((job) => {
                const isSelected = job.id === selectedJobId;
                return (
                  <button
                    key={job.id}
                    type="button"
                    onClick={() => {
                      setSelectedJobId(job.id);
                      setSearchParams({ job: job.id, trace: job.trace_id });
                    }}
                    className={`w-full px-5 py-3 flex items-center justify-between text-left text-xs transition ${
                      isSelected ? 'bg-cyan-500/10' : 'hover:bg-[#161c28]'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="font-mono text-cyan-300">{job.id.slice(0, 8)}</span>
                      <span className="rounded border border-[#242b3a] bg-[#090b10] px-2 py-0.5 font-mono text-slate-300">
                        {job.fault_configuration?.profile || 'normal'}
                      </span>
                      <span className="text-slate-500 truncate">
                        {formatTimestamp(job.created_at)}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      {job.result && (
                        <span
                          className={`font-mono ${
                            job.result.response_match ? 'text-emerald-400' : 'text-amber-300'
                          }`}
                        >
                          {job.result.original_status} → {job.result.replayed_status}
                        </span>
                      )}
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-mono uppercase border ${
                          job.status === 'completed'
                            ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
                            : job.status === 'failed'
                              ? 'text-rose-400 bg-rose-500/10 border-rose-500/30'
                              : 'text-amber-300 bg-amber-500/10 border-amber-500/30'
                        }`}
                      >
                        {job.status}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Active Job Comparison View */}
      {activeJob && (
        <div className="space-y-5">
          <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                {activeJob.status === 'completed' && result ? (
                  result.response_match ? (
                    <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                  ) : (
                    <AlertTriangle className="h-5 w-5 text-amber-400" />
                  )
                ) : (
                  <Clock className="h-5 w-5 text-cyan-400 animate-spin" />
                )}
                <div>
                  <h2 className="text-sm font-semibold text-slate-100">
                    Job {activeJob.id.slice(0, 8)} —{' '}
                    <span className="uppercase font-mono">{activeJob.status}</span>
                  </h2>
                  <p className="text-xs text-slate-400">
                    Worker: <code className="text-slate-300">{activeJob.worker_id || 'waiting'}</code>{' '}
                    • Attempts: {activeJob.attempts}/{activeJob.max_attempts} •{' '}
                    <Link
                      to={`/app/traces/${activeJob.trace_id}`}
                      className="text-cyan-400 hover:underline"
                    >
                      Inspect Original Trace
                    </Link>
                  </p>
                </div>
              </div>

              {result && (
                <div className="flex flex-wrap items-center gap-4 text-xs font-mono">
                  <div>
                    <span className="text-slate-500 mr-1.5">Original:</span>
                    <span className={`rounded border px-2 py-0.5 ${statusColorClass(result.original_status)}`}>
                      HTTP {result.original_status}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 mr-1.5">Replayed:</span>
                    <span className={`rounded border px-2 py-0.5 ${statusColorClass(result.replayed_status)}`}>
                      HTTP {result.replayed_status}
                    </span>
                  </div>
                  <div className="text-slate-300">
                    {formatDuration(result.execution_metadata.original_duration_ms || 0)} →{' '}
                    {formatDuration(result.execution_metadata.replayed_duration_ms || 0)}
                  </div>
                </div>
              )}
            </div>

            {activeJob.error_message && (
              <div className="mt-4 rounded-lg border border-rose-500/35 bg-rose-950/20 p-3 text-xs font-mono text-rose-300">
                {activeJob.error_message}
              </div>
            )}
          </div>

          {result && (
            <>
              {/* Dependency Matching Table */}
              <div className="rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
                <div className="border-b border-[#242b3a] px-5 py-3 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-100">
                    Intercepted Dependency Calls ({result.dependency_matches.length})
                  </h3>
                  <span className="text-xs font-mono text-slate-400">
                    Fixtures consumed: {result.execution_metadata.fixtures_consumed ?? 0}/
                    {result.execution_metadata.fixtures_total ?? 0}
                  </span>
                </div>
                {result.dependency_matches.length === 0 ? (
                  <div className="p-5 text-xs text-slate-500">
                    No outbound HTTP dependency calls were executed during this replay.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-[#242b3a] bg-[#141925] text-[11px] uppercase text-slate-400">
                        <tr>
                          <th className="px-4 py-2.5">#</th>
                          <th className="px-4 py-2.5">Call</th>
                          <th className="px-4 py-2.5">Fixture Match</th>
                          <th className="px-4 py-2.5">Fault Applied</th>
                          <th className="px-4 py-2.5">Result</th>
                          <th className="px-4 py-2.5 text-right">Duration</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#1b2130]">
                        {result.dependency_matches.map((dep) => (
                          <tr key={dep.call_index}>
                            <td className="px-4 py-2.5 font-mono text-slate-400">
                              {dep.call_index}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-slate-200">
                              <span className="text-cyan-300 mr-1.5">{dep.method}</span>
                              {dep.url}
                            </td>
                            <td className="px-4 py-2.5 font-mono">
                              {dep.matched ? (
                                <span className="text-emerald-400">{dep.match_strategy}</span>
                              ) : (
                                <span className="text-rose-400">UNMATCHED</span>
                              )}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-amber-300">
                              {dep.fault_applied || '—'}
                            </td>
                            <td className="px-4 py-2.5 font-mono">
                              {dep.status_code ? (
                                <span
                                  className={`rounded border px-1.5 py-0.5 ${statusColorClass(dep.status_code)}`}
                                >
                                  {dep.status_code}
                                </span>
                              ) : (
                                <span className="text-rose-400">{dep.error || 'Exception'}</span>
                              )}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-right text-slate-400">
                              {formatDuration(dep.duration_ms)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Structural JSON Differences */}
              <div className="rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
                <div className="border-b border-[#242b3a] px-5 py-3 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-100">
                    Execution Differences ({result.differences.length})
                  </h3>
                  <span
                    className={`text-xs font-mono ${
                      result.response_match ? 'text-emerald-400' : 'text-amber-300'
                    }`}
                  >
                    {result.response_match ? 'EXACT MATCH' : 'BEHAVIOR DIVERGED'}
                  </span>
                </div>
                {result.differences.length === 0 ? (
                  <div className="p-5 text-xs text-emerald-300">
                    Replayed status and JSON response match the original production trace.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-[#242b3a] bg-[#141925] text-[11px] uppercase text-slate-400">
                        <tr>
                          <th className="px-4 py-2.5">JSON Path</th>
                          <th className="px-4 py-2.5">Diff Type</th>
                          <th className="px-4 py-2.5">Original</th>
                          <th className="px-4 py-2.5">Replayed</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#1b2130] font-mono">
                        {result.differences.map((d, idx) => (
                          <tr key={`${d.path}-${idx}`}>
                            <td className="px-4 py-2.5 text-cyan-300">{d.path}</td>
                            <td className="px-4 py-2.5 text-amber-300">{d.type}</td>
                            <td className="px-4 py-2.5 text-emerald-300">
                              {JSON.stringify(d.original)}
                            </td>
                            <td className="px-4 py-2.5 text-rose-300">
                              {JSON.stringify(d.replayed)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Side-by-Side Response Snapshots */}
              <div className="grid lg:grid-cols-2 gap-4">
                <JsonViewer
                  title={`Original Response (HTTP ${result.original_status})`}
                  data={result.original_response}
                  maxHeightClass="max-h-96"
                />
                <JsonViewer
                  title={`Replayed Response (HTTP ${result.replayed_status})`}
                  data={result.replayed_response}
                  maxHeightClass="max-h-96"
                />
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
