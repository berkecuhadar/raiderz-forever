import React, { useEffect, useRef, useState } from 'react';
import {
  type CharacterData,
  type EquippedItem,
  type LeaderboardEntry,
  type RankingSummary,
  type ScoreBreakdown as BreakdownData,
  getLeaderboard,
} from '../api/client';
import { routeToHash } from '../route';
import { Logo } from './Logo';
import { ScoreBreakdown } from './ScoreBreakdown';
import { ScoreHistory } from './ScoreHistory';
import { useI18n } from '../i18n/I18nContext';
import { type TranslationDictionary } from '../i18n/translations';
import { LanguageSwitcher } from './LanguageSwitcher';

interface ArmoryViewProps {
  character: CharacterData;
  rankings: RankingSummary;
  breakdown?: BreakdownData;
  refreshing?: boolean;
  error?: string | null;
  patchVersion?: string;
  onRefresh: () => void;
  onChangeCharacter: () => void;
  onSelectPlayer: (firstName: string, lastName: string) => void;
  onCompare: (firstName: string, lastName: string) => void;
}

const LEFT_SLOTS = ['HEAD', 'NECK', 'SHOULDER', 'BACK', 'CHEST', 'SHIRT', 'TABARD', 'WRIST'];
const RIGHT_SLOTS = [
  'HANDS',
  'WAIST',
  'LEGS',
  'FEET',
  'FINGER_1',
  'FINGER_2',
  'TRINKET_1',
  'TRINKET_2',
];
const WEAPON_SLOTS = ['MAIN_HAND', 'OFF_HAND', 'RANGED', 'AMMO'];

const ATLAS_URL = 'https://assets-bwa.worldofwarcraft.blizzard.com/55d306a87160872f515d.png';
const ICON_SIZE = 47;

export const SLOT_ATLAS_INDEX: Record<string, number> = {
  HEAD: 0,
  NECK: 1,
  SHOULDER: 2,
  BACK: 3,
  CHEST: 3,
  SHIRT: 5,
  TABARD: 4,
  WRIST: 6,
  HANDS: 7,
  WAIST: 8,
  LEGS: 9,
  FEET: 10,
  FINGER_1: 11,
  FINGER_2: 11,
  TRINKET_1: 12,
  TRINKET_2: 12,
  MAIN_HAND: 13,
  OFF_HAND: 14,
  RANGED: 15,
  AMMO: 16,
};

interface SlotAtlasIconProps {
  index: number;
  axis?: 'horizontal' | 'vertical';
  alt: string;
}

const SlotAtlasIcon: React.FC<SlotAtlasIconProps> = ({
  index,
  axis = 'vertical',
  alt,
}) => {
  const offset = -(Math.max(0, index) * ICON_SIZE);
  const bgPosition = axis === 'horizontal' ? `${offset}px 0px` : `0px ${offset}px`;

  return (
    <span
      role="img"
      aria-label={alt}
      className="slot-atlas-filler"
      style={{
        width: `${ICON_SIZE}px`,
        height: `${ICON_SIZE}px`,
        backgroundImage: `url(${ATLAS_URL})`,
        backgroundPosition: bgPosition,
        backgroundRepeat: 'no-repeat',
      }}
    />
  );
};

type ScopeMode = 'global' | 'guild';
type FilterMode = 'all' | 'role' | 'class' | 'spec';

function readStatValue(raw: unknown): string | number {
  if (raw === null || raw === undefined) return '-';
  if (typeof raw === 'number' || typeof raw === 'string') return raw;
  if (typeof raw === 'object' && 'effective' in raw) {
    const eff = (raw as { effective?: unknown }).effective;
    if (eff !== null && eff !== undefined) {
      return typeof eff === 'number' || typeof eff === 'string' ? eff : String(eff);
    }
  }
  return '-';
}

function formatMinutesAgo(
  updatedAt: number | string | null | undefined,
  t: TranslationDictionary,
): string {
  if (!updatedAt) return t.common.unknown;
  const ts = typeof updatedAt === 'string' ? Number(updatedAt) : updatedAt;
  if (!Number.isFinite(ts) || ts <= 0) return t.common.unknown;
  const ms = ts < 1e12 ? ts * 1000 : ts;
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 1) return t.freshness.justNow;
  if (diffMin === 1) return t.freshness.oneMinuteAgo;
  if (diffMin < 60) return t.freshness.minutesAgo(diffMin);
  const hours = Math.floor(diffMin / 60);
  const remMin = diffMin % 60;
  return remMin > 0 ? t.freshness.hoursMinutesAgo(hours, remMin) : t.freshness.hoursAgo(hours);
}

function formatItemStats(stats: unknown): string[] {
  if (!Array.isArray(stats)) return [];
  return stats
    .map((st) => {
      if (!st || typeof st !== 'object') return null;
      const obj = st as Record<string, unknown>;
      const label =
        (typeof obj.display === 'object' && obj.display && 'display_string' in obj.display
          ? String((obj.display as { display_string?: unknown }).display_string || '')
          : '') ||
        String(obj.name || obj.type || '');
      const val = obj.value;
      if (label && label.includes('+')) return label;
      if (label && val !== undefined && val !== null) return `+${String(val)} ${label}`;
      return label || null;
    })
    .filter((x): x is string => Boolean(x))
    .slice(0, 6);
}

export const ArmoryView: React.FC<ArmoryViewProps> = ({
  character,
  rankings,
  breakdown,
  refreshing = false,
  error = null,
  patchVersion = '1.60.1.71346',
  onRefresh,
  onChangeCharacter,
  onSelectPlayer,
  onCompare,
}) => {
  const { t } = useI18n();
  const [scope, setScope] = useState<ScopeMode>('global');
  const [filter, setFilter] = useState<FilterMode>('all');
  const [players, setPlayers] = useState<LeaderboardEntry[]>([]);
  const [boardRank, setBoardRank] = useState<number | null>(null);
  const [boardTotal, setBoardTotal] = useState<number | null>(null);
  const [loadingBoard, setLoadingBoard] = useState(false);
  const [hoveredItem, setHoveredItem] = useState<EquippedItem | null>(null);
  const [tooltipPlacement, setTooltipPlacement] = useState<'above' | 'below'>('above');
  const [showCalcTooltip, setShowCalcTooltip] = useState(false);
  const [sameRuleset, setSameRuleset] = useState(true);
  const [copied, setCopied] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [otherFirst, setOtherFirst] = useState('');
  const [otherLast, setOtherLast] = useState('');

  const rulesetKey = character.ruleset_name?.trim().toLowerCase() || undefined;

  const boardContainerRef = useRef<HTMLDivElement | null>(null);
  const pinnedRowRef = useRef<HTMLDivElement | null>(null);

  const slotMap = new Map<string, EquippedItem>();
  character.equipment.forEach((item) => {
    if (item.slot) slotMap.set(item.slot, item);
  });

  useEffect(() => {
    if (scope === 'guild' && !character.guild_slug) {
      setScope('global');
    }
    if (filter === 'spec' && !character.spec_name) {
      setFilter('all');
    }
  }, [character.slug, character.guild_slug, character.spec_name, scope, filter]);

  useEffect(() => {
    let mounted = true;
    setLoadingBoard(true);

    getLeaderboard({
      region: character.region,
      guildSlug: scope === 'guild' && character.guild_slug ? character.guild_slug : undefined,
      role: filter === 'role' ? character.role : undefined,
      classId: filter === 'class' ? character.class_id : undefined,
      specName: filter === 'spec' && character.spec_name ? character.spec_name : undefined,
      characterSlug: character.slug,
      ruleset: sameRuleset ? rulesetKey : undefined,
    })
      .then((res) => {
        if (!mounted) return;
        setPlayers(res.players);
        setBoardRank(res.rank);
        setBoardTotal(res.total);
      })
      .catch(() => {
        if (!mounted) return;
        setPlayers([]);
        setBoardRank(null);
        setBoardTotal(null);
      })
      .finally(() => {
        if (mounted) setLoadingBoard(false);
      });

    return () => {
      mounted = false;
    };
  }, [
    character.slug,
    character.region,
    character.guild_slug,
    character.role,
    character.class_id,
    character.spec_name,
    scope,
    filter,
    sameRuleset,
    rulesetKey,
  ]);

  const isGuildScope = scope === 'guild' && Boolean(character.guild_slug);
  const foundIdx = players.findIndex((p) => p.slug === character.slug);

  const fallbackRank = isGuildScope
    ? (rankings.guild?.rank ?? (foundIdx >= 0 ? foundIdx + 1 : 0))
    : (rankings.global.rank || (foundIdx >= 0 ? foundIdx + 1 : 0));

  const fallbackTotal = isGuildScope
    ? (rankings.guild?.total ?? players.length)
    : rankings.global.total;

  const currentRank =
    boardRank !== null && boardRank > 0
      ? boardRank
      : foundIdx >= 0
        ? foundIdx + 1
        : filter === 'all'
          ? fallbackRank
          : 0;

  const currentTotal =
    boardTotal !== null && boardTotal >= 0
      ? boardTotal
      : filter === 'all'
        ? fallbackTotal
        : players.length;

  const isOutsideDisplayedList =
    !loadingBoard && players.length > 0 && foundIdx === -1 && currentRank > 0;

  const handleQuickJumpToRank = () => {
    if (foundIdx >= 0 && boardContainerRef.current) {
      const targetRow = boardContainerRef.current.querySelector<HTMLElement>(
        `[data-player-slug="${CSS.escape(character.slug)}"]`,
      );
      targetRow?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    pinnedRowRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const scopeBaseTitle =
    isGuildScope && character.guild_name
      ? t.ranking.guildScope(character.guild_name)
      : t.ranking.globalScope;

  const filterBadgeText =
    filter === 'role'
      ? ` • ${character.role}`
      : filter === 'class'
        ? ` • ${character.class_name}`
        : filter === 'spec' && character.spec_name
          ? ` • ${character.spec_name}`
          : '';

  const stats = character.statistics || {};
  const powerLabel =
    typeof stats.power_type === 'object' && stats.power_type && 'name' in stats.power_type
      ? String((stats.power_type as { name?: unknown }).name || t.common.defaultPowerLabel)
      : t.common.defaultPowerLabel;

  const freshnessText = formatMinutesAgo(character.updated_at, t);

  const specStanding = rankings.spec;
  const specStandingText =
    specStanding && specStanding.percentile !== null && character.spec_name
      ? t.ranking.specStanding(
          Math.round(specStanding.percentile),
          specStanding.total,
          `${character.spec_name} ${character.class_name}`,
        )
      : null;

  const copyLink = () => {
    const hash = routeToHash({
      region: character.region,
      firstName: character.first_name,
      lastName: character.last_name,
    });
    const url = `${window.location.origin}${window.location.pathname}${hash}`;
    void navigator.clipboard
      .writeText(url)
      .then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1800);
      })
      .catch(() => undefined);
  };

  const renderGearSlot = (slotKey: string) => {
    const item = slotMap.get(slotKey);
    const qualityLower = (item?.quality || t.common.defaultQuality).toLowerCase();
    const qualityClass = item?.quality ? `q-${qualityLower}` : 'q-empty';
    const atlasIdx = SLOT_ATLAS_INDEX[slotKey];
    const hasAtlasFiller = !item && typeof atlasIdx === 'number' && atlasIdx >= 0;
    const itemStats = item ? formatItemStats(item.stats) : [];

    return (
      <div
        key={slotKey}
        className={`slot-card ${qualityClass} ${!item ? 'slot-unequipped' : ''}`}
        onMouseEnter={(e) => {
          if (!item) return;
          const rect = e.currentTarget.getBoundingClientRect();
          setTooltipPlacement(rect.top < 220 ? 'below' : 'above');
          setHoveredItem(item);
        }}
        onMouseLeave={() => setHoveredItem((curr) => (curr === item ? null : curr))}
      >
        {item?.iconUrl ? (
          <img
            src={item.iconUrl}
            alt={item.name || slotKey}
            className="slot-icon"
            onError={(e) => {
              e.currentTarget.style.display = 'none';
            }}
          />
        ) : hasAtlasFiller ? (
          <SlotAtlasIcon
            index={atlasIdx}
            axis="vertical"
            alt={`${slotKey} ${t.common.emptySlotSuffix}`}
          />
        ) : (
          <div className="slot-empty">{slotKey.slice(0, 2)}</div>
        )}

        <div className="slot-meta">
          <span className="slot-title">{item?.name || ''}</span>
          {typeof item?.weaponDps === 'number' && (
            <span className="slot-dps">{item.weaponDps.toFixed(1)} DPS</span>
          )}
          {item?.enchantments?.[0]?.display_string && (
            <span className="slot-sub">{item.enchantments[0].display_string}</span>
          )}
        </div>

        {hoveredItem === item && item && (
          <div className={`item-hover-tooltip placement-${tooltipPlacement}`}>
            <div className="tt-header">
              <strong className={`tt-item-name tt-q-${qualityLower}`}>
                {item.name}
              </strong>
              <span className="tt-rarity">
                {t.common.rarityPrefix}: {(item.quality || t.common.defaultQuality).toUpperCase()}
              </span>
            </div>
            {typeof item.itemLevel === 'number' && (
              <div className="tt-ilvl">
                {t.score.itemLevel} {item.itemLevel}
              </div>
            )}
            <div className="tt-slot">
              <span>{item.slotName || slotKey}</span>
              {item.itemType && <span>{item.itemType}</span>}
            </div>
            {typeof item.weaponDps === 'number' && (
              <div className="tt-weapon">
                <div>
                  <span>{item.weaponDamage ?? ''}</span>
                  {typeof item.weaponSpeed === 'number' && <span>{item.weaponSpeed.toFixed(2)}s</span>}
                </div>
                <strong>
                  {item.weaponDps.toFixed(1)} {t.score.statNames.weapon_dps}
                </strong>
              </div>
            )}
            {itemStats.length > 0 && (
              <ul className="tt-stats">
                {itemStats.map((line, idx) => (
                  <li key={idx}>{line}</li>
                ))}
              </ul>
            )}
            {item.enchantments && item.enchantments.length > 0 && (
              <div className="tt-enchant">
                {item.enchantments.map((e, i) => (
                  <div key={i}>{e.display_string}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="armory-page">
      <div className="armory-layout">
        <section className="armory-main">
          <header className="armory-top">
            <div className="identity">
              {character.avatar_url && (
                <img src={character.avatar_url} alt={character.first_name} className="avatar-img" />
              )}
              <div>
                <div className="name-line">
                  <h2>
                    {character.first_name} {character.last_name}
                  </h2>
                  <span className="badge-region">
                    {character.region.toUpperCase()} • {character.ruleset_name || t.common.defaultRuleset}
                  </span>
                  <span className="freshness-badge">{freshnessText}</span>
                </div>
                <div className="detail-line">
                  {character.class_icon_url && (
                    <img
                      src={character.class_icon_url}
                      alt={character.class_name}
                      className="icon-sm"
                    />
                  )}
                  <span>
                    {t.character.levelPrefix} {character.level} {character.race_name}{' '}
                    {character.class_name}
                    {character.spec_name ? ` (${character.spec_name})` : ''}
                  </span>
                  {character.guild_name && (
                    <span className="guild-label">&lt;{character.guild_name}&gt;</span>
                  )}
                </div>
              </div>
            </div>

            <div className="header-actions">
              <LanguageSwitcher />
              <button
                type="button"
                className="btn-outline"
                aria-expanded={compareOpen}
                onClick={() => setCompareOpen((open) => !open)}
              >
                {t.compare.button}
              </button>
              <button type="button" className="btn-outline" onClick={copyLink} aria-live="polite">
                {copied ? t.character.linkCopied : t.character.copyLink}
              </button>
              <button
                type="button"
                className="btn-outline"
                onClick={onRefresh}
                disabled={refreshing}
              >
                {refreshing ? t.character.refreshingButton : t.character.refreshButton}
              </button>
              <button type="button" className="btn-outline" onClick={onChangeCharacter}>
                {t.character.changeCharacterButton}
              </button>
            </div>
          </header>

          {compareOpen && (
            <form
              className="compare-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (otherFirst.trim() && otherLast.trim()) {
                  onCompare(otherFirst.trim(), otherLast.trim());
                }
              }}
            >
              <span className="muted">{t.compare.formHint(character.region.toUpperCase())}</span>
              <input
                type="text"
                value={otherFirst}
                onChange={(e) => setOtherFirst(e.target.value)}
                placeholder={t.selectCharacter.firstNamePlaceholder}
                aria-label={t.selectCharacter.firstNameLabel}
                maxLength={24}
                autoComplete="off"
                autoFocus
                required
              />
              <input
                type="text"
                value={otherLast}
                onChange={(e) => setOtherLast(e.target.value)}
                placeholder={t.selectCharacter.lastNamePlaceholder}
                aria-label={t.selectCharacter.lastNameLabel}
                maxLength={24}
                autoComplete="off"
                required
              />
              <button type="submit" className="btn-primary">
                {t.compare.go}
              </button>
            </form>
          )}

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <div className="armory-grid">
            <div className="slot-col">{LEFT_SLOTS.map(renderGearSlot)}</div>

            <div className="center-stage">
              {character.render_url ? (
                <img src={character.render_url} alt={character.first_name} className="render-img" />
              ) : (
                <div className="render-empty">{t.character.noRender}</div>
              )}

              <div className="weapon-grid">{WEAPON_SLOTS.map(renderGearSlot)}</div>

              <div className="stat-cards">
                <div className="stat-item">
                  <span>{t.stats.health}</span>
                  <strong>{readStatValue(stats.health)}</strong>
                </div>
                <div className="stat-item">
                  <span>{powerLabel}</span>
                  <strong>{readStatValue(stats.power)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.strength}</span>
                  <strong>{readStatValue(stats.strength)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.agility}</span>
                  <strong>{readStatValue(stats.agility)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.stamina}</span>
                  <strong>{readStatValue(stats.stamina)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.intellect}</span>
                  <strong>{readStatValue(stats.intellect)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.attackPower}</span>
                  <strong>{readStatValue(stats.ranged_attack_power || stats.attack_power)}</strong>
                </div>
                <div className="stat-item">
                  <span>{t.stats.spellPower}</span>
                  <strong>{readStatValue(stats.spell_power)}</strong>
                </div>
              </div>
            </div>

            <div className="slot-col">{RIGHT_SLOTS.map(renderGearSlot)}</div>
          </div>

          {breakdown && <ScoreBreakdown breakdown={breakdown} />}
        </section>

        <aside className="rank-sidebar">
          <div className="rank-banner">
            <div className="rank-banner-top">
              <span className="rank-scope">
                {scopeBaseTitle}
                {filterBadgeText}
              </span>
              {currentRank > 0 && (
                <button
                  type="button"
                  className="rank-jump-pill"
                  onClick={handleQuickJumpToRank}
                  title={`#${currentRank}`}
                >
                  #{currentRank} ↓
                </button>
              )}
            </div>
            <div className="rank-headline">
              {isGuildScope ? (
                t.ranking.guildRosterHeadline(currentRank, currentTotal)
              ) : (
                <>
                  {t.ranking.headlinePrefix} <strong>#{currentRank}</strong>{' '}
                  {t.ranking.headlineMiddle} {currentTotal}
                </>
              )}
            </div>
            <div className="rank-score">
              {t.ranking.raiderzScoreLabel} <span>{character.raiderz_score.toFixed(1)}</span>
            </div>
            {specStandingText && <div className="rank-spec">{specStandingText}</div>}
          </div>

          <ScoreHistory
            region={character.region}
            slug={character.slug}
            version={character.updated_at}
          />

          <div className="seg-tabs">
            <button
              type="button"
              className={scope === 'global' ? 'seg active' : 'seg'}
              onClick={() => setScope('global')}
            >
              {t.ranking.tabs.global}
            </button>
            <button
              type="button"
              className={scope === 'guild' ? 'seg active' : 'seg'}
              onClick={() => setScope('guild')}
              disabled={!character.guild_slug}
            >
              {t.ranking.tabs.myGuild}
            </button>
          </div>

          <div className="seg-tabs four">
            <button
              type="button"
              className={filter === 'all' ? 'seg active' : 'seg'}
              onClick={() => setFilter('all')}
            >
              {t.ranking.tabs.all}
            </button>
            <button
              type="button"
              className={filter === 'role' ? 'seg active' : 'seg'}
              onClick={() => setFilter('role')}
            >
              {t.ranking.tabs.role}
            </button>
            <button
              type="button"
              className={filter === 'class' ? 'seg active' : 'seg'}
              onClick={() => setFilter('class')}
            >
              {t.ranking.tabs.class}
            </button>
            <button
              type="button"
              className={filter === 'spec' ? 'seg active' : 'seg'}
              onClick={() => setFilter('spec')}
              disabled={!character.spec_name}
            >
              {t.ranking.tabs.spec}
            </button>
          </div>

          {rulesetKey && (
            <label className="check-row">
              <input
                type="checkbox"
                checked={sameRuleset}
                onChange={(e) => setSameRuleset(e.target.checked)}
              />
              <span>{t.ranking.sameRuleset(character.ruleset_name ?? '')}</span>
            </label>
          )}

          <div className="board-container" ref={boardContainerRef}>
            {loadingBoard ? (
              <div className="board-msg">{t.common.loadingBoard}</div>
            ) : players.length === 0 ? (
              <div className="board-msg">{t.common.emptyBoard}</div>
            ) : (
              players.map((player, index) => {
                const active = player.slug === character.slug;
                return (
                  <div
                    key={player.id}
                    data-player-slug={player.slug}
                    className={`player-row ${active ? 'active-player' : ''}`}
                  >
                    <button
                      type="button"
                      className="row-main"
                      aria-current={active ? 'true' : undefined}
                      onClick={() => onSelectPlayer(player.first_name, player.last_name)}
                    >
                      <span className="p-rank">#{index + 1}</span>
                      {player.class_icon_url && (
                        <img src={player.class_icon_url} alt="" className="icon-sm" />
                      )}
                      <span className="p-info">
                        <strong>
                          {player.first_name} {player.last_name}
                        </strong>
                        <small>
                          {t.character.shortLevelPrefix} {player.level}{' '}
                          {player.spec_name || player.class_name}
                          {player.guild_name ? ` • <${player.guild_name}>` : ''}
                        </small>
                      </span>
                      <span className="p-score">{player.raiderz_score.toFixed(1)}</span>
                    </button>
                    {!active && (
                      <button
                        type="button"
                        className="row-action"
                        title={t.compare.withPlayer(player.first_name)}
                        aria-label={t.compare.withPlayer(`${player.first_name} ${player.last_name}`)}
                        onClick={() => onCompare(player.first_name, player.last_name)}
                      >
                        {t.compare.short}
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>

          {isOutsideDisplayedList && (
            <div ref={pinnedRowRef} className="pinned-rank-wrapper">
              <div className="pinned-rank-divider">
                <span>•••</span>
                <small>{t.ranking.pinnedYourRankLabel}</small>
                <span>•••</span>
              </div>
              <div className="player-row active-player pinned-player-row">
                <span className="p-rank">#{currentRank}</span>
                {character.class_icon_url && (
                  <img
                    src={character.class_icon_url}
                    alt={character.class_name}
                    className="icon-sm"
                  />
                )}
                <div className="p-info">
                  <strong>
                    {character.first_name} {character.last_name}
                  </strong>
                  <small>
                    {t.character.shortLevelPrefix} {character.level}{' '}
                    {character.spec_name || character.class_name}
                    {character.guild_name ? ` • <${character.guild_name}>` : ''}
                  </small>
                </div>
                <span className="p-score">{character.raiderz_score.toFixed(1)}</span>
              </div>
            </div>
          )}
        </aside>
      </div>

      <footer className="raiderz-footer">
        <div className="footer-left">
          <Logo size={20} />
          <span>{t.brand.armoryTitle}</span>
          <span>•</span>
          <span>
            {t.footer.patchLabel}: {patchVersion}
          </span>
        </div>

        <div
          className="footer-right how-to-calc-wrap"
          onMouseEnter={() => setShowCalcTooltip(true)}
          onMouseLeave={() => setShowCalcTooltip(false)}
        >
          <span className="how-to-calc-trigger">{t.footer.howToCalculate}</span>
          {showCalcTooltip && (
            <div className="calc-hover-tooltip">
              <strong>{t.footer.formulaTitle}</strong>
              <p>{t.footer.formulaText}</p>
              <small>{t.footer.formulaDescription}</small>
            </div>
          )}
        </div>
      </footer>
    </div>
  );
};