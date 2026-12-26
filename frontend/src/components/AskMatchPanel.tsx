import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Bot, Send } from 'lucide-react';
import { ApiError, api } from '../api/client';
import { useAuth } from '../context/AuthContext';

interface QaEntry {
  id: string;
  question: string;
  answer: string;
}

const SUGGESTIONS = [
  'Who is batting right now?',
  'What is the current run rate?',
  'Who is the top scorer?',
  'How many sixes and fours have been hit?',
  'What happened in the last over?',
];

export function AskMatchPanel({ matchId }: { matchId: string }) {
  const { isAuthenticated } = useAuth();
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<QaEntry[]>([]);

  const submitQuestion = async (rawQuestion: string) => {
    setError(null);
    const cleaned = rawQuestion.trim();
    if (!cleaned) {
      setError('Enter a question about the match.');
      return;
    }
    if (cleaned.length > 400) {
      setError('Questions must be 400 characters or fewer.');
      return;
    }

    setLoading(true);
    try {
      const res = await api.askMatch(matchId, cleaned);
      setHistory((prev) => [
        { id: `${Date.now()}-${prev.length}`, question: cleaned, answer: res.answer },
        ...prev,
      ]);
      setQuestion('');
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 503) {
          setError(`AI assistant unavailable: ${err.message}`);
        } else {
          setError(err.message);
        }
      } else {
        setError('Unable to reach Ask the Match.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void submitQuestion(question);
  };

  return (
    <section aria-label="Ask the Match AI" className="card-surface flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-pitch-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-sky-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">Ask the Match</h2>
        </div>
        <span className="text-[11px] font-medium text-sky-300">Grounded in DB facts</span>
      </div>

      <div className="space-y-4 p-5">
        {!isAuthenticated ? (
          <div className="rounded-xl border border-pitch-700 bg-pitch-850/70 p-4 text-center">
            <p className="text-sm text-slate-300">
              Sign in to ask verified live statistics questions.
            </p>
            <div className="mt-3 flex justify-center gap-2">
              <Link
                to="/login"
                className="rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-pitch-950 hover:bg-sky-400"
              >
                Login
              </Link>
              <Link
                to="/signup"
                className="rounded-lg border border-pitch-700 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-pitch-800"
              >
                Sign Up
              </Link>
            </div>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap gap-1.5">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={loading}
                  onClick={() => void submitQuestion(s)}
                  className="rounded-full border border-pitch-700 bg-pitch-850 px-3 py-1 text-[11px] font-medium text-slate-300 transition hover:border-sky-400/50 hover:text-sky-200 disabled:opacity-50"
                >
                  {s}
                </button>
              ))}
            </div>

            <form onSubmit={handleSubmit} className="space-y-2">
              <div className="flex gap-2">
                <label htmlFor={`ask-input-${matchId}`} className="sr-only">
                  Ask a question about the match
                </label>
                <input
                  id={`ask-input-${matchId}`}
                  type="text"
                  maxLength={400}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Ask about score, run rate, wickets, batters..."
                  className="flex-1 rounded-xl border border-pitch-700 bg-pitch-850 px-3.5 py-2 text-sm text-white placeholder:text-slate-500"
                />
                <button
                  type="submit"
                  disabled={loading}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-sky-500 px-4 py-2 text-sm font-bold text-pitch-950 hover:bg-sky-400 disabled:opacity-50"
                >
                  <Send className="h-4 w-4" aria-hidden="true" />
                  <span>{loading ? '...' : 'Ask'}</span>
                </button>
              </div>
              {error && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-xs text-red-200"
                >
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}
            </form>

            {history.length > 0 && (
              <div className="max-h-72 space-y-3 overflow-y-auto pt-1">
                {history.map((item) => (
                  <div
                    key={item.id}
                    className="rounded-xl border border-pitch-700/80 bg-pitch-850/70 p-3.5 text-sm"
                  >
                    <p className="font-semibold text-sky-300">{item.question}</p>
                    <p className="mt-1.5 leading-relaxed text-slate-200">{item.answer}</p>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
