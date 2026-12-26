import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BallResponse, ConnectionState, WsIncomingEvent } from '../types/api';
import { MatchWsManager, type WebSocketLike } from './wsManager';

class FakeSocket implements WebSocketLike {
  public readonly url: string;
  public onopen: ((ev: Event) => void) | null = null;
  public onmessage: ((ev: MessageEvent) => void) | null = null;
  public onclose: ((ev: CloseEvent) => void) | null = null;
  public onerror: ((ev: Event) => void) | null = null;
  public closed = false;

  constructor(url: string) {
    this.url = url;
  }

  emitOpen() {
    this.onopen?.(new Event('open'));
  }

  emitJson(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }

  emitClose() {
    this.onclose?.({ code: 1006 } as CloseEvent);
  }

  close() {
    this.closed = true;
  }
}

function makeBallEvent(seq: number): WsIncomingEvent {
  const ball: BallResponse = {
    id: `b-${seq}`,
    match_id: 'demo',
    seq,
    match_round: 1,
    innings: 1,
    over_number: 1,
    ball_in_over: seq,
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
  };
  return { type: 'ball', seq, ball };
}

afterEach(() => {
  vi.useRealTimers();
});

describe('MatchWsManager', () => {
  it('deduplicates balls, prevents sequence regression, and reconnects with updated since cursor', () => {
    vi.useFakeTimers();
    const sockets: FakeSocket[] = [];
    const events: WsIncomingEvent[] = [];
    const states: ConnectionState[] = [];
    const reconnects: number[] = [];

    const manager = new MatchWsManager({
      wsBaseUrl: 'ws://localhost:8000',
      matchId: 'demo',
      initialSince: 2,
      baseDelayMs: 100,
      maxDelayMs: 500,
      createSocket: (url) => {
        const sock = new FakeSocket(url);
        sockets.push(sock);
        return sock;
      },
      onEvent: (e) => events.push(e),
      onStateChange: (s) => states.push(s),
      onReconnect: (seq) => reconnects.push(seq),
    });

    manager.start();
    expect(sockets[0].url).toBe('ws://localhost:8000/ws?matchId=demo&since=2');

    sockets[0].emitOpen();
    sockets[0].emitJson(makeBallEvent(2)); // stale <= initialSince -> ignored
    sockets[0].emitJson(makeBallEvent(3)); // accepted
    sockets[0].emitJson(makeBallEvent(3)); // duplicate -> ignored
    sockets[0].emitJson(makeBallEvent(4)); // accepted
    sockets[0].emitJson(makeBallEvent(2)); // regression -> ignored

    expect(manager.getLastSeq()).toBe(4);
    expect(events.filter((e) => e.type === 'ball').map((e) => e.seq)).toEqual([3, 4]);

    // Simulate network drop -> exponential reconnect using since=4
    sockets[0].emitClose();
    expect(states[states.length - 1]).toBe('reconnecting');

    vi.advanceTimersByTime(100);
    expect(sockets.length).toBe(2);
    expect(sockets[1].url).toBe('ws://localhost:8000/ws?matchId=demo&since=4');

    sockets[1].emitOpen();
    expect(reconnects).toEqual([4]);

    // Commentary and chat events pass through normally
    sockets[1].emitJson({
      type: 'commentary',
      seq: 4,
      match_id: 'demo',
      commentary: {
        id: 'c4',
        match_id: 'demo',
        ball_id: 'b-4',
        seq: 4,
        text: 'Single taken.',
        source: 'fallback',
        created_at: '2026-12-25T12:00:00Z',
      },
    });
    expect(events[events.length - 1].type).toBe('commentary');

    manager.destroy();
    expect(sockets[1].closed).toBe(true);
    expect(states[states.length - 1]).toBe('offline');
  });
});
