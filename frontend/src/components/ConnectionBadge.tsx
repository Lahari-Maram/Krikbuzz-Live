import { Radio, RefreshCw, WifiOff } from 'lucide-react';
import type { ConnectionState } from '../types/api';

const STATE_CONFIG: Record<
  ConnectionState,
  { label: string; className: string; dotClass: string }
> = {
  live: {
    label: 'Live',
    className: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    dotClass: 'bg-emerald-400 animate-pulse',
  },
  connecting: {
    label: 'Connecting',
    className: 'border-sky-500/40 bg-sky-500/15 text-sky-300',
    dotClass: 'bg-sky-400',
  },
  reconnecting: {
    label: 'Reconnecting',
    className: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    dotClass: 'bg-amber-400',
  },
  offline: {
    label: 'Offline',
    className: 'border-red-500/40 bg-red-500/15 text-red-300',
    dotClass: 'bg-red-400',
  },
};

export function ConnectionBadge({
  state,
  lastSeq,
}: {
  state: ConnectionState;
  lastSeq?: number;
}) {
  const cfg = STATE_CONFIG[state];

  return (
    <div
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold tracking-wide ${cfg.className}`}
    >
      {state === 'live' && <Radio className="h-3.5 w-3.5" aria-hidden="true" />}
      {(state === 'connecting' || state === 'reconnecting') && (
        <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      )}
      {state === 'offline' && <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />}
      <span>{cfg.label}</span>
      {typeof lastSeq === 'number' && lastSeq > 0 && (
        <span className="tabular-nums opacity-75">#{lastSeq}</span>
      )}
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dotClass}`} aria-hidden="true" />
    </div>
  );
}
