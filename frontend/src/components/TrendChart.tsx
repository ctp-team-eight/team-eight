import type { Observation } from "../types/api";

type Props = {
   readings: Observation[];
   timeWeightedAverage: number | null;
   unit: string;
};

const W = 760;
const H = 300;
const PAD = { top: 18, right: 22, bottom: 34, left: 52 };

function toTime(date: string) {
   return new Date(`${date}T00:00:00Z`).getTime();
}

// Line chart of readings over real time. The shaded area under the line is the
// cumulative exposure the engine integrates with the trapezoid rule.
const TrendChart = ({ readings, timeWeightedAverage, unit }: Props) => {
   if (readings.length === 0) return null;

   const times = readings.map((r) => toTime(r.effective_date));
   const values = readings.map((r) => r.value);
   const t0 = Math.min(...times);
   const t1 = Math.max(...times);
   let lo = Math.min(...values, timeWeightedAverage ?? Infinity);
   let hi = Math.max(...values, timeWeightedAverage ?? -Infinity);
   const pad = (hi - lo || 1) * 0.15;
   lo -= pad;
   hi += pad;

   const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0 || 1)) * (W - PAD.left - PAD.right);
   const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom);
   const baseY = H - PAD.bottom;

   const line = readings.map((r, i) => `${x(times[i])},${y(r.value)}`).join(" ");
   const area = `${x(times[0])},${baseY} ${line} ${x(times[times.length - 1])},${baseY}`;

   const yTicks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
   const firstYear = new Date(t0).getUTCFullYear() + 1;
   const lastYear = new Date(t1).getUTCFullYear();
   const xTicks: number[] = [];
   for (let yr = firstYear; yr <= lastYear; yr++) xTicks.push(Date.UTC(yr, 0, 1));
   const decimals = hi - lo < 10 ? 1 : 0;

   return (
      <svg className="trend-chart" viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`Readings over time in ${unit}`}>
         {yTicks.map((v) => (
            <g key={v}>
               <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
               <text className="axis-label" x={PAD.left - 8} y={y(v) + 4} textAnchor="end">
                  {v.toFixed(decimals)}
               </text>
            </g>
         ))}
         {xTicks.map((t) => (
            <text key={t} className="axis-label" x={x(t)} y={H - 10} textAnchor="middle">
               {new Date(t).getUTCFullYear()}
            </text>
         ))}

         <polygon className="area" points={area} />
         <polyline className="line" points={line} />

         {timeWeightedAverage !== null && (
            <g>
               <line className="avg-line" x1={PAD.left} x2={W - PAD.right}
                  y1={y(timeWeightedAverage)} y2={y(timeWeightedAverage)} />
               <text className="avg-label" x={W - PAD.right} y={y(timeWeightedAverage) - 6} textAnchor="end">
                  Time-weighted average {timeWeightedAverage} {unit}
               </text>
            </g>
         )}

         {readings.map((r, i) => (
            <circle key={`${r.effective_date}-${i}`} className="point" cx={x(times[i])} cy={y(r.value)} r={4}>
               <title>{`${r.effective_date}: ${r.value} ${unit}`}</title>
            </circle>
         ))}
      </svg>
   );
};
export default TrendChart;
