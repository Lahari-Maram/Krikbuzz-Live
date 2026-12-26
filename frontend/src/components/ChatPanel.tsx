import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { MessageSquare, Send, ShieldAlert } from 'lucide-react';
import { ApiError, api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatShortTime } from '../lib/cricket';
import type { ChatMessageResponse } from '../types/api';
import { EmptyPanel } from './StatePanels';

export function ChatPanel({
  matchId,
  messages,
  onMessageApproved,
  tall = false,
}: {
  matchId: string;
  messages: ChatMessageResponse[];
  onMessageApproved: (msg: ChatMessageResponse) => void;
  tall?: boolean;
}) {
  const { isAuthenticated, user } = useAuth();
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const listEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [messages.length]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const cleaned = text.trim();
    if (!cleaned) {
      setError('Enter a message before sending.');
      return;
    }
    if (cleaned.length > 500) {
      setError('Messages must be 500 characters or fewer.');
      return;
    }

    setSending(true);
    try {
      const saved = await api.postChat(matchId, cleaned);
      // Only append after backend moderation explicitly approves & persists it.
      onMessageApproved(saved);
      setText('');
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          const waitHint = err.retryAfterSeconds ? ` Try again in ${err.retryAfterSeconds}s.` : '';
          setError(`Rate limit reached (max 5 messages / 10s).${waitHint}`);
        } else if (err.status === 422) {
          setError(`Blocked by moderation: ${err.message}`);
        } else if (err.status === 503) {
          setError(`Moderation unavailable: ${err.message}`);
        } else {
          setError(err.message);
        }
      } else {
        setError('Unable to send chat message.');
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <section aria-label="Live fan chat" className="card-surface flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-pitch-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">Fan Chat</h2>
        </div>
        <span className="text-[11px] text-slate-400">Moderated · 5 msgs / 10s</span>
      </div>

      <div
        role="log"
        aria-live="polite"
        className={`flex-1 space-y-2.5 overflow-y-auto px-4 py-3 ${tall ? 'h-[28rem]' : 'h-72'}`}
      >
        {messages.length === 0 ? (
          <EmptyPanel
            title="No messages yet"
            description="Kick off the match conversation. Messages are safety-moderated before appearing."
          />
        ) : (
          messages.map((msg) => {
            const mine = user?.id === msg.user_id;
            return (
              <div
                key={msg.id}
                className={`rounded-xl border px-3 py-2 text-sm ${
                  mine
                    ? 'ml-6 border-emerald-500/35 bg-emerald-500/10'
                    : 'mr-6 border-pitch-700/70 bg-pitch-850/80'
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-bold text-emerald-300">{msg.user_name}</span>
                  <span className="text-slate-500 tabular-nums">
                    {formatShortTime(msg.created_at)}
                  </span>
                </div>
                <p className="mt-0.5 break-words text-slate-100">{msg.text}</p>
              </div>
            );
          })
        )}
        <div ref={listEndRef} />
      </div>

      <div className="border-t border-pitch-700/80 p-3.5">
        {!isAuthenticated ? (
          <p className="text-center text-xs text-slate-400">
            <Link to="/login" className="font-semibold text-emerald-400 hover:underline">
              Sign in
            </Link>{' '}
            to join the live fan chat.
          </p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-2">
            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-xs text-red-200"
              >
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}
            <div className="flex gap-2">
              <label htmlFor={`chat-input-${matchId}`} className="sr-only">
                Chat message
              </label>
              <input
                id={`chat-input-${matchId}`}
                type="text"
                maxLength={500}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Share your reaction..."
                className="flex-1 rounded-xl border border-pitch-700 bg-pitch-850 px-3.5 py-2 text-sm text-white placeholder:text-slate-500"
              />
              <button
                type="submit"
                disabled={sending}
                aria-label="Send chat message"
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-sm font-bold text-pitch-950 hover:bg-emerald-400 disabled:opacity-50"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">{sending ? '...' : 'Send'}</span>
              </button>
            </div>
          </form>
        )}
      </div>
    </section>
  );
}
