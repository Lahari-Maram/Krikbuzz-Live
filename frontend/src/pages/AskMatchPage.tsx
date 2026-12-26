import { AskMatchPanel } from '../components/AskMatchPanel';
import { ConnectionBadge } from '../components/ConnectionBadge';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import { useMatchStream } from '../hooks/useMatchStream';

export function AskMatchPage() {
  const { match, connectionState, lastSeq, loading, error, retry } = useMatchStream(
    ENV.defaultMatchId,
  );

  if (loading) return <LoadingPanel label="Loading match context..." />;
  if (error || !match) {
    return <ErrorPanel title="Ask the Match unavailable" message={error || 'No match found.'} onRetry={retry} />;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Ask the Match</h1>
          <p className="text-sm text-slate-400">
            Grounded strictly in persisted match data · {match.batting_team} {match.total_runs}/
            {match.total_wickets} ({match.overs} ov)
          </p>
        </div>
        <ConnectionBadge state={connectionState} lastSeq={lastSeq} />
      </div>

      <AskMatchPanel matchId={match.id} />
    </div>
  );
}
