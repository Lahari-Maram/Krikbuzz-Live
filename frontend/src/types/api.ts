export type UserRole = 'fan' | 'admin';

export interface UserResponse {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  user: UserResponse;
}

export type ExtrasType = 'WD' | 'NB' | 'B' | 'LB';

export interface BallResponse {
  id: string;
  match_id: string;
  seq: number;
  match_round: number;
  innings: number;
  over_number: number;
  ball_in_over: number;
  is_legal: boolean;
  batter: string;
  bowler: string;
  runs_off_bat: number;
  extras_type: ExtrasType | null;
  extras_runs: number;
  total_runs_on_ball: number;
  is_wicket: boolean;
  dismissal_type: string | null;
  dismissed_batter: string | null;
  created_at: string;
}

export interface BallsListResponse {
  balls: BallResponse[];
}

export interface ExtrasBreakdown {
  wides: number;
  no_balls: number;
  byes: number;
  leg_byes: number;
  total: number;
}

export interface BatterStats {
  name: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
}

export interface BowlerStats {
  name: string;
  overs: string;
  legal_balls: number;
  runs_conceded: number;
  wickets: number;
}

export interface MatchSummaryResponse {
  id: string;
  title: string;
  team_a: string;
  team_b: string;
  batting_team: string;
  bowling_team: string;
  status: 'live' | 'paused' | 'completed';
  match_round: number;
  innings: number;
  max_overs: number;
  total_runs: number;
  total_wickets: number;
  legal_balls: number;
  overs: string;
  run_rate: number;
  target_runs: number | null;
  last_seq: number;
  extras: ExtrasBreakdown;
  striker: BatterStats;
  non_striker: BatterStats;
  current_bowler: BowlerStats;
  recent_balls: BallResponse[];
  updated_at: string;
}

export interface MatchesListResponse {
  matches: MatchSummaryResponse[];
}

export interface SimulateResponse {
  ball: BallResponse;
  match: MatchSummaryResponse;
}

export type PredictionBucket = '0-5' | '6-10' | '11+';

export interface PredictionCreateRequest {
  innings: 1 | 2;
  over: number;
  bucket: PredictionBucket;
}

export interface PredictionResponse {
  id: string;
  match_id: string;
  user_id: string;
  match_round: number;
  innings: number;
  over: number;
  bucket: PredictionBucket;
  actual_runs: number | null;
  points: number | null;
  status: 'pending' | 'settled' | 'void';
  created_at: string;
  settled_at: string | null;
}

export interface LeaderboardEntry {
  rank: number;
  user_id: string;
  name: string;
  points: number;
  exact_hits: number;
  adjacent_hits: number;
  settled_predictions: number;
}

export interface LeaderboardResponse {
  match_id: string | null;
  leaderboard: LeaderboardEntry[];
}

export interface ChatMessageResponse {
  id: string;
  match_id: string;
  user_id: string;
  user_name: string;
  text: string;
  created_at: string;
}

export interface ChatHistoryResponse {
  messages: ChatMessageResponse[];
}

export type CommentarySource = 'gemini' | 'fallback' | 'unavailable';

export interface BallCommentaryResponse {
  id: string;
  match_id: string;
  ball_id: string;
  seq: number;
  text: string;
  source: CommentarySource;
  created_at: string;
}

export interface CommentaryListResponse {
  commentary: BallCommentaryResponse[];
}

export interface AskMatchResponse {
  answer: string;
}

export type WsBallEvent = {
  type: 'ball';
  seq: number;
  ball: BallResponse;
};

export type WsCommentaryEvent = {
  type: 'commentary';
  seq: number;
  match_id: string;
  commentary: BallCommentaryResponse;
};

export type WsChatEvent = {
  type: 'chat';
  message: ChatMessageResponse;
};

export type WsIncomingEvent = WsBallEvent | WsCommentaryEvent | WsChatEvent;

export type ConnectionState = 'connecting' | 'live' | 'reconnecting' | 'offline';
