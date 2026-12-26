import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Lock, Target } from 'lucide-react';
import { ApiError, api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { getSuggestedOverForPrediction } from '../lib/cricket';
import type {
  BallResponse,
  LeaderboardEntry,
  MatchSummaryResponse,
  PredictionBucket,
  PredictionResponse,
} from '../types/api';

const BUCKETS: { value: PredictionBucket; label: string; hint: string }[] = [
  { value: '0-5', label: '0–5', hint: 'Quiet over' },
  { value: '6-10', label: '6–10', hint: 'Balanced over' },
  { value: '11+', label: '11+', hint: 'Big over' },
];

export function PredictionPanel({
  match,
  balls,
  leaderboard,
  onPredictionSubmitted,
}: {
  match: MatchSummaryResponse;
  balls: BallResponse[];
  leaderboard: LeaderboardEntry[];
  onPredictionSubmitted: () => Promise<void>;
}) {
  const { isAuthenticated, user } = useAuth();
  const [innings, setInnings] = useState<1 | 2>(match.innings === 2 ? 2 : 1);
  const [over, setOver] = useState<number>(() =>
    getSuggestedOverForPrediction(match.legal_balls, match.max_overs),
  );
  const [bucket, setBucket] = useState<PredictionBucket>('6-10');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<PredictionResponse | null>(null);

  useEffect(() => {
    setInnings(match.innings === 2 ? 2 : 1);
  }, [match.innings, match.match_round]);

  const overHasStarted = balls.some(
    (b) =>
      b.match_round === match.match_round &&
      b.innings === innings &&
      b.over_number === over,
  );
  const isPastInnings = innings < match.innings;
  const isLocked = match.status === 'completed' || isPastInnings || overHasStarted;

  const myEntry = user ? leaderboard.find((e) => e.user_id === user.id) : undefined;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    if (!isAuthenticated) {
      setError('Please sign in to submit a prediction.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.submitPrediction(match.id, {
        innings,
        over,
        bucket,
      });
      setSuccess(created);
      await onPredictionSubmitted();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : 'Could not submit prediction.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section aria-label="Over predictions" className="card-surface flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-pitch-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">Predict Next Over</h2>
        </div>
        {myEntry && (
          <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-bold text-emerald-300 tabular-nums">
            Your pts: {myEntry.points} (#{myEntry.rank})
          </span>
        )}
      </div>

      <div className="p-5">
        <p className="mb-4 text-xs text-slate-400">
          Pick total runs in an upcoming over (including extras). Exact:{' '}
          <strong className="text-emerald-300">10 pts</strong> · Adjacent:{' '}
          <strong className="text-amber-300">3 pts</strong> · Locks on the very first ball
          (including WD/NB).
        </p>

        {!isAuthenticated ? (
          <div className="rounded-xl border border-pitch-700 bg-pitch-850/70 p-4 text-center">
            <p className="text-sm text-slate-300">Sign in to lock in your over predictions.</p>
            <div className="mt-3 flex justify-center gap-2">
              <Link
                to="/login"
                className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-pitch-950 hover:bg-emerald-400"
              >
                Login
              </Link>
              <Link
                to="/signup"
                className="rounded-lg border border-pitch-700 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-pitch-800"
              >
                Create Account
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor={`pred-innings-${match.id}`}
                  className="mb-1 block text-xs font-medium text-slate-300"
                >
                  Innings
                </label>
                <select
                  id={`pred-innings-${match.id}`}
                  value={innings}
                  onChange={(e) => setInnings(Number(e.target.value) as 1 | 2)}
                  className="w-full rounded-lg border border-pitch-700 bg-pitch-850 px-3 py-2 text-sm text-white"
                >
                  <option value={1} disabled={match.innings > 1}>
                    Innings 1 {match.innings > 1 ? '(Done)' : ''}
                  </option>
                  <option value={2}>Innings 2</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor={`pred-over-${match.id}`}
                  className="mb-1 block text-xs font-medium text-slate-300"
                >
                  Over (1–{match.max_overs})
                </label>
                <input
                  id={`pred-over-${match.id}`}
                  type="number"
                  min={1}
                  max={match.max_overs}
                  value={over}
                  onChange={(e) => setOver(Math.max(1, Number(e.target.value) || 1))}
                  className="w-full rounded-lg border border-pitch-700 bg-pitch-850 px-3 py-2 text-sm text-white tabular-nums"
                />
              </div>
            </div>

            <fieldset>
              <legend className="mb-2 text-xs font-medium text-slate-300">Runs Bucket</legend>
              <div className="grid grid-cols-3 gap-2">
                {BUCKETS.map((opt) => {
                  const selected = bucket === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setBucket(opt.value)}
                      aria-pressed={selected}
                      className={`rounded-xl border px-3 py-2.5 text-center transition ${
                        selected
                          ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                          : 'border-pitch-700 bg-pitch-850 text-slate-300 hover:border-pitch-600'
                      }`}
                    >
                      <span className="block text-base font-extrabold tabular-nums">
                        {opt.label}
                      </span>
                      <span className="block text-[10px] text-slate-400">{opt.hint}</span>
                    </button>
                  );
                })}
              </div>
            </fieldset>

            {isLocked && (
              <div
                role="status"
                className="flex items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
              >
                <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>
                  {match.status === 'completed'
                    ? 'Match completed — predictions closed.'
                    : isPastInnings
                      ? `Innings ${innings} is already completed.`
                      : `Over ${over} has already started and is locked. Pick a later over.`}
                </span>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-xs text-red-200"
              >
                {error}
              </div>
            )}

            {success && (
              <div
                role="status"
                className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Prediction locked: Innings {success.innings}, Over {success.over} →{' '}
                  <strong>{success.bucket}</strong> ({success.status}).
                </span>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting || isLocked}
              className="w-full rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-bold text-pitch-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? 'Submitting...' : isLocked ? 'Over Locked' : `Lock Prediction (${bucket})`}
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
