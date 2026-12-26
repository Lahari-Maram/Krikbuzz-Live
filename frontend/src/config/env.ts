function trimTrailingSlash(url: string): string {
  return url.replace(/\/+$/, '');
}

const apiBase = trimTrailingSlash(
  import.meta.env.VITE_API_BASE_URL?.trim() || 'http://localhost:8000',
);

const derivedWsBase = apiBase.startsWith('https://')
  ? apiBase.replace(/^https:\/\//, 'wss://')
  : apiBase.replace(/^http:\/\//, 'ws://');

export const ENV = {
  apiBaseUrl: apiBase,
  wsBaseUrl: trimTrailingSlash(import.meta.env.VITE_WS_BASE_URL?.trim() || derivedWsBase),
  defaultMatchId: import.meta.env.VITE_DEFAULT_MATCH_ID?.trim() || 'demo',
} as const;
