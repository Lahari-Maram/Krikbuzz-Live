import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Bot,
  MessageSquare,
  Radio,
  ShieldCheck,
  Target,
  Trophy,
} from 'lucide-react';
import { api } from '../api/client';
import { ENV } from '../config/env';
import type { MatchSummaryResponse } from '../types/api';

const FEATURES = [
  {
    icon: Radio,
    title: 'Sequenced Live Feed',
    desc: 'Sub-second WebSocket delivery with subscribe-first replay so zero balls are lost on reconnect.',
  },
  {
    icon: Target,
    title: 'Over Predictions',
    desc: 'Predict 0–5, 6–10, or 11+ runs before the first ball. Locked strictly on delivery 1 including WD/NB.',
  },
  {
    icon: MessageSquare,
    title: 'Moderated Fan Chat',
    desc: 'Real-time match rooms protected by durable 5/10s rate limits and fail-closed safety moderation.',
  },
  {
    icon: Bot,
    title: 'Grounded AI Insights',
    desc: 'Short ball commentary with transparent fallbacks and Ask the Match powered by verified DB stats.',
  },
  {
    icon: Trophy,
    title: 'Live Leaderboard',
    desc: 'Atomic over-end settlement with deterministic tie-breaking across exact and adjacent predictions.',
  },
  {
    icon: ShieldCheck,
    title: 'Server-Enforced Roles',
    desc: 'Bcrypt hashing, JWT auth, and admin simulation controls verified against live database roles.',
  },
];

export function LandingPage() {
  const [liveMatch, setLiveMatch] = useState<MatchSummaryResponse | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    api
      .listMatches(abort.signal)
      .then((res) => {
        const demo = res.matches.find((m) => m.id === ENV.defaultMatchId) ?? res.matches[0] ?? null;
        setLiveMatch(demo);
      })
      .catch(() => {
        // Keep landing page clean without fabricated scores if backend is offline.
        setLiveMatch(null);
      });
    return () => abort.abort();
  }, []);

  return (
    <div className="space-y-14 py-6 sm:py-10">
      <section className="grid items-center gap-10 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-7">
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-3.5 py-1.5 text-xs font-semibold text-emerald-300">
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            Real-Time Cricket Match Centre
          </div>

          <h1 className="text-4xl font-extrabold tracking-tight text-white sm:text-5xl lg:text-6xl">
            Every ball live.{' '}
            <span className="bg-gradient-to-r from-emerald-400 to-sky-400 bg-clip-text text-transparent">
              Grounded in truth.
            </span>
          </h1>

          <p className="max-w-xl text-base leading-relaxed text-slate-300 sm:text-lg">
            Follow sequenced deliveries over WebSockets with zero-gap replay, predict upcoming
            overs for leaderboard points, chat safely with fans, and ask verified live match
            questions.
          </p>

          <div className="flex flex-wrap gap-3">
            <Link
              to={`/match/${ENV.defaultMatchId}`}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-6 py-3 text-sm font-bold text-pitch-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400"
            >
              Open Live Match Centre
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              to="/signup"
              className="inline-flex items-center gap-2 rounded-xl border border-pitch-700 bg-pitch-900 px-6 py-3 text-sm font-semibold text-slate-100 transition hover:bg-pitch-800"
            >
              Create Fan Account
            </Link>
          </div>
        </div>

        <div className="lg:col-span-5">
          <div className="card-surface overflow-hidden border-emerald-500/30">
            <div className="flex items-center justify-between border-b border-pitch-700/80 bg-pitch-850/90 px-5 py-3">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Featured Match
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-bold text-emerald-300">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
                {liveMatch ? liveMatch.status.toUpperCase() : 'LIVE DEMO'}
              </span>
            </div>

            <div className="space-y-4 p-6">
              {liveMatch ? (
                <>
                  <p className="text-sm font-semibold text-slate-200">{liveMatch.title}</p>
                  <div className="flex items-baseline justify-between tabular-nums">
                    <div>
                      <p className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                        {liveMatch.batting_team}
                      </p>
                      <p className="text-4xl font-extrabold text-white">
                        {liveMatch.total_runs}/{liveMatch.total_wickets}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-xs text-slate-400">Overs</p>
                      <p className="text-xl font-bold text-slate-100">{liveMatch.overs}</p>
                      <p className="text-xs text-slate-400">
                        CRR {liveMatch.run_rate.toFixed(2)}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center justify-between rounded-xl border border-pitch-700/70 bg-pitch-850 px-4 py-2.5 text-xs text-slate-300 tabular-nums">
                    <span>Innings {liveMatch.innings}</span>
                    <span>Seq #{liveMatch.last_seq}</span>
                    <span>vs {liveMatch.bowling_team}</span>
                  </div>
                </>
              ) : (
                <div className="space-y-2 py-4 text-center">
                  <p className="text-sm font-semibold text-slate-200">
                    Connect backend to view live score
                  </p>
                  <p className="text-xs text-slate-400">
                    No hardcoded or simulated demo numbers are shown here. Start the FastAPI server
                    to stream live match data.
                  </p>
                </div>
              )}

              <Link
                to={`/match/${ENV.defaultMatchId}`}
                className="block w-full rounded-xl border border-emerald-500/40 bg-emerald-500/10 py-2.5 text-center text-sm font-semibold text-emerald-300 hover:bg-emerald-500/20"
              >
                Enter Match Room
              </Link>
            </div>
          </div>
        </div>
      </section>

      <section aria-label="Platform features">
        <div className="mb-6">
          <h2 className="text-2xl font-bold text-white">Built for live reliability</h2>
          <p className="mt-1 text-sm text-slate-400">
            Every number, prediction, and commentary line traces back to persisted PostgreSQL /
            SQLite records.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, desc }) => (
            <div key={title} className="card-surface p-5">
              <div className="mb-3 inline-flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="text-base font-bold text-white">{title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{desc}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
