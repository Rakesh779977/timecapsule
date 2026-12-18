import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Activity, Server } from 'lucide-react';
import { api } from '../services/apiClient';
import { formatDuration, formatRelativeTime } from '../utils/format';

export function ServicesPage() {
  const { data: services, isLoading, isError, error } = useQuery({
    queryKey: ['services'],
    queryFn: () => api.listServices(),
  });

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-8 w-44 rounded bg-[#171c28]" />
        <div className="grid md:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-36 rounded-xl bg-[#11151e] border border-[#1e2433]" />
          ))}
        </div>
      </div>
    );
  }

  if (isError) {
    return (
      <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-6 text-xs text-rose-300">
        Failed to load services: {error instanceof Error ? error.message : 'Unknown error'}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Instrumented Services</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Registered FastAPI applications reporting traces via timecapsule-sdk.
        </p>
      </div>

      {!services || services.length === 0 ? (
        <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-12 text-center">
          <Server className="h-8 w-8 text-slate-600 mx-auto mb-3" />
          <p className="text-sm text-slate-300 font-medium">No services registered yet</p>
          <p className="text-xs text-slate-500 mt-1">
            Configure an API key in Settings or generate a demo trace to register checkout-service.
          </p>
        </div>
      ) : (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          {services.map((svc) => {
            const errRate = svc.trace_count > 0 ? svc.error_count / svc.trace_count : 0;
            const health =
              errRate >= 0.4 ? 'failing' : errRate >= 0.1 ? 'degraded' : 'healthy';

            return (
              <div
                key={svc.id}
                className="rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-semibold text-slate-100">{svc.name}</h2>
                    <p className="text-xs font-mono text-slate-400 mt-0.5">
                      env: {svc.environment} • sdk v{svc.sdk_version}
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-mono uppercase border ${
                      health === 'healthy'
                        ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
                        : health === 'degraded'
                          ? 'text-amber-400 bg-amber-500/10 border-amber-500/30'
                          : 'text-rose-400 bg-rose-500/10 border-rose-500/30'
                    }`}
                  >
                    {health}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 rounded-lg border border-[#1f2636] bg-[#0b0e14] p-3 text-center">
                  <div>
                    <p className="text-[10px] text-slate-500 uppercase">Traces</p>
                    <p className="font-mono text-sm text-slate-100 mt-0.5">{svc.trace_count}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-slate-500 uppercase">Errors</p>
                    <p className="font-mono text-sm text-rose-400 mt-0.5">{svc.error_count}</p>
                  </div>
                  <div>
                    <p className="text-[10px] text-slate-500 uppercase">Avg Latency</p>
                    <p className="font-mono text-sm text-cyan-300 mt-0.5">
                      {formatDuration(svc.avg_duration_ms)}
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Last seen {formatRelativeTime(svc.last_seen_at)}</span>
                  <Link
                    to="/app/traces"
                    className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300"
                  >
                    <Activity className="h-3.5 w-3.5" />
                    <span>View traces</span>
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
