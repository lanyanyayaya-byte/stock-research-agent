import React, { useState } from 'react';
import { KlineBar } from '../types';

interface Props {
  bars: KlineBar[];
  supportLevel?: number | null;
  resistanceLevel?: number | null;
}

export const PriceChart: React.FC<Props> = ({ bars, supportLevel, resistanceLevel }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (!bars || bars.length < 3) {
    return <div className="chart-empty">暂无前复权历史价格曲线</div>;
  }

  const width = 680;
  const height = 195;
  const padL = 46;
  const padR = 16;
  const padT = 18;
  const padB = 26;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const allValues: number[] = [];
  bars.forEach((b) => {
    allValues.push(b.close, b.high, b.low);
    if (b.ma20) allValues.push(b.ma20);
  });
  if (supportLevel) allValues.push(supportLevel);
  if (resistanceLevel) allValues.push(resistanceLevel);

  const minVal = Math.min(...allValues) * 0.992;
  const maxVal = Math.max(...allValues) * 1.008;
  const span = Math.max(0.01, maxVal - minVal);

  const toX = (i: number) => padL + (i / (bars.length - 1)) * plotW;
  const toY = (v: number) => padT + (1 - (v - minVal) / span) * plotH;

  const closePts = bars.map((b, i) => `${toX(i).toFixed(1)},${toY(b.close).toFixed(1)}`);
  const linePath = `M${closePts.join(' L')}`;
  const areaPath = `${linePath} L${toX(bars.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)} L${padL},${(padT + plotH).toFixed(1)} Z`;

  const ma20Pts = bars
    .map((b, i) => (b.ma20 ? `${toX(i).toFixed(1)},${toY(b.ma20).toFixed(1)}` : null))
    .filter(Boolean);
  const ma20Path = ma20Pts.length > 2 ? `M${ma20Pts.join(' L')}` : '';

  const ticks = [0, 0.33, 0.66, 1].map((t) => {
    const val = maxVal - t * span;
    return { y: padT + t * plotH, label: val.toFixed(1) };
  });

  const activeBar = hoverIdx !== null ? bars[hoverIdx] : bars[bars.length - 1];

  return (
    <div>
      <div className="chart-header-meta">
        <span>
          <strong>{activeBar.date}</strong> · 收盘 <b>{activeBar.close.toFixed(2)}</b>
          {activeBar.ma20 ? ` · MA20 ${activeBar.ma20.toFixed(2)}` : ''}
        </span>
        <span className="chart-legend">
          <i className="lg-solid" /> 前复权收盘
          <i className="lg-dash" /> 20日均线
        </span>
      </div>
      <div className="chart">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / rect.width) * width;
            const ratio = Math.max(0, Math.min(1, (relX - padL) / plotW));
            setHoverIdx(Math.round(ratio * (bars.length - 1)));
          }}
        >
          <defs>
            <linearGradient id="priceArea" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#23786b" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#23786b" stopOpacity="0.01" />
            </linearGradient>
          </defs>

          {ticks.map((tk, idx) => (
            <g key={idx}>
              <line x1={padL} x2={width - padR} y1={tk.y} y2={tk.y} stroke="#edf0f3" strokeDasharray="3 4" />
              <text x={padL - 6} y={tk.y + 3.5} textAnchor="end" fill="#929ba4" fontSize="10">
                {tk.label}
              </text>
            </g>
          ))}

          {supportLevel && supportLevel >= minVal && supportLevel <= maxVal && (
            <line
              x1={padL}
              x2={width - padR}
              y1={toY(supportLevel)}
              y2={toY(supportLevel)}
              stroke="#469a80"
              strokeDasharray="2 4"
              strokeOpacity="0.55"
            />
          )}

          {resistanceLevel && resistanceLevel >= minVal && resistanceLevel <= maxVal && (
            <line
              x1={padL}
              x2={width - padR}
              y1={toY(resistanceLevel)}
              y2={toY(resistanceLevel)}
              stroke="#b77b66"
              strokeDasharray="2 4"
              strokeOpacity="0.55"
            />
          )}

          <path d={areaPath} fill="url(#priceArea)" />
          {ma20Path && (
            <path
              d={ma20Path}
              fill="none"
              stroke="#9aa5b1"
              strokeWidth="1.5"
              strokeDasharray="4 3"
              vectorEffect="non-scaling-stroke"
            />
          )}
          <path
            d={linePath}
            fill="none"
            stroke="#1b6f63"
            strokeWidth="2.2"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />

          {hoverIdx !== null && (
            <g>
              <line
                x1={toX(hoverIdx)}
                x2={toX(hoverIdx)}
                y1={padT}
                y2={padT + plotH}
                stroke="#cbd3da"
                strokeDasharray="2 2"
              />
              <circle cx={toX(hoverIdx)} cy={toY(bars[hoverIdx].close)} r="3.8" fill="#1b6f63" />
            </g>
          )}

          <g fill="#929ba4" fontSize="10">
            <text x={padL} y={height - 6}>
              {bars[0].date}
            </text>
            <text x={padL + plotW / 2} y={height - 6} textAnchor="middle">
              {bars[Math.floor(bars.length / 2)].date}
            </text>
            <text x={width - padR} y={height - 6} textAnchor="end">
              {bars[bars.length - 1].date}
            </text>
          </g>
        </svg>
      </div>
    </div>
  );
};
