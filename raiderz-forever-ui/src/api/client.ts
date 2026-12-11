const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:4000').replace(
  /\/+$/,
  '',
);

export interface EquippedItem {
  slot: string;
  slotName?: string;
  name: string;
  quality?: string;
  itemLevel?: number | null;
  inventoryType?: string | null;
  /** Tooltip type line, e.g. "Two-Hand Polearm" or "Shield". */
  itemType?: string | null;
  weaponDps?: number | null;
  weaponSpeed?: number | null;
  weaponDamage?: string | null;
  iconUrl?: string | null;
  stats?: unknown[];
  enchantments?: { display_string?: string }[];
}

export interface CharacterData {
  id: number;
  region: string;
  ruleset_id?: number | null;
  ruleset_name?: string | null;
  slug: string;
  first_name: string;
  last_name: string;
  level: number;
  faction?: string;
  race_name: string;
  class_id: number;
  class_name: string;
  class_icon_url?: string | null;
  spec_name?: string | null;
  spec_icon_url?: string | null;
  role: string;
  avatar_url?: string | null;
  render_url?: string | null;
  guild_id?: number | null;
  guild_name?: string | null;
  guild_slug?: string | null;
  raiderz_score: number;
  equipment: EquippedItem[];
  statistics: Record<string, unknown>;
  updated_at?: number | string | null;
}

export interface RankScopeSummary {
  rank: number;
  total: number;
}

export interface SpecStanding {
  total: number;
  /** Share of the other characters of the same spec that score lower (0-100). */
  percentile: number | null;
}

export interface RankingSummary {
  global: RankScopeSummary;
  guild?: RankScopeSummary | null;
  spec?: SpecStanding | null;
}

export interface BreakdownStat {
  id: string;
  value: number | null;
  target: number;
  ratio: number | null;
  weight: number;
  points: number;
  available: boolean;
}

export type WeaponSetup = 'two_hand' | 'dual_wield' | 'one_hand' | 'ranged';

export interface BreakdownCap {
  id: string;
  value: number | null;
  cap: number;
  /** Fraction of damage / survival kept; 1 means the cap is met. */
  factor: number;
  short: number;
}

export interface ScoreBreakdown {
  modelVersion: number;
  patch: string;
  role: string;
  specKey: string | null;
  specMatched: boolean;
  score: number;
  levelFactor: number;
  capEfficiency: number;
  lostToCaps: number;
  statsAvailable: boolean;
  stats: BreakdownStat[];
  caps: BreakdownCap[];
  weapon?: { setup: WeaponSetup | null; dps: number | null };
  gear: {
    ratio: number;
    points: number;
    avgIlvl: number;
    enchantCoverage: number;
    estimated: boolean;
    /** Items whose level could not be fetched and was estimated from quality. */
    estimatedItems: number;
    equippedSlots: number;
  };
}

export interface CharacterApiResponse {
  character: CharacterData;
  rankings: RankingSummary;
  breakdown?: ScoreBreakdown;
}

export interface HistoryPoint {
  ts: number;
  score: number;
  level: number;
}

export interface LeaderboardEntry {
  id: number;
  slug: string;
  first_name: string;
  last_name: string;
  level: number;
  faction?: string;
  race_name: string;
  class_id: number;
  class_name: string;
  class_icon_url?: string | null;
  spec_name?: string | null;
  role: string;
  avatar_url?: string | null;
  guild_name?: string | null;
  guild_slug?: string | null;
  raiderz_score: number;
}

export interface LeaderboardResponse {
  players: LeaderboardEntry[];
  rank: number;
  total: number;
}

export interface CharacterQueryParams {
  region: string;
  firstName: string;
  lastName: string;
  forceRefresh?: boolean;
}

export interface LeaderboardQueryParams {
  region: string;
  guildSlug?: string;
  role?: string;
  classId?: number;
  specName?: string;
  characterSlug?: string;
  ruleset?: string;
}

async function failureMessage(res: Response, fallback: string): Promise<string> {
  if (res.status === 429) return 'Too many requests, please wait a moment.';
  try {
    const body = await res.json();
    if (body && typeof body.detail === 'string') return body.detail;
  } catch {
    // body was not JSON
  }
  return `${fallback} (${res.status})`;
}

export async function getCharacterProfile(
  params: CharacterQueryParams,
): Promise<CharacterApiResponse> {
  const query = new URLSearchParams({
    region: params.region,
    firstName: params.firstName,
    lastName: params.lastName,
  });
  if (params.forceRefresh) query.set('forceRefresh', 'true');

  const res = await fetch(`${API_BASE_URL}/api/forever/character?${query.toString()}`);
  if (!res.ok) throw new Error(await failureMessage(res, 'Character request failed'));
  return res.json();
}

export interface ApiMeta {
  patch: string;
}

export async function getMeta(): Promise<ApiMeta> {
  const res = await fetch(`${API_BASE_URL}/api/forever/meta`);
  if (!res.ok) throw new Error(`Meta request failed (${res.status})`);
  return res.json();
}

export async function getLeaderboard(
  params: LeaderboardQueryParams,
): Promise<LeaderboardResponse> {
  const query = new URLSearchParams();
  query.set('region', params.region);
  if (params.guildSlug) query.set('guildSlug', params.guildSlug);
  if (params.role) query.set('role', params.role);
  if (params.classId !== undefined) query.set('classId', String(params.classId));
  if (params.specName) query.set('specName', params.specName);
  if (params.characterSlug) query.set('characterSlug', params.characterSlug);
  if (params.ruleset) query.set('ruleset', params.ruleset);

  const res = await fetch(`${API_BASE_URL}/api/forever/leaderboard?${query.toString()}`);
  if (!res.ok) throw new Error(await failureMessage(res, 'Leaderboard request failed'));
  return res.json();
}

export async function getScoreHistory(region: string, slug: string): Promise<HistoryPoint[]> {
  const query = new URLSearchParams({ region, slug });
  const res = await fetch(`${API_BASE_URL}/api/forever/history?${query.toString()}`);
  if (!res.ok) throw new Error(await failureMessage(res, 'History request failed'));
  const body = (await res.json()) as { points: HistoryPoint[] };
  return body.points;
}
