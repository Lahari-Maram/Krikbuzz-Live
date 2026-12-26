import { Bot, FileText, Mic } from 'lucide-react';
import { formatOverLabel, formatTime } from '../lib/cricket';
import type { BallCommentaryResponse, BallResponse } from '../types/api';
import { BallPill } from './BallPill';
import { EmptyPanel } from './StatePanels';

function CommentarySourceBadge({ source }: { source: BallCommentaryResponse['source'] }) {
  if (source === 'gemini') {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-sky-300">
        <Bot className="h-3 w-3" aria-hidden="true" />
        AI Commentary
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded bg-pitch-800 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
      <FileText className="h-3 w-3" aria-hidden="true" />
      {source === 'fallback' ? 'Factual Fallback' : 'AI Unavailable'}
    </span>
  );
}

export function BallTimeline({
  balls,
  commentaryBySeq,
  maxItems,
  title = 'Ball-by-Ball & Commentary',
}: {
  balls: BallResponse[];
  commentaryBySeq: Record<number, BallCommentaryResponse>;
  maxItems?: number;
  title?: string;
}) {
  const ordered = [...balls].reverse();
  const visible = typeof maxItems === 'number' ? ordered.slice(0, maxItems) : ordered;

  return (
    <section aria-label={title} className="card-surface flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-pitch-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <Mic className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">{title}</h2>
        </div>
        <span className="text-xs text-slate-400 tabular-nums">
          {balls.length} deliver{balls.length === 1 ? 'y' : 'ies'}
        </span>
      </div>

      <div className="max-h-[34rem] overflow-y-auto divide-y divide-pitch-800/90 px-5">
        {visible.length === 0 ? (
          <div className="py-6">
            <EmptyPanel
              title="No deliveries yet"
              description="As soon as the live simulator bowls the next delivery, ball details and commentary will appear here automatically."
            />
          </div>
        ) : (
          visible.map((ball) => {
            const commentary = commentaryBySeq[ball.seq];
            return (
              <article key={ball.id} className="flex items-start gap-3.5 py-3.5">
                <div className="flex shrink-0 flex-col items-center gap-1 pt-0.5">
                  <BallPill ball={ball} />
                  <span className="text-[11px] font-semibold text-slate-400 tabular-nums">
                    {formatOverLabel(ball)}
                  </span>
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-slate-100">
                      {ball.bowler} to {ball.batter}
                      {ball.is_wicket && (
                        <span className="ml-2 text-xs font-bold uppercase text-red-400">
                          OUT ({ball.dismissal_type?.replace('_', ' ') || 'wicket'})
                        </span>
                      )}
                    </p>
                    <span className="text-[11px] text-slate-500 tabular-nums">
                      #{ball.seq} · {formatTime(ball.created_at)}
                    </span>
                  </div>

                  <p className="mt-0.5 text-xs text-slate-400">
                    Innings {ball.innings} · {ball.total_runs_on_ball} run
                    {ball.total_runs_on_ball === 1 ? '' : 's'}
                    {ball.extras_type ? ` (${ball.extras_type} extra: ${ball.extras_runs})` : ''}
                    {!ball.is_legal ? ' · Extra delivery (not legal ball)' : ''}
                  </p>

                  {commentary ? (
                    <div className="mt-2 rounded-lg border border-pitch-700/70 bg-pitch-850/70 px-3 py-2">
                      <div className="mb-1 flex items-center justify-between gap-2">
                        <CommentarySourceBadge source={commentary.source} />
                      </div>
                      <p className="text-xs leading-relaxed text-slate-200">{commentary.text}</p>
                    </div>
                  ) : (
                    <p className="mt-1.5 text-[11px] italic text-slate-500">
                      Commentary not available yet for this delivery.
                    </p>
                  )}
                </div>
              </article>
            );
          })
        )}
      </div>
    </section>
  );
}
