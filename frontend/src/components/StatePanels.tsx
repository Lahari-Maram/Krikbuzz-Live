import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react';

export function LoadingPanel({ label = 'Loading live match data...' }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="card-surface flex flex-col items-center justify-center gap-3 px-6 py-12 text-slate-300"
    >
      <Loader2 className="h-7 w-7 animate-spin text-emerald-400" aria-hidden="true" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function ErrorPanel({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="card-surface flex flex-col items-center justify-center gap-3 border-red-500/40 bg-red-950/20 px-6 py-10 text-center"
    >
      <AlertTriangle className="h-7 w-7 text-red-400" aria-hidden="true" />
      <h2 className="text-base font-semibold text-red-200">{title}</h2>
      <p className="max-w-md text-sm text-slate-300">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-1 inline-flex items-center gap-2 rounded-lg bg-pitch-800 px-4 py-2 text-sm font-medium text-slate-100 hover:bg-pitch-700"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyPanel({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-pitch-700 bg-pitch-950/40 px-4 py-8 text-center">
      <Inbox className="h-6 w-6 text-slate-500" aria-hidden="true" />
      <p className="text-sm font-semibold text-slate-200">{title}</p>
      <p className="max-w-sm text-xs text-slate-400">{description}</p>
    </div>
  );
}
