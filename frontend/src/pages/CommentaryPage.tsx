import { BallTimeline } from '../components/BallTimeline';
import { ScoreboardCard } from '../components/ScoreboardCard';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import { useMatchStream } from '../hooks/useMatchStream';

export function CommentaryPage() {
  const { match, balls, commentaryBySeq, connectionState, lastSeq, loading, error, retry } =
    useMatchStream(ENV.defaultMatchId);

  if (loading) return <LoadingPanel label="Loading ball-by-ball commentary..." />;
  if (error || !match) {
    return <ErrorPanel title="Commentary unavailable" message={error || 'No match found.'} onRetry={retry} />;
  }

  return (
    <div className="space-y-5">
      <ScoreboardCard
        match={match}
        balls={balls}
        connectionState={connectionState}
        lastSeq={lastSeq}
      />
      <BallTimeline
        balls={balls}
        commentaryBySeq={commentaryBySeq}
        title="Full Ball-by-Ball Commentary"
      />
    </div>
  );
}
