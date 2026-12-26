import { Award, Crosshair, Flame, TrendingUp } from 'lucide-react';
import type { BallResponse, ConnectionState, MatchSummaryResponse } from '../types/api';
import { BallPill } from './BallPill';
import { ConnectionBadge } from './ConnectionBadge';

function formatStrikeRate(runs: number, balls: number): string {
  if (balls <= 0) return '0.0';
  return ((runs / balls) * 100).toFixed(1);
}

export function ScoreboardCard({
  match,
  balls,
  connectionState,
  lastSeq,
}: {
  match: MatchSummaryResponse;
  balls: BallResponse[];
  connectionState: ConnectionState;
  lastSeq: number;
}) {
  const recentBalls = balls.length > 0 ? balls.slice(-6) : match.recent_balls.slice(-6);
  const currentInningsBalls = balls.filter(
    (b) => b.match_round === match.match_round && b.innings === match.innings,
  );
  const activeOverNumber = Math.floor(match.legal_balls / 6) + 1;
  const currentOverBalls = currentInningsBalls.filter((b) => b.over_number === activeOverNumber);
  const currentOverRuns = currentOverBalls.reduce((sum, b) => sum + b.total_runs_on_ball, 0);

  const runsNeeded =
    match.innings === 2 && match.target_runs !== null
      ? Math.max(0, match.target_runs - match.total_runs)
      : null;

  return (
    <section
      aria-label="Live scoreboard"
      className="card-surface overflow-hidden border-pitch-700/90"
    >
      {/* Top Broadcast Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-pitch-700/80 bg-pitch-850/90 px-5 py-3.5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wider text-emerald-300">
              Innings {match.innings}
            </span>
            <span className="rounded-md bg-pitch-800 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              Round {match.match_round}
            </span>
            <span className="rounded-md bg-pitch-800 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              {match.status}
            </span>
          </div>
          <h1 className="mt-1 truncate text-base font-bold text-white sm:text-lg">
            {match.title}
          </h1>
        </div>
        <ConnectionBadge state={connectionState} lastSeq={lastSeq} />
      </div>

      {/* Main Score Display */}
      <div className="grid gap-6 p-5 lg:grid-cols-12 lg:items-center">
        <div className="lg:col-span-6">
          <div className="flex flex-wrap items-baseline gap-3">
            <span className="text-sm font-semibold uppercase tracking-wider text-emerald-300">
              {match.batting_team}
            </span>
            <span className="text-xs text-slate-400">vs {match.bowling_team}</span>
          </div>

          <div
            aria-live="polite"
            className="mt-1 flex flex-wrap items-baseline gap-3 tabular-nums"
          >
            <span className="text-5xl font-extrabold tracking-tight text-white sm:text-6xl">
              {match.total_runs}
              <span className="text-slate-500">/</span>
              {match.total_wickets}
            </span>
            <span className="text-xl font-semibold text-slate-300 sm:text-2xl">
              ({match.overs}
              <span className="text-sm font-normal text-slate-400"> / {match.max_overs} ov</span>)
            </span>
          </div>

          <div className="mt-4 flex flex-wrap gap-2 text-xs">
            <div className="inline-flex items-center gap-1.5 rounded-lg border border-pitch-700 bg-pitch-850 px-3 py-1.5 text-slate-200 tabular-nums">
              <TrendingUp className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
              <span className="text-slate-400">CRR</span>
              <strong className="text-white">{match.run_rate.toFixed(2)}</strong>
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-lg border border-pitch-700 bg-pitch-850 px-3 py-1.5 text-slate-200 tabular-nums">
              <span className="text-slate-400">Extras</span>
              <strong className="text-white">{match.extras.total}</strong>
              <span className="text-slate-400">
                (W {match.extras.wides}, NB {match.extras.no_balls}, B {match.extras.byes}, LB{' '}
                {match.extras.leg_byes})
              </span>
            </div>
            {match.target_runs !== null && (
              <div className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-amber-200 tabular-nums">
                <Award className="h-3.5 w-3.5" aria-hidden="true" />
                Target <strong>{match.target_runs}</strong>
                {runsNeeded !== null && <span>· Need {runsNeeded}</span>}
              </div>
            )}
          </div>
        </div>

        {/* Batters & Bowler Panels */}
        <div className="grid gap-3 sm:grid-cols-2 lg:col-span-6">
          <div className="rounded-xl border border-pitch-700/80 bg-pitch-850/80 p-3.5">
            <div className="mb-2 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
              <Flame className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
              At the Crease
            </div>
            <div className="space-y-2.5 text-sm tabular-nums">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-semibold text-white">
                    {match.striker.name}{' '}
                    <span className="text-emerald-400" aria-label="On strike">
                      *
                    </span>
                  </p>
                  <p className="text-[11px] text-slate-400">
                    4s: {match.striker.fours} · 6s: {match.striker.sixes} · SR{' '}
                    {formatStrikeRate(match.striker.runs, match.striker.balls)}
                  </p>
                </div>
                <span className="shrink-0 font-bold text-white">
                  {match.striker.runs}
                  <span className="text-xs font-normal text-slate-400">
                    ({match.striker.balls})
                  </span>
                </span>
              </div>

              <div className="flex items-center justify-between gap-2 border-t border-pitch-700/60 pt-2">
                <div className="min-w-0">
                  <p className="truncate font-medium text-slate-200">
                    {match.non_striker.name}
                  </p>
                  <p className="text-[11px] text-slate-400">
                    4s: {match.non_striker.fours} · 6s: {match.non_striker.sixes} · SR{' '}
                    {formatStrikeRate(match.non_striker.runs, match.non_striker.balls)}
                  </p>
                </div>
                <span className="shrink-0 font-semibold text-slate-200">
                  {match.non_striker.runs}
                  <span className="text-xs font-normal text-slate-400">
                    ({match.non_striker.balls})
                  </span>
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-pitch-700/80 bg-pitch-850/80 p-3.5">
            <div>
              <div className="mb-2 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                <Crosshair className="h-3.5 w-3.5 text-sky-400" aria-hidden="true" />
                Current Bowler
              </div>
              <p className="truncate text-sm font-semibold text-white">
                {match.current_bowler.name}
              </p>
              <p className="mt-1 text-lg font-bold text-sky-300 tabular-nums">
                {match.current_bowler.wickets}–{match.current_bowler.runs_conceded}
                <span className="ml-2 text-xs font-medium text-slate-400">
                  ({match.current_bowler.overs} ov)
                </span>
              </p>
            </div>

            <div className="mt-3 border-t border-pitch-700/60 pt-2 text-xs text-slate-400 tabular-nums">
              Current Over #{activeOverNumber}:{' '}
              <strong className="text-slate-100">{currentOverRuns} runs</strong> (
              {currentOverBalls.length} ball{currentOverBalls.length === 1 ? '' : 's'})
            </div>
          </div>
        </div>
      </div>

      {/* Recent Deliveries Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-pitch-700/80 bg-pitch-950/60 px-5 py-3">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Recent Deliveries
        </span>
        {recentBalls.length === 0 ? (
          <span className="text-xs text-slate-500">Waiting for first delivery...</span>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            {recentBalls.map((ball) => (
              <BallPill key={ball.id} ball={ball} size="sm" />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
