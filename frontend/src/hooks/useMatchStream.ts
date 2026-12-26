import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api } from '../api/client';
import { ENV } from '../config/env';
import {
  INITIAL_HISTORY_TAIL_WINDOW,
  computeTailSince,
  fetchAllSince,
  mergeBallsAscending,
  mergeChatMessages,
  mergeCommentary,
} from '../lib/cricket';
import { MatchWsManager } from '../lib/wsManager';
import type {
  BallCommentaryResponse,
  BallResponse,
  ChatMessageResponse,
  ConnectionState,
  LeaderboardEntry,
  MatchSummaryResponse,
  WsIncomingEvent,
} from '../types/api';

interface UseMatchStreamResult {
  match: MatchSummaryResponse | null;
  balls: BallResponse[];
  commentaryBySeq: Record<number, BallCommentaryResponse>;
  chatMessages: ChatMessageResponse[];
  leaderboard: LeaderboardEntry[];
  connectionState: ConnectionState;
  lastSeq: number;
  loading: boolean;
  error: string | null;
  refreshMatchAndLeaderboard: () => Promise<void>;
  refreshLeaderboard: () => Promise<void>;
  applyMatchUpdate: (nextMatch: MatchSummaryResponse) => void;
  addApprovedChatMessage: (msg: ChatMessageResponse) => void;
  retry: () => void;
}

export function useMatchStream(matchId: string): UseMatchStreamResult {
  const [match, setMatch] = useState<MatchSummaryResponse | null>(null);
  const [balls, setBalls] = useState<BallResponse[]>([]);
  const [commentaryBySeq, setCommentaryBySeq] = useState<Record<number, BallCommentaryResponse>>({});
  const [chatMessages, setChatMessages] = useState<ChatMessageResponse[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([]);
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting');
  const [lastSeq, setLastSeq] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const wsManagerRef = useRef<MatchWsManager | null>(null);
  const lastSeqRef = useRef(0);
  const matchRefreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refreshMatch = useCallback(async () => {
    try {
      const data = await api.listMatches();
      const found = data.matches.find((m) => m.id === matchId) ?? null;
      if (found) {
        setMatch((prev) => {
          // Never replace a newer match snapshot with an older sequence snapshot.
          if (prev && prev.id === found.id && found.last_seq < prev.last_seq) {
            return prev;
          }
          return found;
        });
      }
    } catch {
      // Keep current authoritative state visible during transient refresh errors.
    }
  }, [matchId]);

  const refreshLeaderboard = useCallback(async () => {
    try {
      const data = await api.getMatchLeaderboard(matchId);
      setLeaderboard(data.leaderboard);
    } catch {
      // Non-fatal during transient network blips.
    }
  }, [matchId]);

  const refreshMatchAndLeaderboard = useCallback(async () => {
    await Promise.all([refreshMatch(), refreshLeaderboard()]);
  }, [refreshMatch, refreshLeaderboard]);

  const scheduleMatchRefresh = useCallback(
    (includeLeaderboard: boolean) => {
      if (matchRefreshTimerRef.current !== null) {
        clearTimeout(matchRefreshTimerRef.current);
      }
      matchRefreshTimerRef.current = setTimeout(() => {
        matchRefreshTimerRef.current = null;
        void refreshMatch();
        if (includeLeaderboard) {
          void refreshLeaderboard();
        }
      }, 150);
    },
    [refreshMatch, refreshLeaderboard],
  );

  const applyMatchUpdate = useCallback((nextMatch: MatchSummaryResponse) => {
    setMatch((prev) => {
      if (prev && prev.id === nextMatch.id && nextMatch.last_seq < prev.last_seq) {
        return prev;
      }
      return nextMatch;
    });
  }, []);

  const addApprovedChatMessage = useCallback((msg: ChatMessageResponse) => {
    setChatMessages((prev) => mergeChatMessages(prev, [msg]));
  }, []);

  const retry = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  const replayMissedBalls = useCallback(
    async (sinceSeq: number) => {
      const collected = await fetchAllSince(
        async (cursor, limit) => (await api.getBallsSince(matchId, cursor, limit)).balls,
        sinceSeq,
        500,
      );
      if (collected.length > 0) {
        setBalls((prev) => {
          const merged = mergeBallsAscending(prev, collected);
          lastSeqRef.current = Math.max(lastSeqRef.current, merged.lastSeq);
          setLastSeq(lastSeqRef.current);
          wsManagerRef.current?.advanceSeq(lastSeqRef.current);
          return merged.balls;
        });
      }
      // Catch up commentary around & after the disconnect point (never restarting from seq 0).
      const commSince = Math.max(0, sinceSeq - 20);
      try {
        const [recentCommentary, chatRes] = await Promise.all([
          fetchAllSince(
            async (cursor, limit) =>
              (await api.getCommentarySince(matchId, cursor, limit)).commentary,
            commSince,
            500,
          ),
          api.getChatHistory(matchId, 100),
        ]);
        setCommentaryBySeq((prev) => mergeCommentary(prev, recentCommentary));
        setChatMessages((prev) => mergeChatMessages(prev, chatRes.messages));
      } catch {
        // Ignore non-fatal secondary catch-up errors.
      }
      await refreshMatchAndLeaderboard();
    },
    [matchId, refreshMatchAndLeaderboard],
  );

  useEffect(() => {
    const abort = new AbortController();
    let cancelled = false;

    setLoading(true);
    setError(null);
    setConnectionState('connecting');
    lastSeqRef.current = 0;
    setLastSeq(0);

    async function bootstrap() {
      try {
        // Step 1: Load authoritative match summary first to know latest persisted `last_seq`.
        const matchesRes = await api.listMatches(abort.signal);
        if (cancelled) return;

        const foundMatch = matchesRes.matches.find((m) => m.id === matchId) ?? null;
        if (!foundMatch) {
          setMatch(null);
          setError(`Match "${matchId}" was not found.`);
          setConnectionState('offline');
          setLoading(false);
          return;
        }

        // Step 2: Bootstrap a consistent recent tail (or full history when <= 150 balls),
        // paging forward to the tip so deliveries arriving mid-bootstrap are captured.
        const tailSince = computeTailSince(foundMatch.last_seq, INITIAL_HISTORY_TAIL_WINDOW);
        const [tailBalls, tailCommentary, chatRes, lbRes] = await Promise.all([
          fetchAllSince(
            async (cursor, limit) =>
              (await api.getBallsSince(matchId, cursor, limit, abort.signal)).balls,
            tailSince,
            500,
          ),
          fetchAllSince(
            async (cursor, limit) =>
              (await api.getCommentarySince(matchId, cursor, limit, abort.signal)).commentary,
            tailSince,
            500,
          ),
          api.getChatHistory(matchId, 100, abort.signal),
          api.getMatchLeaderboard(matchId, 100, abort.signal),
        ]);

        if (cancelled) return;

        const mergedBalls = mergeBallsAscending([], tailBalls);
        const initialCursor =
          mergedBalls.lastSeq > 0
            ? mergedBalls.lastSeq
            : Math.min(tailSince, foundMatch.last_seq);

        setMatch(foundMatch);
        setBalls(mergedBalls.balls);
        setCommentaryBySeq(mergeCommentary({}, tailCommentary));
        setChatMessages(mergeChatMessages([], chatRes.messages));
        setLeaderboard(lbRes.leaderboard);
        lastSeqRef.current = initialCursor;
        setLastSeq(initialCursor);
        setLoading(false);

        // If new balls arrived between fetching match summary and finishing tail fetch,
        // refresh the match summary quietly so scoreboard matches the latest ball tip.
        if (mergedBalls.lastSeq > foundMatch.last_seq) {
          scheduleMatchRefresh(false);
        }

        const manager = new MatchWsManager({
          wsBaseUrl: ENV.wsBaseUrl,
          matchId,
          initialSince: initialCursor,
          onStateChange: (state) => {
            if (!cancelled) setConnectionState(state);
          },
          onReconnect: (seq) => {
            if (!cancelled) void replayMissedBalls(seq);
          },
          onEvent: (event: WsIncomingEvent) => {
            if (cancelled) return;
            if (event.type === 'ball') {
              setBalls((prev) => {
                const merged = mergeBallsAscending(prev, [event.ball]);
                if (merged.lastSeq > lastSeqRef.current) {
                  lastSeqRef.current = merged.lastSeq;
                  setLastSeq(merged.lastSeq);
                }
                return merged.balls;
              });
              const overJustEnded = event.ball.is_legal && event.ball.ball_in_over === 6;
              scheduleMatchRefresh(overJustEnded);
            } else if (event.type === 'commentary') {
              setCommentaryBySeq((prev) => mergeCommentary(prev, [event.commentary]));
            } else if (event.type === 'chat') {
              setChatMessages((prev) => mergeChatMessages(prev, [event.message]));
            }
          },
        });

        wsManagerRef.current = manager;
        manager.start();
      } catch (err: unknown) {
        if (cancelled) return;
        const message =
          err instanceof ApiError
            ? err.message
            : 'Unable to load match data from the backend.';
        setError(message);
        setConnectionState('offline');
        setLoading(false);
      }
    }

    void bootstrap();

    return () => {
      cancelled = true;
      abort.abort();
      if (matchRefreshTimerRef.current !== null) {
        clearTimeout(matchRefreshTimerRef.current);
        matchRefreshTimerRef.current = null;
      }
      if (wsManagerRef.current) {
        wsManagerRef.current.destroy();
        wsManagerRef.current = null;
      }
    };
  }, [matchId, reloadTick, replayMissedBalls, scheduleMatchRefresh]);

  return {
    match,
    balls,
    commentaryBySeq,
    chatMessages,
    leaderboard,
    connectionState,
    lastSeq,
    loading,
    error,
    refreshMatchAndLeaderboard,
    refreshLeaderboard,
    applyMatchUpdate,
    addApprovedChatMessage,
    retry,
  };
}
