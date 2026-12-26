import type { ConnectionState, WsIncomingEvent } from '../types/api';

export interface WebSocketLike {
  onopen: ((ev: Event) => void) | null;
  onmessage: ((ev: MessageEvent) => void) | null;
  onclose: ((ev: CloseEvent) => void) | null;
  onerror: ((ev: Event) => void) | null;
  close(code?: number, reason?: string): void;
}

export interface MatchWsManagerOptions {
  wsBaseUrl: string;
  matchId: string;
  initialSince?: number;
  onEvent: (event: WsIncomingEvent) => void;
  onStateChange: (state: ConnectionState) => void;
  onReconnect?: (lastSeq: number) => void;
  createSocket?: (url: string) => WebSocketLike;
  baseDelayMs?: number;
  maxDelayMs?: number;
}

/**
 * Framework-free reconnecting WebSocket manager for `/ws?matchId={id}&since={seq}`.
 *
 * Guarantees:
 * - Tracks `lastSeq` monotonically (never regresses on replay or out-of-order messages).
 * - Deduplicates `type="ball"` events by `seq`.
 * - Reconnects automatically with exponential backoff using the latest `since` cursor.
 * - Cleans up sockets and timers on `destroy()` (safe under React StrictMode).
 */
export class MatchWsManager {
  private readonly wsBaseUrl: string;
  private readonly matchId: string;
  private readonly onEvent: (event: WsIncomingEvent) => void;
  private readonly onStateChange: (state: ConnectionState) => void;
  private readonly onReconnect?: (lastSeq: number) => void;
  private readonly createSocket: (url: string) => WebSocketLike;
  private readonly baseDelayMs: number;
  private readonly maxDelayMs: number;

  private socket: WebSocketLike | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private lastSeq: number;
  private destroyed = false;
  private hasConnectedOnce = false;
  private readonly seenBallSeqs = new Set<number>();

  constructor(options: MatchWsManagerOptions) {
    this.wsBaseUrl = options.wsBaseUrl.replace(/\/+$/, '');
    this.matchId = options.matchId;
    this.onEvent = options.onEvent;
    this.onStateChange = options.onStateChange;
    this.onReconnect = options.onReconnect;
    this.createSocket = options.createSocket ?? ((url) => new WebSocket(url));
    this.baseDelayMs = options.baseDelayMs ?? 1000;
    this.maxDelayMs = options.maxDelayMs ?? 15000;
    this.lastSeq = Math.max(0, options.initialSince ?? 0);
  }

  public getLastSeq(): number {
    return this.lastSeq;
  }

  public advanceSeq(seq: number): void {
    if (Number.isInteger(seq) && seq > this.lastSeq) {
      this.lastSeq = seq;
    }
    if (Number.isInteger(seq) && seq >= 1) {
      this.seenBallSeqs.add(seq);
    }
  }

  public start(): void {
    if (this.destroyed || this.socket !== null) return;
    this.connect();
  }

  public destroy(): void {
    this.destroyed = true;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket !== null) {
      const sock = this.socket;
      this.socket = null;
      sock.onopen = null;
      sock.onmessage = null;
      sock.onclose = null;
      sock.onerror = null;
      try {
        sock.close(1000, 'Client unmounted');
      } catch {
        // Ignore close errors during teardown.
      }
    }
    this.onStateChange('offline');
  }

  private buildUrl(): string {
    const params = new URLSearchParams({
      matchId: this.matchId,
      since: String(this.lastSeq),
    });
    return `${this.wsBaseUrl}/ws?${params.toString()}`;
  }

  private connect(): void {
    if (this.destroyed) return;
    this.onStateChange(this.hasConnectedOnce ? 'reconnecting' : 'connecting');

    const socket = this.createSocket(this.buildUrl());
    this.socket = socket;

    socket.onopen = () => {
      if (this.destroyed || this.socket !== socket) return;
      const reconnecting = this.hasConnectedOnce;
      this.hasConnectedOnce = true;
      this.attempt = 0;
      this.onStateChange('live');
      if (reconnecting && this.onReconnect) {
        this.onReconnect(this.lastSeq);
      }
    };

    socket.onmessage = (ev: MessageEvent) => {
      if (this.destroyed || this.socket !== socket) return;
      let parsed: unknown;
      try {
        parsed = JSON.parse(String(ev.data));
      } catch {
        return;
      }
      if (!parsed || typeof parsed !== 'object' || !('type' in parsed)) return;

      const event = parsed as WsIncomingEvent;
      if (event.type === 'ball') {
        if (!Number.isInteger(event.seq) || event.seq <= 0) return;
        if (event.seq <= this.lastSeq || this.seenBallSeqs.has(event.seq)) {
          // Deduplicate replay/live overlap and prevent stale regression.
          return;
        }
        this.seenBallSeqs.add(event.seq);
        this.lastSeq = event.seq;
      }

      this.onEvent(event);
    };

    socket.onerror = () => {
      // Close event handles reconnect scheduling consistently.
    };

    socket.onclose = () => {
      if (this.socket === socket) {
        this.socket = null;
      }
      if (this.destroyed) return;
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null || this.destroyed) return;
    const delay = Math.min(this.baseDelayMs * Math.pow(2, this.attempt), this.maxDelayMs);
    this.attempt += 1;
    this.onStateChange('reconnecting');
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }
}
