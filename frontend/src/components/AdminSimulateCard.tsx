import { useState } from 'react';
import { Play, Shield } from 'lucide-react';
import { ApiError, api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatBallBadge, formatOverLabel } from '../lib/cricket';
import type { MatchSummaryResponse } from '../types/api';

export function AdminSimulateCard({
  matchId,
  onSimulated,
}: {
  matchId: string;
  onSimulated: (nextMatch: MatchSummaryResponse) => void;
}) {
  const { isAdmin } = useAuth();
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Only render admin controls when server-verified role is 'admin'.
  if (!isAdmin) return null;

  const handleSimulate = async () => {
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await api.simulateNextBall(matchId);
      onSimulated(res.match);
      setStatusMsg(
        `Bowled seq #${res.ball.seq} (${formatOverLabel(res.ball)}: ${formatBallBadge(res.ball)}).`,
      );
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : 'Simulation request failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label="Admin simulation controls"
      className="card-surface border-amber-500/40 bg-amber-950/15 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-amber-400" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-bold text-amber-200">Admin Controls</h2>
            <p className="text-xs text-slate-400">
              Manually trigger the next persisted delivery on this match.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={handleSimulate}
          disabled={busy}
          className="inline-flex items-center gap-2 rounded-xl bg-amber-500 px-4 py-2 text-sm font-bold text-pitch-950 hover:bg-amber-400 disabled:opacity-50"
        >
          <Play className="h-4 w-4" aria-hidden="true" />
          {busy ? 'Simulating...' : 'Bowl Next Ball'}
        </button>
      </div>
      {statusMsg && (
        <p role="status" className="mt-2.5 text-xs font-medium text-emerald-300">
          {statusMsg}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-2.5 text-xs font-medium text-red-300">
          {error}
        </p>
      )}
    </section>
  );
}
