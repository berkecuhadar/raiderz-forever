import React, { useEffect, useState } from 'react';
import {
  type CharacterApiResponse,
  type EquippedItem,
  getCharacterProfile,
} from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import { type CharacterName } from '../route';
import { LanguageSwitcher } from './LanguageSwitcher';
import { LoadingScreen } from './LoadingScreen';

interface CompareViewProps {
  region: string;
  a: CharacterName;
  b: CharacterName;
  onClose: () => void;
  onOpen: (who: CharacterName) => void;
}

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; failures: { name: string; message: string | null }[] }
  | { status: 'ready'; a: CharacterApiResponse; b: CharacterApiResponse };

const SLOT_ORDER = [
  'HEAD', 'NECK', 'SHOULDER', 'BACK', 'CHEST', 'WRIST', 'HANDS', 'WAIST', 'LEGS', 'FEET',
  'FINGER_1', 'FINGER_2', 'TRINKET_1', 'TRINKET_2', 'MAIN_HAND', 'OFF_HAND', 'RANGED',
];

type Side = 'a' | 'b' | null;

function leader(a: number | null | undefined, b: number | null | undefined): Side {
  if (typeof a !== 'number' || typeof b !== 'number' || a === b) return null;
  return a > b ? 'a' : 'b';
}

function num(value: number | null | undefined, digits = 0): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '–';
  return value.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

function signed(value: number | null, digits = 1): string {
  if (value === null || !Number.isFinite(value) || value === 0) return '–';
  return `${value > 0 ? '+' : '−'}${num(Math.abs(value), digits)}`;
}

function diff(a: number | null | undefined, b: number | null | undefined, digits = 1): string {
  if (typeof a !== 'number' || typeof b !== 'number') return '–';
  return signed(Math.round((a - b) * 10 ** digits) / 10 ** digits, digits);
}

const slotLabel = (slot: string, item?: EquippedItem) =>
  item?.slotName || slot.replace('_', ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

interface RowProps {
  label: React.ReactNode;
  a: React.ReactNode;
  b: React.ReactNode;
  delta?: string;
  lead?: Side;
}

const Row: React.FC<RowProps> = ({ label, a, b, delta, lead = null }) => (
  <tr>
    <th scope="row">{label}</th>
    <td className={lead === 'a' ? 'num lead' : 'num'}>{a}</td>
    <td className={lead === 'b' ? 'num lead' : 'num'}>{b}</td>
    <td className="num delta-col">{delta ?? ''}</td>
  </tr>
);

export const CompareView: React.FC<CompareViewProps> = ({ region, a, b, onClose, onOpen }) => {
  const { t } = useI18n();
  const c = t.compare;
  const [state, setState] = useState<LoadState>({ status: 'loading' });

  const { firstName: aFirst, lastName: aLast } = a;
  const { firstName: bFirst, lastName: bLast } = b;

  useEffect(() => {
    let active = true;
    const names = [
      { firstName: aFirst, lastName: aLast },
      { firstName: bFirst, lastName: bLast },
    ];
    Promise.allSettled(names.map((n) => getCharacterProfile({ region, ...n }))).then((results) => {
      if (!active) return;
      const [ra, rb] = results;
      if (ra.status === 'fulfilled' && rb.status === 'fulfilled') {
        setState({ status: 'ready', a: ra.value, b: rb.value });
        return;
      }
      setState({
        status: 'error',
        failures: results.flatMap((r, i) =>
          r.status === 'rejected'
            ? [{
                name: `${names[i].firstName} ${names[i].lastName}`,
                message: r.reason instanceof Error ? r.reason.message : null,
              }]
            : [],
        ),
      });
    });
    return () => {
      active = false;
    };
    // The parent remounts this component (key) for every new pair.
  }, [region, aFirst, aLast, bFirst, bLast]);

  if (state.status === 'loading') {
    return <LoadingScreen title={c.title} subtitle={c.loading} />;
  }

  const header = (
    <header className="cmp-top">
      <button type="button" className="btn-outline" onClick={onClose}>
        ← {c.back}
      </button>
      <h1>{c.title}</h1>
      <LanguageSwitcher />
    </header>
  );

  if (state.status === 'error') {
    return (
      <div className="cmp-page">
        {header}
        <div className="alert-error" role="alert">
          {state.failures.map((f) => (
            <div key={f.name}>{c.failed(f.name, f.message ?? t.character.loadError)}</div>
          ))}
        </div>
      </div>
    );
  }

  const [A, B] = [state.a, state.b];
  const ca = A.character;
  const cb = B.character;
  const ba = A.breakdown;
  const bb = B.breakdown;
  const scoreLead = leader(ca.raiderz_score, cb.raiderz_score);

  const gap = Math.abs(ca.raiderz_score - cb.raiderz_score);
  const lowest = Math.min(ca.raiderz_score, cb.raiderz_score);
  const leadName = scoreLead === 'a' ? ca.first_name : cb.first_name;
  const verdict =
    scoreLead === null
      ? c.tied
      : c.leads(leadName, num(gap, 1), lowest > 0 ? `+${num((gap / lowest) * 100, 1)}%` : '–');

  // Stats: every stat either character is scored on, in A's order then B's extras.
  const statIds: string[] = [];
  for (const s of [...(ba?.stats ?? []), ...(bb?.stats ?? [])]) {
    if (!statIds.includes(s.id)) statIds.push(s.id);
  }
  const statOf = (bd: typeof ba, id: string) => bd?.stats.find((s) => s.id === id && s.available);
  const statName = (id: string) => t.score.statNames[id] ?? id;

  const capIds: string[] = [];
  for (const s of [...(ba?.caps ?? []), ...(bb?.caps ?? [])]) {
    if (!capIds.includes(s.id)) capIds.push(s.id);
  }
  const capOf = (bd: typeof ba, id: string) => bd?.caps.find((x) => x.id === id);
  const capText = (cap: ReturnType<typeof capOf>) => {
    if (!cap) return '–';
    if (cap.value === null) return t.score.capUnknown;
    return cap.short <= 0 ? t.score.capMet : t.score.capShort(cap.value, cap.cap, Math.round((1 - cap.factor) * 1000) / 10);
  };

  const itemOf = (c2: typeof ca, slot: string) => c2.equipment.find((i) => i.slot === slot);
  const slots = SLOT_ORDER.filter((s) => itemOf(ca, s) || itemOf(cb, s));

  const itemCell = (item?: EquippedItem) =>
    item ? (
      <span className="cmp-item">
        <span className={`tt-q-${(item.quality || 'common').toLowerCase()}`}>{item.name}</span>
        <small>
          {[
            typeof item.itemLevel === 'number' ? `ilvl ${item.itemLevel}` : '',
            typeof item.weaponDps === 'number' ? `${item.weaponDps.toFixed(1)} DPS` : '',
          ]
            .filter(Boolean)
            .join(' · ')}
        </small>
      </span>
    ) : (
      '–'
    );

  const card = (r: CharacterApiResponse, side: 'a' | 'b') => {
    const ch = r.character;
    return (
      <article className={scoreLead === side ? 'cmp-card lead' : 'cmp-card'}>
        {ch.avatar_url && <img src={ch.avatar_url} alt="" className="avatar-img" />}
        <div className="cmp-card-body">
          <h2>
            <button
              type="button"
              className="link-button"
              onClick={() => onOpen({ firstName: ch.first_name, lastName: ch.last_name })}
            >
              {ch.first_name} {ch.last_name}
            </button>
          </h2>
          <p className="muted">
            {t.character.levelPrefix} {ch.level} {ch.race_name} {ch.class_name}
            {ch.spec_name ? ` (${ch.spec_name})` : ''}
          </p>
          {ch.guild_name && <p className="muted">&lt;{ch.guild_name}&gt;</p>}
        </div>
        <div className="cmp-score">
          <strong>{ch.raiderz_score.toFixed(1)}</strong>
          <span>
            #{r.rankings.global.rank} / {r.rankings.global.total}
          </span>
        </div>
      </article>
    );
  };

  const head = (
    <thead>
      <tr>
        <th scope="col" />
        <th scope="col" className="num">{ca.first_name}</th>
        <th scope="col" className="num">{cb.first_name}</th>
        <th scope="col" className="num delta-col">{c.delta}</th>
      </tr>
    </thead>
  );

  return (
    <div className="cmp-page">
      {header}

      <div className="cmp-cards">
        {card(A, 'a')}
        {card(B, 'b')}
      </div>
      <p className="cmp-verdict" role="status">
        {verdict}
      </p>
      {ca.role !== cb.role && <p className="notice">{c.differentRoles}</p>}

      <section className="cmp-section">
        <h3>{c.overview}</h3>
        <table className="score-table cmp-table">
          {head}
          <tbody>
            <Row label={c.rowScore} a={num(ca.raiderz_score, 1)} b={num(cb.raiderz_score, 1)}
              delta={diff(ca.raiderz_score, cb.raiderz_score)} lead={scoreLead} />
            <Row label={c.rowRole} a={ca.role} b={cb.role} />
            <Row label={c.rowLevel} a={ca.level} b={cb.level} delta={diff(ca.level, cb.level, 0)} lead={leader(ca.level, cb.level)} />
            <Row label={c.rowRank} a={`#${A.rankings.global.rank}`} b={`#${B.rankings.global.rank}`}
              lead={leader(-A.rankings.global.rank, -B.rankings.global.rank)} />
            {ba && bb && (
              <>
                <Row label={c.rowAvgIlvl} a={num(ba.gear.avgIlvl, 1)} b={num(bb.gear.avgIlvl, 1)}
                  delta={diff(ba.gear.avgIlvl, bb.gear.avgIlvl)} lead={leader(ba.gear.avgIlvl, bb.gear.avgIlvl)} />
                <Row
                  label={c.rowWeapon}
                  a={ba.weapon?.setup ? t.score.weaponSetups[ba.weapon.setup] : '–'}
                  b={bb.weapon?.setup ? t.score.weaponSetups[bb.weapon.setup] : '–'}
                />
                <Row label={c.rowGearPoints} a={num(ba.gear.points, 1)} b={num(bb.gear.points, 1)}
                  delta={diff(ba.gear.points, bb.gear.points)} lead={leader(ba.gear.points, bb.gear.points)} />
                <Row label={c.rowCapEfficiency} a={`${num(ba.capEfficiency * 100, 1)}%`} b={`${num(bb.capEfficiency * 100, 1)}%`}
                  delta={diff(ba.capEfficiency * 100, bb.capEfficiency * 100)} lead={leader(ba.capEfficiency, bb.capEfficiency)} />
                <Row label={c.rowLevelFactor} a={`×${ba.levelFactor.toFixed(2)}`} b={`×${bb.levelFactor.toFixed(2)}`} />
              </>
            )}
          </tbody>
        </table>
      </section>

      {statIds.length > 0 && (
        <section className="cmp-section">
          <h3>{c.stats}</h3>
          <table className="score-table cmp-table">
            {head}
            <tbody>
              {statIds.map((id) => {
                const sa = statOf(ba, id);
                const sb = statOf(bb, id);
                return (
                  <Row
                    key={id}
                    label={statName(id)}
                    a={sa ? <>{num(sa.value, 1)} <small>({num(sa.points, 1)})</small></> : '–'}
                    b={sb ? <>{num(sb.value, 1)} <small>({num(sb.points, 1)})</small></> : '–'}
                    delta={diff(sa?.points, sb?.points)}
                    lead={leader(sa?.points, sb?.points)}
                  />
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {capIds.length > 0 && (
        <section className="cmp-section">
          <h3>{c.caps}</h3>
          <table className="score-table cmp-table">
            {head}
            <tbody>
              {capIds.map((id) => {
                const xa = capOf(ba, id);
                const xb = capOf(bb, id);
                return (
                  <Row key={id} label={statName(id)} a={capText(xa)} b={capText(xb)}
                    lead={xa && xb && xa.value !== null && xb.value !== null ? leader(xa.factor, xb.factor) : null} />
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      <section className="cmp-section">
        <h3>{c.gear}</h3>
        <table className="score-table cmp-table">
          {head}
          <tbody>
            {slots.map((slot) => {
              const ia = itemOf(ca, slot);
              const ib = itemOf(cb, slot);
              return (
                <Row key={slot} label={slotLabel(slot, ia ?? ib)} a={itemCell(ia)} b={itemCell(ib)}
                  delta={diff(ia?.itemLevel, ib?.itemLevel, 0)} lead={leader(ia?.itemLevel, ib?.itemLevel)} />
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
};
