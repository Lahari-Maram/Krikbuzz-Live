import type { BallCommentaryResponse, BallResponse, ChatMessageResponse } from '../types/api';

export function formatBallBadge(ball: BallResponse): string {
  if (ball.is_wicket) {
    return ball.total_runs_on_ball > 0 ? `W+${ball.total_runs_on_ball}` : 'W';
  }
  if (ball.extras_type === 'WD') {
    return ball.extras_runs > 1 ? `WD+${ball.extras_runs - 1}` : 'WD';
  }
  if (ball.extras_type === 'NB') {
    return ball.runs_off_bat > 0 ? `NB+${ball.runs_off_bat}` : 'NB';
  }
  if (ball.extras_type === 'B') {
    return `${ball.extras_runs}B`;
  }
  if (ball.extras_type === 'LB') {
    return `${ball.extras_runs}LB`;
  }
  return String(ball.runs_off_bat);
}

export function formatOverLabel(ball: BallResponse): string {
  return `${ball.over_number - 1}.${ball.ball_in_over}`;
}

export function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function formatShortTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function mergeBallsAscending(
  existing: BallResponse[],
  incoming: BallResponse[],
): { balls: BallResponse[]; lastSeq: number } {
  const bySeq = new Map<number, BallResponse>();
  for (const ball of existing) {
    bySeq.set(ball.seq, ball);
  }
  for (const ball of incoming) {
    // Only add unseen sequences; never overwrite newer persisted state with stale data.
    if (!bySeq.has(ball.seq)) {
      bySeq.set(ball.seq, ball);
    }
  }
  const merged = Array.from(bySeq.values()).sort((a, b) => a.seq - b.seq);
  const lastSeq = merged.length > 0 ? merged[merged.length - 1].seq : 0;
  return { balls: merged, lastSeq };
}

export function mergeCommentary(
  existing: Record<number, BallCommentaryResponse>,
  incoming: BallCommentaryResponse[],
): Record<number, BallCommentaryResponse> {
  let changed = false;
  const next = { ...existing };
  for (const item of incoming) {
    const current = next[item.seq];
    if (!current || (current.source !== 'gemini' && item.source === 'gemini')) {
      next[item.seq] = item;
      changed = true;
    }
  }
  return changed ? next : existing;
}

export function mergeChatMessages(
  existing: ChatMessageResponse[],
  incoming: ChatMessageResponse[],
): ChatMessageResponse[] {
  const byId = new Map<string, ChatMessageResponse>();
  for (const msg of existing) {
    byId.set(msg.id, msg);
  }
  for (const msg of incoming) {
    if (!byId.has(msg.id)) {
      byId.set(msg.id, msg);
    }
  }
  return Array.from(byId.values()).sort((a, b) => {
    const diff = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    return diff !== 0 ? diff : a.id.localeCompare(b.id);
  });
}

export function ballToneClass(ball: BallResponse): string {
  if (ball.is_wicket) return 'bg-red-500/20 text-red-300 border-red-500/40';
  if (ball.runs_off_bat === 6) return 'bg-emerald-500/25 text-emerald-200 border-emerald-400/50';
  if (ball.runs_off_bat === 4) return 'bg-sky-500/20 text-sky-200 border-sky-400/40';
  if (ball.extras_type === 'WD' || ball.extras_type === 'NB') {
    return 'bg-amber-500/20 text-amber-200 border-amber-400/40';
  }
  if (ball.extras_type === 'B' || ball.extras_type === 'LB') {
    return 'bg-indigo-500/20 text-indigo-200 border-indigo-400/40';
  }
  if (ball.total_runs_on_ball === 0) return 'bg-pitch-800 text-slate-400 border-pitch-700';
  return 'bg-pitch-800 text-slate-100 border-pitch-600';
}

export function getSuggestedOverForPrediction(
  legalBalls: number,
  maxOvers: number,
): number {
  // If 0 legal balls bowled in the match, over 1 might still be open; otherwise next over.
  const currentOver = Math.floor(legalBalls / 6) + 1;
  const candidate = legalBalls % 6 === 0 && legalBalls === 0 ? 1 : currentOver + 1;
  return Math.min(candidate, maxOvers);
}

export const INITIAL_HISTORY_TAIL_WINDOW = 150;

/**
 * Compute the starting `since` sequence for bootstrapping recent match history.
 * - Matches with <= windowSize deliveries load full history (`since = 0`).
 * - Matches with thousands of deliveries load the latest `windowSize` deliveries
 *   so current-over state, recent balls, and commentary render immediately.
 */
export function computeTailSince(
  lastSeq: number,
  windowSize: number = INITIAL_HISTORY_TAIL_WINDOW,
): number {
  if (!Number.isFinite(lastSeq) || lastSeq <= windowSize) {
    return 0;
  }
  return Math.max(0, Math.floor(lastSeq) - windowSize);
}

/**
 * Fetch all sequential records after `startSince` by paging until a partial batch returns.
 */
export async function fetchAllSince<T extends { seq: number }>(
  fetchPage: (since: number, limit: number) => Promise<T[]>,
  startSince: number,
  pageSize: number = 500,
  maxPages: number = 20,
): Promise<T[]> {
  let cursor = Math.max(0, startSince);
  const collected: T[] = [];
  for (let page = 0; page < maxPages; page += 1) {
    const batch = await fetchPage(cursor, pageSize);
    if (batch.length === 0) break;
    collected.push(...batch);
    const nextCursor = batch[batch.length - 1].seq;
    if (nextCursor <= cursor) break;
    cursor = nextCursor;
    if (batch.length < pageSize) break;
  }
  return collected;
}
