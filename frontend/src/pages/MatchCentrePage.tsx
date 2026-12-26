import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { Bot, MessageSquare, Mic, Target, Trophy, WifiOff } from 'lucide-react';
import { AdminSimulateCard } from '../components/AdminSimulateCard';
import { AskMatchPanel } from '../components/AskMatchPanel';
import { BallTimeline } from '../components/BallTimeline';
import { ChatPanel } from '../components/ChatPanel';
import { LeaderboardTable } from '../components/LeaderboardTable';
import { PredictionPanel } from '../components/PredictionPanel';
import { ScoreboardCard } from '../components/ScoreboardCard';
import { ErrorPanel, LoadingPanel } from '../components/StatePanels';
import { ENV } from '../config/env';
import { useMatchStream } from '../hooks/useMatchStream';

type MobileTab = 'commentary' | 'predict' | 'chat' | 'ask';

export function MatchCentrePage() {
  const { id } = useParams<{ id: string }>();
  const matchId = id || ENV.defaultMatchId;
  const [mobileTab, setMobileTab] = useState<MobileTab>('commentary');

  const {
    match,
    balls,
    commentaryBySeq,
    chatMessages,
    leaderboard,
    connectionState,
    lastSeq,
    loading,
    error,
    refreshLeaderboard,
    applyMatchUpdate,
    addApprovedChatMessage,
    retry,
  } = useMatchStream(matchId);

  if (loading) {
    return <LoadingPanel label={`Loading live match "${matchId}"...`} />;
  }

  if (error || !match) {
    return (
      <ErrorPanel
        title="Unable to load live match"
        message={error || 'Match data is unavailable.'}
        onRetry={retry}
      />
    );
  }

  return (
    <div className="space-y-5">
      {(connectionState === 'reconnecting' || connectionState === 'offline') && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-2.5 rounded-xl border border-amber-500/40 bg-amber-950/30 px-4 py-2.5 text-xs font-medium text-amber-200"
        >
          <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {connectionState === 'reconnecting'
              ? `Connection interrupted. Reconnecting from sequence #${lastSeq} and replaying missed deliveries...`
              : 'Live stream is offline. Displayed data reflects the last verified backend snapshot.'}
          </span>
        </div>
      )}

      <ScoreboardCard
        match={match}
        balls={balls}
        connectionState={connectionState}
        lastSeq={lastSeq}
      />

      <AdminSimulateCard matchId={match.id} onSimulated={applyMatchUpdate} />

      {/* Mobile Tab Bar */}
      <div
        role="tablist"
        aria-label="Match centre sections"
        className="grid grid-cols-4 gap-1 rounded-xl border border-pitch-700 bg-pitch-900 p-1 lg:hidden"
      >
        {(
          [
            { id: 'commentary', label: 'Balls', icon: Mic },
            { id: 'predict', label: 'Predict', icon: Target },
            { id: 'chat', label: 'Chat', icon: MessageSquare },
            { id: 'ask', label: 'Ask AI', icon: Bot },
          ] as const
        ).map(({ id: tabId, label, icon: Icon }) => (
          <button
            key={tabId}
            type="button"
            role="tab"
            aria-selected={mobileTab === tabId}
            onClick={() => setMobileTab(tabId)}
            className={`inline-flex flex-col items-center justify-center gap-1 rounded-lg py-2 text-[11px] font-semibold transition ${
              mobileTab === tabId
                ? 'bg-emerald-500/20 text-emerald-300'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      {/* Responsive Content Grid */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className={`space-y-5 lg:col-span-7 ${mobileTab === 'commentary' ? 'block' : 'hidden lg:block'}`}>
          <BallTimeline balls={balls} commentaryBySeq={commentaryBySeq} />
          <div className="hidden lg:block">
            <AskMatchPanel matchId={match.id} />
          </div>
        </div>

        <div className="space-y-5 lg:col-span-5">
          <div className={mobileTab === 'predict' ? 'block space-y-5' : 'hidden lg:block lg:space-y-5'}>
            <PredictionPanel
              match={match}
              balls={balls}
              leaderboard={leaderboard}
              onPredictionSubmitted={refreshLeaderboard}
            />
            <LeaderboardTable
              entries={leaderboard}
              title="Match Leaderboard"
              compact
            />
          </div>

          <div className={mobileTab === 'chat' ? 'block' : 'hidden lg:block'}>
            <ChatPanel
              matchId={match.id}
              messages={chatMessages}
              onMessageApproved={addApprovedChatMessage}
            />
          </div>

          <div className={mobileTab === 'ask' ? 'block lg:hidden' : 'hidden'}>
            <AskMatchPanel matchId={match.id} />
          </div>
        </div>
      </div>

      {/* Mobile shortcut legend for leaderboard */}
      {mobileTab !== 'predict' && leaderboard.length > 0 && (
        <div className="flex items-center gap-2 rounded-xl border border-pitch-700/70 bg-pitch-900/70 px-4 py-2.5 text-xs text-slate-300 lg:hidden">
          <Trophy className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
          <span>
            Leader: <strong className="text-white">{leaderboard[0].name}</strong> (
            {leaderboard[0].points} pts)
          </span>
        </div>
      )}
    </div>
  );
}
