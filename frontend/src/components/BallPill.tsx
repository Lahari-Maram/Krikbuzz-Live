import { ballToneClass, formatBallBadge } from '../lib/cricket';
import type { BallResponse } from '../types/api';

export function BallPill({
  ball,
  size = 'md',
}: {
  ball: BallResponse;
  size?: 'sm' | 'md';
}) {
  const label = formatBallBadge(ball);
  const sizeClass =
    size === 'sm'
      ? 'min-w-[2.1rem] h-7 px-2 text-xs'
      : 'min-w-[2.6rem] h-9 px-2.5 text-sm';

  return (
    <span
      title={`Over ${ball.over_number - 1}.${ball.ball_in_over} — ${ball.batter} vs ${ball.bowler} (${ball.total_runs_on_ball} run${ball.total_runs_on_ball === 1 ? '' : 's'})`}
      className={`inline-flex items-center justify-center rounded-lg border font-bold tabular-nums tracking-tight ${sizeClass} ${ballToneClass(ball)}`}
    >
      {label}
    </span>
  );
}
