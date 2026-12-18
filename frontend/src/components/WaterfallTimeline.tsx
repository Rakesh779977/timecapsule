import { useMemo } from 'react';
import { AlertCircle, ArrowRight, Globe, Layers, Server } from 'lucide-react';
import type { SpanRecord } from '../types/api';
import { formatDuration } from '../utils/format';

interface WaterfallTimelineProps {
  spans: SpanRecord[];
  traceStartedAt: string;
  traceDurationMs: number;
  selectedSpanId: string | null;
  onSelectSpan: (span: SpanRecord) => void;
}

interface TreeSpan {
  span: SpanRecord;
  depth: number;
  offsetPct: number;
  widthPct: number;
}

function kindBadge(kind: string) {
  if (kind === 'server') {
    return (
      <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono uppercase bg-cyan-500/10 text-cyan-300 border border-cyan-500/25">
        <Server className="h-2.5 w-2.5" /> server
      </span>
    );
  }
  if (kind === 'client') {
    return (
      <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono uppercase bg-indigo-500/10 text-indigo-300 border border-indigo-500/25">
        <Globe className="h-2.5 w-2.5" /> http
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono uppercase bg-slate-500/15 text-slate-300 border border-slate-500/25">
      <Layers className="h-2.5 w-2.5" /> span
    </span>
  );
}

export function WaterfallTimeline({
  spans,
  traceStartedAt,
  traceDurationMs,
  selectedSpanId,
  onSelectSpan,
}: WaterfallTimelineProps) {
  const rows = useMemo<TreeSpan[]>(() => {
    if (!spans.length) return [];

    const traceStartMs = new Date(traceStartedAt).getTime();
    const totalMs = Math.max(traceDurationMs, 0.1);

    const childrenByParent = new Map<string | null, SpanRecord[]>();
    const spanIds = new Set(spans.map((s) => s.span_id));

    for (const s of spans) {
      const parentKey = s.parent_span_id && spanIds.has(s.parent_span_id) ? s.parent_span_id : null;
      const list = childrenByParent.get(parentKey) || [];
      list.push(s);
      childrenByParent.set(parentKey, list);
    }

    for (const list of childrenByParent.values()) {
      list.sort(
        (a, b) => new Date(a.started_at).getTime() - new Date(b.started_at).getTime(),
      );
    }

    const ordered: TreeSpan[] = [];
    const visited = new Set<string>();

    const walk = (parentId: string | null, depth: number) => {
      const kids = childrenByParent.get(parentId) || [];
      for (const span of kids) {
        if (visited.has(span.span_id)) continue;
        visited.add(span.span_id);
        const startOffset = Math.max(0, new Date(span.started_at).getTime() - traceStartMs);
        const offsetPct = Math.min(98, (startOffset / totalMs) * 100);
        const rawWidth = (Math.max(span.duration_ms, 0.05) / totalMs) * 100;
        const widthPct = Math.max(1.5, Math.min(100 - offsetPct, rawWidth));
        ordered.push({ span, depth, offsetPct, widthPct });
        walk(span.span_id, depth + 1);
      }
    };

    walk(null, 0);
    // Append any orphans if parent wasn't root
    for (const span of spans) {
      if (!visited.has(span.span_id)) {
        const startOffset = Math.max(0, new Date(span.started_at).getTime() - traceStartMs);
        const offsetPct = Math.min(98, (startOffset / totalMs) * 100);
        const rawWidth = (Math.max(span.duration_ms, 0.05) / totalMs) * 100;
        const widthPct = Math.max(1.5, Math.min(100 - offsetPct, rawWidth));
        ordered.push({ span, depth: 0, offsetPct, widthPct });
      }
    }
    return ordered;
  }, [spans, traceStartedAt, traceDurationMs]);

  return (
    <div className="rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
      <div className="grid grid-cols-12 border-b border-[#242b3a] bg-[#141925] px-4 py-2.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">
        <div className="col-span-6">Operation & Hierarchy</div>
        <div className="col-span-4 flex justify-between px-2">
          <span>0ms</span>
          <span>{formatDuration(traceDurationMs / 2)}</span>
          <span>{formatDuration(traceDurationMs)}</span>
        </div>
        <div className="col-span-2 text-right">Duration</div>
      </div>

      <div className="divide-y divide-[#1b2130]">
        {rows.map(({ span, depth, offsetPct, widthPct }) => {
          const isError = span.status === 'error';
          const isSelected = span.span_id === selectedSpanId;
          const barColor = isError
            ? 'bg-rose-500/80 border border-rose-400/60'
            : span.kind === 'client'
              ? 'bg-indigo-500/80 border border-indigo-400/60'
              : span.kind === 'internal'
                ? 'bg-amber-500/75 border border-amber-400/50'
                : 'bg-cyan-500/80 border border-cyan-400/60';

          return (
            <button
              key={span.id}
              type="button"
              onClick={() => onSelectSpan(span)}
              className={`w-full grid grid-cols-12 items-center px-4 py-2.5 text-left transition ${
                isSelected
                  ? 'bg-cyan-500/10 ring-1 ring-inset ring-cyan-500/40'
                  : isError
                    ? 'bg-rose-950/15 hover:bg-rose-950/25'
                    : 'hover:bg-[#161c28]'
              }`}
            >
              <div className="col-span-6 flex items-center gap-2 min-w-0 pr-3">
                <div
                  className="flex items-center gap-1.5 min-w-0"
                  style={{ paddingLeft: `${depth * 18}px` }}
                >
                  {depth > 0 && <ArrowRight className="h-3 w-3 text-slate-600 shrink-0" />}
                  {kindBadge(span.kind)}
                  <span
                    className={`truncate font-mono text-xs ${
                      isError ? 'text-rose-300 font-medium' : 'text-slate-200'
                    }`}
                  >
                    {span.name}
                  </span>
                  {isError && <AlertCircle className="h-3.5 w-3.5 text-rose-400 shrink-0" />}
                </div>
              </div>

              <div className="col-span-4 px-2">
                <div className="relative h-5 w-full rounded bg-[#0a0d13] border border-[#1e2433]">
                  <div
                    className={`absolute top-1 bottom-1 rounded-sm transition-all ${barColor}`}
                    style={{ left: `${offsetPct}%`, width: `${widthPct}%` }}
                  />
                </div>
              </div>

              <div className="col-span-2 text-right font-mono text-xs text-slate-300">
                {formatDuration(span.duration_ms)}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
