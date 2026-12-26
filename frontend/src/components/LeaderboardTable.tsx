import { Trophy } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import type { LeaderboardEntry } from '../types/api';
import { EmptyPanel } from './StatePanels';

export function LeaderboardTable({
  entries,
  title = 'Leaderboard',
  compact = false,
}: {
  entries: LeaderboardEntry[];
  title?: string;
  compact?: boolean;
}) {
  const { user } = useAuth();
  const visible = compact ? entries.slice(0, 8) : entries;

  return (
    <section aria-label={title} className="card-surface overflow-hidden">
      <div className="flex items-center justify-between gap-2 border-b border-pitch-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Trophy className="h-4 w-4 text-amber-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">{title}</h2>
        </div>
        <span className="text-xs text-slate-400 tabular-nums">{entries.length} ranked</span>
      </div>

      {visible.length === 0 ? (
        <div className="p-5">
          <EmptyPanel
            title="No settled scores yet"
            description="Submit a prediction before an over starts. Points appear automatically after each completed over."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-pitch-800 bg-pitch-950/40 text-[11px] uppercase tracking-wider text-slate-400">
                <th className="px-4 py-2.5 font-semibold">Rank</th>
                <th className="px-4 py-2.5 font-semibold">Fan</th>
                <th className="px-4 py-2.5 text-right font-semibold">Exact</th>
                <th className="px-4 py-2.5 text-right font-semibold">Adj.</th>
                <th className="px-4 py-2.5 text-right font-semibold">Pts</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-pitch-800/80 tabular-nums">
              {visible.map((entry) => {
                const isMe = user?.id === entry.user_id;
                return (
                  <tr
                    key={entry.user_id}
                    className={
                      isMe ? 'bg-emerald-500/10 text-white' : 'text-slate-200 hover:bg-pitch-850/60'
                    }
                  >
                    <td className="px-4 py-2.5 font-bold">
                      <span
                        className={
                          entry.rank === 1
                            ? 'text-amber-400'
                            : entry.rank === 2
                              ? 'text-slate-300'
                              : entry.rank === 3
                                ? 'text-orange-400'
                                : 'text-slate-400'
                        }
                      >
                        #{entry.rank}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-medium">
                      {entry.name}
                      {isMe && (
                        <span className="ml-2 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-bold uppercase text-emerald-300">
                          You
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right text-slate-300">{entry.exact_hits}</td>
                    <td className="px-4 py-2.5 text-right text-slate-400">{entry.adjacent_hits}</td>
                    <td className="px-4 py-2.5 text-right font-extrabold text-emerald-300">
                      {entry.points}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
