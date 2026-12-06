import type { LiveReading } from "../types/api";

type Props = {
   readings: LiveReading[];
   timeWeightedAverage: number | null;
};

const W = 760;
const H = 280;
const PAD = { top: 18, right: 22, bottom: 34, left: 48 };

function clock(t: number) {
   return new Date(t).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// Heart rate over the last few minutes, as the server saved it. The shaded area is what
// the C++ engine integrates with the trapezoid rule; the dashed line is its average.
const LiveChart = ({ readings, timeWeightedAverage }: Props) => {
   if (readings.length === 0) return null;

   const times = readings.map((r) => new Date(r.recorded_at).getTime());
   const values = readings.map((r) => r.bpm);
   const t0 = times[0];
   const t1 = Math.max(times[times.length - 1], t0 + 30_000); // at least 30 s wide
   let lo = Math.min(...values, timeWeightedAverage ?? Infinity);
   let hi = Math.max(...values, timeWeightedAverage ?? -Infinity);
   const pad = Math.max(10, (hi - lo) * 0.15);
   lo = Math.max(0, lo - pad);
   hi += pad;

   const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0)) * (W - PAD.left - PAD.right);
   const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom);
   const baseY = H - PAD.bottom;

   const line = readings.map((r, i) => `${x(times[i])},${y(r.bpm)}`).join(" ");
   const area = `${x(times[0])},${baseY} ${line} ${x(times[times.length - 1])},${baseY}`;
   const yTicks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
   const xTicks = Array.from({ length: 4 }, (_, i) => t0 + ((t1 - t0) * i) / 3);

   return (
      <svg className="trend-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Heart rate over time in bpm">
         {yTicks.map((v) => (
            <g key={v}>
               <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
               <text className="axis-label" x={PAD.left - 8} y={y(v) + 4} textAnchor="end">
                  {Math.round(v)}
               </text>
            </g>
         ))}
         {xTicks.map((t, i) => (
            <text key={t} className="axis-label" x={x(t)} y={H - 10}
               textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"}>
               {clock(t)}
            </text>
         ))}

         <polygon className="area" points={area} />
         <polyline className="line" points={line} />

         {timeWeightedAverage !== null && (
            <g>
               <line className="avg-line" x1={PAD.left} x2={W - PAD.right}
                  y1={y(timeWeightedAverage)} y2={y(timeWeightedAverage)} />
               <text className="avg-label" x={W - PAD.right} y={y(timeWeightedAverage) - 6} textAnchor="end">
                  Time-weighted average {timeWeightedAverage} bpm
               </text>
            </g>
         )}

         {readings.length <= 60 && readings.map((r, i) => (
            <circle key={r.recorded_at} className="point" cx={x(times[i])} cy={y(r.bpm)} r={3}>
               <title>{`${clock(times[i])}: ${r.bpm} bpm`}</title>
            </circle>
         ))}
      </svg>
   );
};
export default LiveChart;
