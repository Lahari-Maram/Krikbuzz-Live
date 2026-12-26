import { describe, expect, it, vi } from 'vitest';
import type { BallCommentaryResponse, BallResponse, ChatMessageResponse } from '../types/api';
import {
  computeTailSince,
  fetchAllSince,
  formatBallBadge,
  formatOverLabel,
  getSuggestedOverForPrediction,
  mergeBallsAscending,
  mergeChatMessages,
  mergeCommentary,
} from './cricket';

function makeBall(seq: number, overrides: Partial<BallResponse> = {}): BallResponse {
  return {
    id: `ball-${seq}`,
    match_id: 'demo',
    seq,
    match_round: 1,
    innings: 1,
    over_number: Math.floor((seq - 1) / 6) + 1,
    ball_in_over: ((seq - 1) % 6) + 1,
    is_legal: true,
    batter: 'Rohit Sharma',
    bowler: 'Pat Cummins',
    runs_off_bat: 1,
    extras_type: null,
    extras_runs: 0,
    total_runs_on_ball: 1,
    is_wicket: false,
    dismissal_type: null,
    dismissed_batter: null,
    created_at: '2026-12-25T12:00:00Z',
    ...overrides,
  };
}

describe('cricket formatting & merge helpers', () => {
  it('formats badges for legal runs, extras, and wickets', () => {
    expect(formatBallBadge(makeBall(1, { runs_off_bat: 4, total_runs_on_ball: 4 }))).toBe('4');
    expect(formatBallBadge(makeBall(2, { extras_type: 'WD', extras_runs: 1, total_runs_on_ball: 1, is_legal: false }))).toBe('WD');
    expect(formatBallBadge(makeBall(3, { extras_type: 'NB', extras_runs: 1, runs_off_bat: 4, total_runs_on_ball: 5, is_legal: false }))).toBe('NB+4');
    expect(formatBallBadge(makeBall(4, { extras_type: 'B', extras_runs: 2, runs_off_bat: 0, total_runs_on_ball: 2 }))).toBe('2B');
    expect(formatBallBadge(makeBall(5, { extras_type: 'LB', extras_runs: 1, runs_off_bat: 0, total_runs_on_ball: 1 }))).toBe('1LB');
    expect(formatBallBadge(makeBall(6, { is_wicket: true, runs_off_bat: 0, total_runs_on_ball: 0 }))).toBe('W');
    expect(formatOverLabel(makeBall(1))).toBe('0.1');
    expect(formatOverLabel(makeBall(6))).toBe('0.6');
  });

  it('merges balls in ascending order without overwriting existing newer entries', () => {
    const newerBall = makeBall(2, { runs_off_bat: 6, total_runs_on_ball: 6 });
    const staleDup = makeBall(2, { runs_off_bat: 0, total_runs_on_ball: 0 });
    const merged = mergeBallsAscending([makeBall(3), newerBall], [makeBall(1), staleDup]);
    expect(merged.balls.map((b) => b.seq)).toEqual([1, 2, 3]);
    expect(merged.balls[1].runs_off_bat).toBe(6);
    expect(merged.lastSeq).toBe(3);
  });

  it('prefers gemini commentary over fallback when merging', () => {
    const fallback: BallCommentaryResponse = {
      id: 'c1',
      match_id: 'demo',
      ball_id: 'ball-1',
      seq: 1,
      text: 'Fallback text',
      source: 'fallback',
      created_at: '2026-12-25T12:00:00Z',
    };
    const gemini: BallCommentaryResponse = {
      ...fallback,
      id: 'c2',
      text: 'AI text',
      source: 'gemini',
    };
    const m1 = mergeCommentary({}, [fallback]);
    const m2 = mergeCommentary(m1, [gemini]);
    const m3 = mergeCommentary(m2, [fallback]);
    expect(m3[1].source).toBe('gemini');
    expect(m3[1].text).toBe('AI text');
  });

  it('deduplicates and orders chat messages chronologically', () => {
    const msg1: ChatMessageResponse = {
      id: 'm1',
      match_id: 'demo',
      user_id: 'u1',
      user_name: 'Alice',
      text: 'First',
      created_at: '2026-12-25T12:00:01Z',
    };
    const msg2: ChatMessageResponse = {
      ...msg1,
      id: 'm2',
      text: 'Second',
      created_at: '2026-12-25T12:00:02Z',
    };
    const merged = mergeChatMessages([msg2, msg1], [msg1]);
    expect(merged.map((m) => m.id)).toEqual(['m1', 'm2']);
  });

  it('suggests the next open over safely', () => {
    expect(getSuggestedOverForPrediction(0, 20)).toBe(1);
    expect(getSuggestedOverForPrediction(1, 20)).toBe(2);
    expect(getSuggestedOverForPrediction(6, 20)).toBe(3);
    expect(getSuggestedOverForPrediction(120, 20)).toBe(20);
  });

  it('computes tail bootstrap cursor for small and large histories', () => {
    expect(computeTailSince(0)).toBe(0);
    expect(computeTailSince(42)).toBe(0);
    expect(computeTailSince(150)).toBe(0);
    expect(computeTailSince(3850)).toBe(3700);
    expect(computeTailSince(3850, 100)).toBe(3750);
  });

  it('pages forward with fetchAllSince until a partial batch returns', async () => {
    const pages: Record<number, { seq: number }[]> = {
      100: [{ seq: 101 }, { seq: 102 }],
      102: [{ seq: 103 }],
    };
    const seenCursors: number[] = [];
    const items = await fetchAllSince(
      async (since, _limit) => {
        seenCursors.push(since);
        return pages[since] ?? [];
      },
      100,
      2,
    );
    expect(seenCursors).toEqual([100, 102]);
    expect(items.map((x) => x.seq)).toEqual([101, 102, 103]);
  });
});

vi.stubGlobal('localStorage', {
  getItem: () => null,
  setItem: () => undefined,
  removeItem: () => undefined,
});
