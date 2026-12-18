import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Cpu,
  GitCompare,
  History,
  Lock,
  Play,
  ShieldCheck,
  Terminal,
  Zap,
} from 'lucide-react';

const SDK_SNIPPET = `import httpx
from fastapi import FastAPI
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport

app = FastAPI()

capsule = TimeCapsule(
    service_name="checkout-service",
    api_url="http://localhost:8000",
    api_key="tc_live_...",
    capture_request_body=True,
    capture_response_body=True,
)
capsule.instrument(app)

http_client = httpx.AsyncClient(
    transport=TimeCapsuleTransport(base_transport=httpx.AsyncHTTPTransport())
)`;

export function LandingPage() {
  return (
    <div className="min-h-screen bg-[#090b10] text-slate-100">
      {/* Header */}
      <header className="border-b border-[#1b2130] bg-[#090b10]/90 backdrop-blur sticky top-0 z-30">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-lg bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-400">
              <History className="h-4 w-4" />
            </div>
            <span className="font-semibold tracking-tight text-lg">TimeCapsule</span>
          </div>
          <nav className="flex items-center gap-6 text-sm">
            <a href="#architecture" className="text-slate-400 hover:text-slate-100 transition">
              Architecture
            </a>
            <a href="#sdk" className="text-slate-400 hover:text-slate-100 transition">
              Python SDK
            </a>
            <a
              href="https://github.com/RakeshChoudhary77/timecapsule"
              target="_blank"
              rel="noreferrer"
              className="text-slate-400 hover:text-slate-100 transition"
            >
              GitHub
            </a>
            <Link
              to="/app"
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-sm font-medium text-slate-950 hover:bg-cyan-400 transition"
            >
              <span>Open Console</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </nav>
        </div>
      </header>

      {/* Hero */}
      <section className="max-w-6xl mx-auto px-6 pt-20 pb-16">
        <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-mono text-cyan-300 mb-6">
          <span>v0.1.0</span>
          <span className="text-slate-500">•</span>
          <span>FastAPI + HTTPX Execution Replay</span>
        </div>

        <h1 className="text-4xl sm:text-6xl font-bold tracking-tight text-slate-50 max-w-3xl leading-[1.08]">
          Replay the bug,{' '}
          <span className="text-transparent bg-clip-text bg-gradient-to-r from-cyan-400 to-sky-300">
            not the guess.
          </span>
        </h1>

        <p className="mt-6 text-lg text-slate-400 max-w-2xl leading-relaxed">
          TimeCapsule records sanitized inbound requests and outgoing HTTPX dependency responses
          from Python FastAPI applications, then replays them deterministically inside isolated
          ASGI workers with controllable fault injection and structural JSON diffing.
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-4">
          <Link
            to="/app"
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 transition"
          >
            <Play className="h-4 w-4" />
            <span>Launch Replay Console</span>
          </Link>
          <a
            href="#sdk"
            className="inline-flex items-center gap-2 rounded-lg border border-[#242b3a] bg-[#11151e] px-5 py-2.5 text-sm font-medium text-slate-200 hover:border-slate-600 transition"
          >
            <Terminal className="h-4 w-4 text-cyan-400" />
            <span>SDK Integration</span>
          </a>
        </div>

        {/* Interactive Console Preview Card */}
        <div className="mt-14 rounded-xl border border-[#242b3a] bg-[#0e121a] shadow-2xl overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#1e2433] bg-[#121722] px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs font-mono text-slate-400">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-500/70" />
              <span className="h-2.5 w-2.5 rounded-full bg-amber-500/70" />
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500/70" />
              <span className="ml-2">POST /orders/checkout — Waterfall & Replay Diff</span>
            </div>
            <span className="text-[11px] font-mono text-emerald-400">Network Isolated</span>
          </div>
          <div className="grid md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-[#1e2433]">
            <div className="p-5 space-y-3">
              <p className="text-xs font-mono uppercase tracking-wider text-slate-400">
                Recorded Span Waterfall
              </p>
              <div className="space-y-2 text-xs font-mono">
                <div className="rounded border border-[#1f2636] bg-[#121722] px-3 py-2 flex justify-between">
                  <span className="text-cyan-300">SERVER POST /orders/checkout</span>
                  <span className="text-slate-400">42.8ms</span>
                </div>
                <div className="ml-4 rounded border border-[#1f2636] bg-[#121722] px-3 py-2 flex justify-between">
                  <span className="text-indigo-300">HTTP POST inventory.internal/check</span>
                  <span className="text-emerald-400">200 • 12.1ms</span>
                </div>
                <div className="ml-4 rounded border border-rose-500/35 bg-rose-950/20 px-3 py-2 flex justify-between">
                  <span className="text-rose-300">HTTP POST pricing.internal/calculate</span>
                  <span className="text-rose-400">503 • 24.4ms</span>
                </div>
              </div>
            </div>
            <div className="p-5 space-y-3">
              <p className="text-xs font-mono uppercase tracking-wider text-slate-400">
                Replay Divergence Inspection
              </p>
              <div className="rounded border border-[#1f2636] bg-[#0a0d13] p-3 font-mono text-xs space-y-1.5">
                <div className="flex items-center justify-between text-slate-400 pb-1 border-b border-[#1b2130]">
                  <span>$.http.status_code</span>
                  <span>
                    <span className="text-emerald-400">200</span> →{' '}
                    <span className="text-rose-400">503</span>
                  </span>
                </div>
                <div className="flex items-center justify-between text-slate-400">
                  <span>$.status</span>
                  <span>
                    <span className="text-emerald-400">&quot;success&quot;</span> →{' '}
                    <span className="text-rose-400">&quot;failed&quot;</span>
                  </span>
                </div>
                <div className="flex items-center justify-between text-slate-400">
                  <span>$.total</span>
                  <span>
                    <span className="text-emerald-400">1200</span> →{' '}
                    <span className="text-rose-400">0</span>
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities */}
      <section id="architecture" className="border-t border-[#1b2130] bg-[#0c0f16] py-16">
        <div className="max-w-6xl mx-auto px-6">
          <h2 className="text-2xl font-semibold text-slate-100">
            Engineered for Honest Deterministic Replay
          </h2>
          <p className="mt-2 text-sm text-slate-400 max-w-2xl">
            Built with strict network isolation, bounded asynchronous exporting, and PostgreSQL
            durable worker queues (`FOR UPDATE SKIP LOCKED`).
          </p>

          <div className="mt-10 grid md:grid-cols-3 gap-5">
            {[
              {
                icon: Activity,
                title: 'Parent-Child Trace Waterfall',
                desc: 'ContextVar propagation tracks inbound FastAPI spans, internal spans, and HTTPX client calls with exact millisecond offsets.',
              },
              {
                icon: GitCompare,
                title: 'FIFO Fixture Replay Engine',
                desc: 'Matches method, normalized URL, and canonical body hash deterministically—never touching external networks during replay.',
              },
              {
                icon: Zap,
                title: '7 Deterministic Fault Profiles',
                desc: 'Inject HTTP 500, timeouts, connection errors, latency spikes, custom statuses, or targeted single-dependency failures.',
              },
              {
                icon: ShieldCheck,
                title: 'Default-On Secret Redaction',
                desc: 'Strips Authorization, Cookies, API keys, passwords, and configurable JSON paths in both the SDK and ingestion API.',
              },
              {
                icon: Cpu,
                title: 'Isolated Replay Workers',
                desc: 'Independent workers claim jobs via transactional locking with heartbeats, lease expiry recovery, and retry limits.',
              },
              {
                icon: Lock,
                title: 'Scoped Security Controls',
                desc: 'SHA-256 hashed ingestion keys, HttpOnly session cookies, CSRF validation, rate limiting, and explicit payload caps.',
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="rounded-xl border border-[#1f2636] bg-[#11151e] p-5"
                >
                  <Icon className="h-5 w-5 text-cyan-400 mb-3" />
                  <h3 className="text-sm font-semibold text-slate-100">{item.title}</h3>
                  <p className="mt-1.5 text-xs text-slate-400 leading-relaxed">{item.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* SDK Snippet */}
      <section id="sdk" className="max-w-6xl mx-auto px-6 py-16">
        <div className="grid lg:grid-cols-12 gap-8 items-start">
          <div className="lg:col-span-5 space-y-4">
            <h2 className="text-2xl font-semibold text-slate-100">
              Instrument FastAPI & HTTPX in 10 lines
            </h2>
            <p className="text-sm text-slate-400 leading-relaxed">
              The <code className="text-cyan-300">timecapsule-sdk</code> package wraps ASGI
              requests and HTTPX transports using a bounded background queue so exporting never
              blocks production traffic.
            </p>
            <ul className="space-y-2 text-xs text-slate-300">
              {[
                'W3C traceparent propagation across services',
                'Opt-in request & response body capture with byte limits',
                'Automatic binary & streaming payload skipping',
                'Graceful shutdown flush & retry backoff',
              ].map((pt) => (
                <li key={pt} className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                  <span>{pt}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="lg:col-span-7 rounded-xl border border-[#242b3a] bg-[#0d1017] overflow-hidden">
            <div className="border-b border-[#1e2433] bg-[#121722] px-4 py-2 text-xs font-mono text-slate-400">
              app.py
            </div>
            <pre className="p-4 text-xs font-mono text-slate-200 overflow-x-auto leading-relaxed">
              {SDK_SNIPPET}
            </pre>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-[#1b2130] py-8 text-center text-xs text-slate-500">
        TimeCapsule — MIT Licensed Developer Observability & Replay Platform
      </footer>
    </div>
  );
}
