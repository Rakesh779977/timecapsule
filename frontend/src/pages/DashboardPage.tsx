import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  GitCompare,
  Server,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/apiClient';
import { formatDuration, formatRelativeTime, methodColorClass, statusColorClass } from '../utils/format';

export function DashboardPage() {
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['dashboard-metrics'],
    queryFn: () => api.getDashboardMetrics(),
    refetchInterval: 15_000,
  });

  if (isLoading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-8 w-52 bg-[#171c28] rounded" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 rounded-xl bg-[#11151e] border border-[#1e2433]" />
          ))}
        </div>
        <div className="h-72 rounded-xl bg-[#11151e] border border-[#1e2433]" />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-6">
        <p className="text-sm font-medium text-rose-300">
          Failed to load dashboard metrics: {error instanceof Error ? error.message : 'Unknown error'}
        </p>
        <button
          type="button"
          onClick={() => refetch()}
          className="mt-3 rounded-lg bg-[#171c28] px-3 py-1.5 text-xs text-slate-200 border border-[#242b3a]"
        >
          Retry
        </button>
      </div>
    );
  }

  const statCards = [
    {
      label: 'Total Traces',
      value: data.total_traces.toLocaleString(),
      sub: `${data.total_replays} replays executed`,
      icon: Activity,
      tone: 'text-cyan-400',
    },
    {
      label: 'Successful Traces',
      value: data.successful_traces.toLocaleString(),
      sub:
        data.total_traces > 0
          ? `${Math.round((data.successful_traces / data.total_traces) * 100)}% pass rate`
          : 'No traces recorded yet',
      icon: CheckCircle2,
      tone: 'text-emerald-400',
    },
    {
      label: 'Failed Traces',
      value: data.failed_traces.toLocaleString(),
      sub: 'HTTP 5xx or unhandled exception',
      icon: AlertTriangle,
      tone: 'text-rose-400',
    },
    {
      label: 'Avg / P95 Latency',
      value: formatDuration(data.avg_latency_ms),
      sub: `P95 ${formatDuration(data.p95_latency_ms)}`,
      icon: Clock,
      tone: 'text-amber-400',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Observability Overview</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Live execution telemetry, dependency bottlenecks, and replay diagnostics.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/app/traces"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#242b3a] bg-[#11151e] px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40"
          >
            <span>Browse Traces</span>
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
          <Link
            to="/app/replays"
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <GitCompare className="h-3.5 w-3.5" />
            <span>Replay Workspace</span>
          </Link>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {statCards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-xl border border-[#242b3a] bg-[#11151e] p-4 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">{card.label}</span>
                <Icon className={`h-4 w-4 ${card.tone}`} />
              </div>
              <div className="mt-3">
                <p className="text-2xl font-semibold font-mono text-slate-100">{card.value}</p>
                <p className="text-[11px] text-slate-500 mt-1">{card.sub}</p>
              </div>
            </div>
          );
        })}
      </div>

      {/* Volume Chart + Service Health */}
      <div className="grid lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 rounded-xl border border-[#242b3a] bg-[#11151e] p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Trace Volume</h2>
              <p className="text-xs text-slate-400">Healthy vs failed executions over time</p>
            </div>
          </div>
          {data.trace_volume.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-slate-500 border border-dashed border-[#242b3a] rounded-lg">
              No traces recorded yet. Use &ldquo;Generate Demo Trace&rdquo; to ingest sample traffic.
            </div>
          ) : (
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.trace_volume}>
                  <defs>
                    <linearGradient id="okGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#22d3ee" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="errGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#f43f5e" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e2433" />
                  <XAxis dataKey="bucket" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0e121a',
                      borderColor: '#242b3a',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="ok"
                    name="Successful"
                    stroke="#22d3ee"
                    fillOpacity={1}
                    fill="url(#okGrad)"
                  />
                  <Area
                    type="monotone"
                    dataKey="error"
                    name="Failed"
                    stroke="#f43f5e"
                    fillOpacity={1}
                    fill="url(#errGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="lg:col-span-4 rounded-xl border border-[#242b3a] bg-[#11151e] p-5 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-100">Service Health</h2>
            <Link to="/app/services" className="text-xs text-cyan-400 hover:text-cyan-300">
              View all
            </Link>
          </div>
          {data.service_health.length === 0 ? (
            <div className="flex-1 flex flex-col items-center justify-center text-xs text-slate-500 py-8">
              <Server className="h-6 w-6 mb-2 text-slate-600" />
              <span>No instrumented services seen yet</span>
            </div>
          ) : (
            <div className="space-y-2.5">
              {data.service_health.map((svc) => (
                <div
                  key={svc.service_id}
                  className="rounded-lg border border-[#1f2636] bg-[#0b0e14] px-3.5 py-2.5 flex items-center justify-between"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-slate-200 truncate">
                      {svc.service_name}
                    </p>
                    <p className="text-[11px] font-mono text-slate-500">
                      {svc.environment} • {svc.total_traces} traces •{' '}
                      {formatDuration(svc.avg_duration_ms)}
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-mono uppercase border ${
                      svc.health === 'healthy'
                        ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
                        : svc.health === 'degraded'
                          ? 'text-amber-400 bg-amber-500/10 border-amber-500/30'
                          : 'text-rose-400 bg-rose-500/10 border-rose-500/30'
                    }`}
                  >
                    {svc.health}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Slowest Operations + Recent Traces */}
      <div className="grid lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
          <div className="border-b border-[#242b3a] px-5 py-3.5">
            <h2 className="text-sm font-semibold text-slate-100">Slowest Operations</h2>
          </div>
          {data.slowest_operations.length === 0 ? (
            <div className="p-6 text-xs text-slate-500">No span latency records available.</div>
          ) : (
            <div className="divide-y divide-[#1b2130]">
              {data.slowest_operations.map((op) => (
                <div key={`${op.kind}-${op.name}`} className="px-5 py-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-mono text-xs text-slate-200 truncate">{op.name}</p>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      {op.call_count} calls • {op.error_count} errors
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="font-mono text-xs text-amber-300">
                      {formatDuration(op.avg_duration_ms)} avg
                    </p>
                    <p className="font-mono text-[10px] text-slate-500">
                      {formatDuration(op.max_duration_ms)} max
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
          <div className="border-b border-[#242b3a] px-5 py-3.5 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">Recent Traces</h2>
            <Link to="/app/traces" className="text-xs text-cyan-400 hover:text-cyan-300">
              View all traces
            </Link>
          </div>
          {data.recent_traces.length === 0 ? (
            <div className="p-6 text-xs text-slate-500">
              No traces captured yet. Click &ldquo;Generate Demo Trace&rdquo; in the sidebar.
            </div>
          ) : (
            <div className="divide-y divide-[#1b2130]">
              {data.recent_traces.map((t) => (
                <Link
                  key={t.id}
                  to={`/app/traces/${t.id}`}
                  className="px-5 py-3 flex items-center justify-between gap-3 hover:bg-[#161c28] transition"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-mono ${methodColorClass(t.request_method)}`}
                    >
                      {t.request_method}
                    </span>
                    <span className="font-mono text-xs text-slate-200 truncate">
                      {t.request_path}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[11px] font-mono ${statusColorClass(t.request_status)}`}
                    >
                      {t.request_status}
                    </span>
                    <span className="font-mono text-xs text-slate-400 w-16 text-right">
                      {formatDuration(t.duration_ms)}
                    </span>
                    <span className="text-[11px] text-slate-500 w-14 text-right">
                      {formatRelativeTime(t.started_at)}
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
