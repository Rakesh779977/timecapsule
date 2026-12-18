import { useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Play,
  Server,
  Settings,
  Sparkles,
  Terminal,
} from 'lucide-react';
import { api } from '../services/apiClient';
import { useAuth } from '../hooks/useAuth';
import { useToast } from '../hooks/useToast';

const DEMO_SCENARIOS = [
  { id: 'healthy', label: 'Healthy Checkout', desc: 'Inventory + Pricing succeed (HTTP 200)' },
  {
    id: 'inventory_503',
    label: 'Inventory 503 Failure',
    desc: '2 retries fail with 503 — ideal for replay debugging',
  },
  { id: 'pricing_timeout', label: 'Pricing Timeout', desc: 'Upstream read timeout (HTTP 504)' },
  { id: 'slow_dependency', label: 'Slow Pricing Span', desc: '180ms latency spike in waterfall' },
  { id: 'retry_recovered', label: 'Retry Recovered', desc: '503 then 200 (FIFO duplicate calls)' },
  {
    id: 'unexpected_response',
    label: 'Unexpected Schema',
    desc: 'Malformed pricing response (HTTP 502)',
  },
];

export function AppLayout() {
  const { session, logout } = useAuth();
  const { pushToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [demoModalOpen, setDemoModalOpen] = useState(false);

  const { data: health } = useQuery({
    queryKey: ['api-health'],
    queryFn: api.health,
    refetchInterval: 30_000,
  });

  const triggerDemo = useMutation({
    mutationFn: (scenario: string) => api.triggerDemoScenario(scenario),
    onSuccess: (res) => {
      pushToast({
        type: res.status_code >= 500 ? 'info' : 'success',
        title: `Demo scenario '${res.scenario}' captured`,
        message: `HTTP ${res.status_code} recorded with trace ID ${res.trace_id || ''}`,
      });
      setDemoModalOpen(false);
      void queryClient.invalidateQueries({ queryKey: ['dashboard-metrics'] });
      void queryClient.invalidateQueries({ queryKey: ['traces'] });
      void queryClient.invalidateQueries({ queryKey: ['services'] });
      if (res.trace_record_id) {
        navigate(`/app/traces/${res.trace_record_id}`);
      }
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Failed to trigger demo', message: err.message });
    },
  });

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const navItems = [
    { to: '/app', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/app/traces', label: 'Traces', icon: Activity },
    { to: '/app/replays', label: 'Replay Workspace', icon: GitCompare },
    { to: '/app/services', label: 'Services', icon: Server },
    { to: '/app/settings', label: 'Settings', icon: Settings },
  ];

  return (
    <div className="min-h-screen bg-[#090b10] text-slate-100 flex">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 border-r border-[#1e2433] bg-[#0c0f16] flex flex-col">
        <div className="px-5 py-4 border-b border-[#1e2433] flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2.5 group">
            <div className="h-8 w-8 rounded-lg bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-400">
              <History className="h-4 w-4" />
            </div>
            <div>
              <span className="font-semibold tracking-tight text-slate-100 block leading-none">
                TimeCapsule
              </span>
              <span className="text-[10px] font-mono text-slate-500">v0.1.0</span>
            </div>
          </Link>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? 'bg-cyan-500/10 text-cyan-300 border border-cyan-500/25'
                      : 'text-slate-400 hover:bg-[#141925] hover:text-slate-200 border border-transparent'
                  }`
                }
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t border-[#1e2433] space-y-2.5">
          <button
            type="button"
            onClick={() => setDemoModalOpen(true)}
            className="w-full flex items-center justify-center gap-2 rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-3 py-2 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 transition"
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>Generate Demo Trace</span>
          </button>

          <div className="flex items-center justify-between px-2 py-1 text-[11px] text-slate-500">
            <span className="flex items-center gap-1.5">
              <span
                className={`h-2 w-2 rounded-full ${
                  health?.status === 'ok' ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
              />
              API {health?.status === 'ok' ? 'Connected' : 'Checking'}
            </span>
            <span className="font-mono">{health?.env || 'dev'}</span>
          </div>

          <div className="flex items-center justify-between rounded-lg bg-[#121621] px-3 py-2 border border-[#1e2433]">
            <div className="min-w-0">
              <p className="text-xs font-medium text-slate-200 truncate">
                {session?.email || 'Admin'}
              </p>
              <p className="text-[10px] text-slate-500">Administrator</p>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              title="Sign out"
              className="text-slate-400 hover:text-rose-400 transition p-1"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 overflow-y-auto">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <Outlet />
        </div>
      </main>

      {/* Demo Scenario Launcher Modal */}
      {demoModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="w-full max-w-lg rounded-xl border border-[#242b3a] bg-[#11151e] shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#242b3a] px-5 py-4">
              <div className="flex items-center gap-2">
                <Terminal className="h-4 w-4 text-cyan-400" />
                <h2 className="text-sm font-semibold text-slate-100">
                  Checkout Service — Demo Trace Generator
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setDemoModalOpen(false)}
                className="text-xs text-slate-400 hover:text-slate-200"
              >
                Close
              </button>
            </div>
            <div className="p-5 space-y-2.5">
              <p className="text-xs text-slate-400 mb-3">
                Executes an authentic FastAPI request instrumented by{' '}
                <code className="text-cyan-300">timecapsule-sdk</code> and exports the captured
                spans to the backend.
              </p>
              {DEMO_SCENARIOS.map((sc) => (
                <button
                  key={sc.id}
                  type="button"
                  disabled={triggerDemo.isPending}
                  onClick={() => triggerDemo.mutate(sc.id)}
                  className="w-full flex items-center justify-between rounded-lg border border-[#242b3a] bg-[#0b0e14] px-4 py-3 text-left hover:border-cyan-500/40 hover:bg-[#141a26] transition disabled:opacity-50"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-100">{sc.label}</p>
                    <p className="text-xs text-slate-400 mt-0.5">{sc.desc}</p>
                  </div>
                  <Play className="h-4 w-4 text-cyan-400 shrink-0" />
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
