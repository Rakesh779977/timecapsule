import { CopyButton } from './CopyButton';
import { safeJsonStringify } from '../utils/format';

interface JsonViewerProps {
  title?: string;
  data: unknown;
  maxHeightClass?: string;
}

export function JsonViewer({ title, data, maxHeightClass = 'max-h-72' }: JsonViewerProps) {
  const formatted = safeJsonStringify(data);

  return (
    <div className="rounded-lg border border-[#242b3a] bg-[#0b0e14] overflow-hidden">
      {title && (
        <div className="flex items-center justify-between border-b border-[#242b3a] bg-[#11151e] px-3 py-2">
          <span className="text-xs font-medium text-slate-300">{title}</span>
          <CopyButton value={formatted} label="Copy" />
        </div>
      )}
      <pre
        className={`overflow-auto p-3 text-xs font-mono leading-relaxed text-slate-200 ${maxHeightClass}`}
      >
        {formatted}
      </pre>
    </div>
  );
}
