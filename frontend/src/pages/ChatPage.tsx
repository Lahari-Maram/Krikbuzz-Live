import { ChatPanel } from '../components/ChatPanel';
import { ConnectionBadge } from '../components/ConnectionBadge';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import { useMatchStream } from '../hooks/useMatchStream';

export function ChatPage() {
  const {
    match,
    chatMessages,
    connectionState,
    lastSeq,
    loading,
    error,
    addApprovedChatMessage,
    retry,
  } = useMatchStream(ENV.defaultMatchId);

  if (loading) return <LoadingPanel label="Connecting to fan chat..." />;
  if (error || !match) {
    return <ErrorPanel title="Chat unavailable" message={error || 'No match found.'} onRetry={retry} />;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Live Fan Chat</h1>
          <p className="text-sm text-slate-400">
            {match.title} · {match.batting_team} {match.total_runs}/{match.total_wickets} ({match.overs} ov)
          </p>
        </div>
        <ConnectionBadge state={connectionState} lastSeq={lastSeq} />
      </div>

      <ChatPanel
        matchId={match.id}
        messages={chatMessages}
        onMessageApproved={addApprovedChatMessage}
        tall
      />
    </div>
  );
}
