import React from 'react';
import { type ScoreBreakdown as Breakdown } from '../api/client';
import { useI18n } from '../i18n/I18nContext';

interface ScoreBreakdownProps {
  breakdown: Breakdown;
}

function formatNumber(value: number | null, digits = 0): string {
  if (value === null || !Number.isFinite(value)) return '–';
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: value >= 100 ? digits : Math.max(digits, 1),
  });
}

interface MeterProps {
  ratio: number | null;
}

/** Fills up to the target; anything beyond is shown as a thin overflow mark. */
const Meter: React.FC<MeterProps> = ({ ratio }) => {
  const pct = ratio === null ? 0 : Math.min(Math.max(ratio, 0), 1) * 100;
  return (
    <div className="meter" role="presentation">
      <div className={ratio !== null && ratio > 1 ? 'meter-fill over' : 'meter-fill'} style={{ width: `${pct}%` }} />
    </div>
  );
};

export const ScoreBreakdown: React.FC<ScoreBreakdownProps> = ({ breakdown }) => {
  const { t } = useI18n();
  const s = t.score;
  const statName = (id: string) => s.statNames[id] ?? id;

  return (
    <section className="score-card" aria-labelledby="score-title">
      <header className="card-head">
        <div>
          <h3 id="score-title">{s.title}</h3>
          <p className="muted">{s.subtitle}</p>
        </div>
        <dl className="summary-facts">
          <div>
            <dt>{s.levelFactor}</dt>
            <dd>×{breakdown.levelFactor.toFixed(2)}</dd>
          </div>
          <div>
            <dt>{s.capEfficiency}</dt>
            <dd>{(breakdown.capEfficiency * 100).toFixed(1)}%</dd>
          </div>
          {breakdown.lostToCaps > 0 && (
            <div>
              <dt>{s.lostToCaps}</dt>
              <dd className="negative">−{formatNumber(breakdown.lostToCaps, 1)}</dd>
            </div>
          )}
        </dl>
      </header>

      {!breakdown.specMatched && <p className="notice">{s.noticeSpec}</p>}
      {breakdown.gear.estimated && (
        <p className="notice">{s.noticeGearEstimated(breakdown.gear.estimatedItems)}</p>
      )}
      {!breakdown.statsAvailable && <p className="notice">{s.noticeNoStats}</p>}

      <table className="score-table">
        <thead>
          <tr>
            <th scope="col">{s.colStat}</th>
            <th scope="col" className="num">{s.colValue}</th>
            <th scope="col" className="num hide-sm">{s.colTarget}</th>
            <th scope="col" className="meter-col" aria-hidden="true" />
            <th scope="col" className="num">{s.colPoints}</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              {s.gear}
              <small>{s.gearDetail(breakdown.gear.avgIlvl, Math.round(breakdown.gear.enchantCoverage * 100))}</small>
            </th>
            <td className="num">{formatNumber(breakdown.gear.avgIlvl, 1)}</td>
            <td className="num hide-sm">–</td>
            <td className="meter-col">
              <Meter ratio={breakdown.gear.ratio} />
            </td>
            <td className="num strong">{formatNumber(breakdown.gear.points, 1)}</td>
          </tr>
          {breakdown.stats.map((stat) => (
            <tr key={stat.id} className={stat.available ? undefined : 'dim'}>
              <th scope="row">
                {statName(stat.id)}
                {stat.id === 'weapon_dps' && breakdown.weapon?.setup && (
                  <small>{s.weaponSetups[breakdown.weapon.setup]}</small>
                )}
              </th>
              <td className="num">{formatNumber(stat.value)}</td>
              <td className="num hide-sm">{formatNumber(stat.target)}</td>
              <td className="meter-col">
                <Meter ratio={stat.ratio} />
              </td>
              <td className="num strong">{stat.available ? formatNumber(stat.points, 1) : '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {breakdown.caps.length > 0 && (
        <div className="caps">
          <h4>{s.capsTitle}</h4>
          <ul>
            {breakdown.caps.map((cap) => {
              const known = cap.value !== null;
              const met = known && cap.short <= 0;
              return (
                <li key={cap.id} className={met ? 'cap-met' : known ? 'cap-short' : 'dim'}>
                  <span>{statName(cap.id)}</span>
                  <span>
                    {!known
                      ? s.capUnknown
                      : met
                        ? s.capMet
                        : s.capShort(cap.value as number, cap.cap, Math.round((1 - cap.factor) * 1000) / 10)}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
};
