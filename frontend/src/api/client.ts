import { ENV } from '../config/env';
import type {
  AskMatchResponse,
  AuthResponse,
  BallsListResponse,
  ChatHistoryResponse,
  ChatMessageResponse,
  CommentaryListResponse,
  LeaderboardResponse,
  MatchesListResponse,
  PredictionCreateRequest,
  PredictionResponse,
  SimulateResponse,
  UserResponse,
} from '../types/api';

const TOKEN_STORAGE_KEY = 'krikbuzz_auth_token';

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota/privacy failures safely.
  }
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly retryAfterSeconds: number | null;

  constructor(status: number, message: string, retryAfterSeconds: number | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export function parseErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === 'string' && payload.trim()) return payload;
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === 'string' && detail.trim()) return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0];
      if (first && typeof first === 'object' && 'msg' in first) {
        return String((first as { msg: unknown }).msg);
      }
    }
  }
  return fallback;
}

interface RequestOptions {
  method?: 'GET' | 'POST';
  body?: unknown;
  token?: string | null;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, token = getStoredToken(), signal } = options;

  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${ENV.apiBaseUrl}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch {
    throw new ApiError(0, 'Unable to reach the backend server. Check your connection.');
  }

  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : await response.text().catch(() => null);

  if (!response.ok) {
    const retryHeader = response.headers.get('retry-after');
    const retryAfter = retryHeader ? Number.parseInt(retryHeader, 10) : null;
    const message = parseErrorMessage(data, `Request failed with status ${response.status}.`);
    throw new ApiError(
      response.status,
      message,
      Number.isFinite(retryAfter) ? retryAfter : null,
    );
  }

  return data as T;
}

export const api = {
  health: () => request<{ status: string }>('/api/health'),

  signup: (payload: { name: string; email: string; password: string }) =>
    request<AuthResponse>('/api/auth/signup', { method: 'POST', body: payload, token: null }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>('/api/auth/login', { method: 'POST', body: payload, token: null }),

  me: (token: string) => request<UserResponse>('/api/auth/me', { token }),

  listMatches: (signal?: AbortSignal) =>
    request<MatchesListResponse>('/api/matches', { signal }),

  getBallsSince: (matchId: string, since: number, limit = 200, signal?: AbortSignal) =>
    request<BallsListResponse>(
      `/api/matches/${encodeURIComponent(matchId)}/balls?since=${since}&limit=${limit}`,
      { signal },
    ),

  getCommentarySince: (matchId: string, since = 0, limit = 200, signal?: AbortSignal) =>
    request<CommentaryListResponse>(
      `/api/matches/${encodeURIComponent(matchId)}/commentary?since=${since}&limit=${limit}`,
      { signal },
    ),

  getChatHistory: (matchId: string, limit = 50, signal?: AbortSignal) =>
    request<ChatHistoryResponse>(
      `/api/matches/${encodeURIComponent(matchId)}/chat?limit=${limit}`,
      { signal },
    ),

  postChat: (matchId: string, text: string) =>
    request<ChatMessageResponse>(`/api/matches/${encodeURIComponent(matchId)}/chat`, {
      method: 'POST',
      body: { text },
    }),

  submitPrediction: (matchId: string, payload: PredictionCreateRequest) =>
    request<PredictionResponse>(`/api/matches/${encodeURIComponent(matchId)}/predictions`, {
      method: 'POST',
      body: payload,
    }),

  getMatchLeaderboard: (matchId: string, limit = 100, signal?: AbortSignal) =>
    request<LeaderboardResponse>(
      `/api/matches/${encodeURIComponent(matchId)}/leaderboard?limit=${limit}`,
      { signal },
    ),

  getGlobalLeaderboard: (limit = 100, signal?: AbortSignal) =>
    request<LeaderboardResponse>(`/api/leaderboard?limit=${limit}`, { signal }),

  askMatch: (matchId: string, question: string) =>
    request<AskMatchResponse>(`/api/matches/${encodeURIComponent(matchId)}/ask`, {
      method: 'POST',
      body: { question },
    }),

  simulateNextBall: (matchId: string) =>
    request<SimulateResponse>(`/api/matches/${encodeURIComponent(matchId)}/simulate`, {
      method: 'POST',
    }),
};
