export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms)) return '0ms';
  if (ms < 1) return `${ms.toFixed(2)}ms`;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatRelativeTime(iso: string): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}

export function statusColorClass(statusCode: number): string {
  if (statusCode >= 500) return 'text-rose-400 bg-rose-500/10 border-rose-500/30';
  if (statusCode >= 400) return 'text-amber-400 bg-amber-500/10 border-amber-500/30';
  return 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30';
}

export function methodColorClass(method: string): string {
  switch (method.toUpperCase()) {
    case 'GET':
      return 'text-sky-300 bg-sky-500/10 border-sky-500/25';
    case 'POST':
      return 'text-cyan-300 bg-cyan-500/10 border-cyan-500/25';
    case 'PUT':
    case 'PATCH':
      return 'text-amber-300 bg-amber-500/10 border-amber-500/25';
    case 'DELETE':
      return 'text-rose-300 bg-rose-500/10 border-rose-500/25';
    default:
      return 'text-slate-300 bg-slate-500/10 border-slate-500/25';
  }
}

export function safeJsonStringify(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
