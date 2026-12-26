import { LeaderboardTable } from '../components/LeaderboardTable';
import { PredictionPanel } from '../components/PredictionPanel';
import { ConnectionBadge } from '../components/ConnectionBadge';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import { useMatchStream } from '../hooks/useMatchStream';

export function PredictionsPage() {
  const {
    match,
    balls,
    leaderboard,
    connectionState,
    lastSeq,
    loading,
    error,
    refreshLeaderboard,
    retry,
  } = useMatchStream(ENV.defaultMatchId);

  if (loading) return <LoadingPanel label="Loading predictions..." />;
  if (error || !match) {
    return <ErrorPanel title="Predictions unavailable" message={error || 'No match found.'} onRetry={retry} />;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Over Predictions</h1>
          <p className="text-sm text-slate-400">
            {match.title} · {match.batting_team} {match.total_runs}/{match.total_wickets} ({match.overs} ov)
          </p>
        </div>
        <ConnectionBadge state={connectionState} lastSeq={lastSeq} />
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <PredictionPanel
            match={match}
            balls={balls}
            leaderboard={leaderboard}
            onPredictionSubmitted={refreshLeaderboard}
          />
        </div>
        <div className="lg:col-span-7">
          <LeaderboardTable entries={leaderboard} title="Match Leaderboard" />
        </div>
      </div>
    </div>
  );
}
