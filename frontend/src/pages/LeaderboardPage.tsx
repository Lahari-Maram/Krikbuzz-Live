import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { ApiError, api } from '../api/client';
import { LeaderboardTable } from '../components/LeaderboardTable';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import type { LeaderboardEntry } from '../types/api';

type Scope = 'global' | 'match';

export function LeaderboardPage() {
  const [scope, setScope] = useState<Scope>('global');
  const [entries, setEntries] = useState<LeaderboardEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res =
        scope === 'global'
          ? await api.getGlobalLeaderboard(100)
          : await api.getMatchLeaderboard(ENV.defaultMatchId, 100);
      setEntries(res.leaderboard);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : 'Unable to load leaderboard.');
    } finally {
      setLoading(false);
    }
  }, [scope]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Leaderboard</h1>
          <p className="text-sm text-slate-400">
            Ranked strictly from settled over predictions (Exact: 10 pts · Adjacent: 3 pts).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-pitch-700 bg-pitch-900 p-1">
            {(['global', 'match'] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setScope(mode)}
                aria-pressed={scope === mode}
                className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  scope === mode
                    ? 'bg-emerald-500 text-pitch-950'
                    : 'text-slate-300 hover:text-white'
                }`}
              >
                {mode === 'global' ? 'Global' : `Match: ${ENV.defaultMatchId}`}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-pitch-700 bg-pitch-900 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-pitch-800"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {loading ? (
        <LoadingPanel label="Loading leaderboard..." />
      ) : error ? (
        <ErrorPanel title="Unable to load leaderboard" message={error} onRetry={() => void load()} />
      ) : (
        <LeaderboardTable
          entries={entries}
          title={scope === 'global' ? 'Global Standings' : `${ENV.defaultMatchId} Standings`}
        />
      )}
    </div>
  );
}
