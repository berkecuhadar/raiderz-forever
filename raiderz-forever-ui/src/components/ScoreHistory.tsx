import React, { useEffect, useState } from 'react';
import { type HistoryPoint, getScoreHistory } from '../api/client';
import { useI18n } from '../i18n/I18nContext';

interface ScoreHistoryProps {
  region: string;
  slug: string;
  /** Changes whenever the character was re-synced, so the chart reloads. */
  version: number | string | null | undefined;
}

const W = 320;
const H = 96;
const PAD = { top: 10, right: 8, bottom: 10, left: 8 };

function shortDate(ts: number): string {
  return new Date(ts).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

export const ScoreHistory: React.FC<ScoreHistoryProps> = ({ region, slug, version }) => {
  const { t } = useI18n();
  const [points, setPoints] = useState<HistoryPoint[] | null>(null);

  useEffect(() => {
    let active = true;
    getScoreHistory(region, slug)
      .then((p) => active && setPoints(p))
      .catch(() => active && setPoints([]));
    return () => {
      active = false;
    };
  }, [region, slug, version]);

  const title = <h3>{t.score.historyTitle}</h3>;

  if (points === null) {
    return (
      <section className="history-card" aria-busy="true">
        {title}
        <div className="history-skeleton" />
      </section>
    );
  }
  if (points.length < 2) {
    return (
      <section className="history-card">
        {title}
        <p className="muted">{t.score.historyEmpty}</p>
      </section>
    );
  }

  const scores = points.map((p) => p.score);
  const lo = Math.min(...scores);
  const hi = Math.max(...scores);
  const span = hi - lo || 1;
  const t0 = points[0].ts;
  const tSpan = points[points.length - 1].ts - t0 || 1;
  const x = (ts: number) => PAD.left + ((ts - t0) / tSpan) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + (1 - (v - lo) / span) * (H - PAD.top - PAD.bottom);

  const line = points.map((p) => `${x(p.ts).toFixed(1)},${y(p.score).toFixed(1)}`).join(' ');
  const last = points[points.length - 1];
  const delta = last.score - points[0].score;

  return (
    <section className="history-card">
      <div className="history-head">
        {title}
        <span className={delta >= 0 ? 'delta up' : 'delta down'}>
          {delta >= 0 ? '+' : '−'}
          {Math.abs(delta).toFixed(1)}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="history-chart"
        role="img"
        aria-label={`${t.score.historyTitle}: ${points[0].score.toFixed(1)} → ${last.score.toFixed(1)}`}
        preserveAspectRatio="none"
      >
        <polyline points={line} className="history-line" vectorEffect="non-scaling-stroke" />
        <circle cx={x(last.ts)} cy={y(last.score)} r="3.5" className="history-dot" />
      </svg>
      <div className="history-axis">
        <span>{shortDate(points[0].ts)}</span>
        <span>
          {lo.toFixed(0)} – {hi.toFixed(0)}
        </span>
        <span>{shortDate(last.ts)}</span>
      </div>
    </section>
  );
};
