import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Search } from 'lucide-react';
import { api } from '../services/apiClient';
import { CopyButton } from '../components/CopyButton';
import {
  formatDuration,
  formatTimestamp,
  methodColorClass,
  statusColorClass,
} from '../utils/format';

export function TracesPage() {
  const [search, setSearch] = useState('');
  const [serviceId, setServiceId] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);

  const { data: services } = useQuery({
    queryKey: ['services'],
    queryFn: () => api.listServices(),
  });

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['traces', search, serviceId, statusFilter, dateFrom, dateTo, page],
    queryFn: () =>
      api.listTraces({
        search: search || undefined,
        service_id: serviceId || undefined,
        status: statusFilter || undefined,
        date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
        date_to: dateTo ? new Date(dateTo).toISOString() : undefined,
        page,
        page_size: 15,
      }),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Execution Traces</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Search captured FastAPI requests, filter failures, and inspect span waterfalls.
        </p>
      </div>

      {/* Filters */}
      <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-4 grid grid-cols-1 md:grid-cols-5 gap-3">
        <div className="md:col-span-2 relative">
          <Search className="h-3.5 w-3.5 text-slate-500 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search trace ID, path, or method..."
            className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] pl-8 pr-3 py-1.5 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by service"
          value={serviceId}
          onChange={(e) => {
            setServiceId(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          <option value="">All services</option>
          {services?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({s.environment})
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          <option value="">All statuses</option>
          <option value="ok">Healthy (ok)</option>
          <option value="error">Failed (error)</option>
        </select>

        <div className="flex gap-2">
          <input
            type="date"
            aria-label="From date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-2 py-1.5 text-xs text-slate-200"
          />
          <input
            type="date"
            aria-label="To date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-2 py-1.5 text-xs text-slate-200"
          />
        </div>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-[#242b3a] bg-[#11151e] overflow-hidden">
        {isLoading ? (
          <div className="p-8 space-y-3 animate-pulse">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-10 rounded bg-[#171c28]" />
            ))}
          </div>
        ) : isError ? (
          <div className="p-6 text-xs text-rose-300">
            Error loading traces: {error instanceof Error ? error.message : 'Unknown error'}
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-400">
            No traces matched your filters. Adjust filters or trigger a demo trace.
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#242b3a] bg-[#141925] text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Request</th>
                    <th className="px-4 py-3">Service</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Duration</th>
                    <th className="px-4 py-3">Spans</th>
                    <th className="px-4 py-3">Trace ID</th>
                    <th className="px-4 py-3">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1b2130]">
                  {data.items.map((item) => (
                    <tr key={item.id} className="hover:bg-[#161c28] transition">
                      <td className="px-4 py-3">
                        <Link
                          to={`/app/traces/${item.id}`}
                          className="flex items-center gap-2 group"
                        >
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-mono ${methodColorClass(item.request_method)}`}
                          >
                            {item.request_method}
                          </span>
                          <span className="font-mono text-slate-100 group-hover:text-cyan-300 transition">
                            {item.request_path}
                          </span>
                        </Link>
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {item.service_name}{' '}
                        <span className="text-[10px] font-mono text-slate-500">
                          ({item.environment})
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded border px-1.5 py-0.5 font-mono text-[11px] ${statusColorClass(item.request_status)}`}
                        >
                          {item.request_status}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-300">
                        {formatDuration(item.duration_ms)}
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-400">
                        {item.span_count} spans
                        {item.replay_count > 0 && (
                          <span className="ml-1.5 text-cyan-400">({item.replay_count}R)</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1.5">
                          <Link
                            to={`/app/traces/${item.id}`}
                            className="font-mono text-[11px] text-slate-400 hover:text-cyan-300"
                          >
                            {item.trace_id.slice(0, 14)}...
                          </Link>
                          <CopyButton value={item.trace_id} />
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-400 whitespace-nowrap">
                        {formatTimestamp(item.started_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="border-t border-[#242b3a] px-4 py-3 flex items-center justify-between text-xs text-slate-400">
              <span>
                Showing page {data.page} of {data.total_pages} ({data.total} total traces)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 rounded border border-[#242b3a] px-2.5 py-1 hover:bg-[#171c28] disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </button>
                <button
                  type="button"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                  className="inline-flex items-center gap-1 rounded border border-[#242b3a] px-2.5 py-1 hover:bg-[#171c28] disabled:opacity-40"
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
