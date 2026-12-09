import type { LiveChartPoint, LiveCurvePoint } from "../types/api";

type Props = {
   readings: LiveChartPoint[];
   timeWeightedAverage: number | null;
   curve?: LiveCurvePoint[]; // the engine's fitted recovery curve, if there is one
   peakAt?: string | null;
};

const W = 760;
const H = 280;
const PAD = { top: 18, right: 22, bottom: 34, left: 48 };

function clock(t: number) {
   return new Date(t).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

const time = (iso: string) => new Date(iso).getTime();

// Heart rate over the session, as the server saved it and the engine cleaned it. Red crosses
// mark sensor spikes the engine removed. The line and the shaded area break
// wherever the strap lost contact, because the engine doesn't count that time either. The
// orange line is the recovery curve the engine fitted after the last exercise peak.
const LiveChart = ({ readings, timeWeightedAverage, curve = [], peakAt = null }: Props) => {
   if (readings.length === 0) return null;

   const times = readings.map((r) => time(r.recorded_at));
   const t0 = times[0];
   const t1 = Math.max(times[times.length - 1], t0 + 30_000); // at least 30 s wide
   const values = [
      ...readings.map((r) => r.bpm), ...curve.map((c) => c.bpm),
      ...readings.flatMap((r) => (r.spike_bpm === null ? [] : [r.spike_bpm])),
   ];
   let lo = Math.min(...values, timeWeightedAverage ?? Infinity);
   let hi = Math.max(...values, timeWeightedAverage ?? -Infinity);
   const pad = Math.max(10, (hi - lo) * 0.15);
   lo = Math.max(0, lo - pad);
   hi += pad;

   const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0)) * (W - PAD.left - PAD.right);
   const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom);
   const baseY = H - PAD.bottom;

   // One line and one shaded area per stretch of readings between gaps.
   const segments: { t: number; bpm: number }[][] = [];
   readings.forEach((r, i) => {
      if (i === 0 || r.segment !== readings[i - 1].segment) segments.push([]);
      segments[segments.length - 1].push({ t: times[i], bpm: r.bpm });
   });

   const yTicks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
   const xTicks = Array.from({ length: 4 }, (_, i) => t0 + ((t1 - t0) * i) / 3);
   const fitLine = curve.map((c) => `${x(time(c.recorded_at))},${y(c.bpm)}`).join(" ");
   const peak = peakAt && curve.length > 0 ? { t: time(peakAt), bpm: curve[0].bpm } : null;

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

         {segments.map((seg) => {
            const line = seg.map((p) => `${x(p.t)},${y(p.bpm)}`).join(" ");
            return (
               <g key={seg[0].t}>
                  <polygon className="area" points={`${x(seg[0].t)},${baseY} ${line} ${x(seg[seg.length - 1].t)},${baseY}`} />
                  <polyline className="line" points={line} />
               </g>
            );
         })}

         {timeWeightedAverage !== null && (
            <g>
               <line className="avg-line" x1={PAD.left} x2={W - PAD.right}
                  y1={y(timeWeightedAverage)} y2={y(timeWeightedAverage)} />
               <text className="avg-label" x={PAD.left + 6} y={y(timeWeightedAverage) - 6}>
                  Time-weighted average {timeWeightedAverage} bpm
               </text>
            </g>
         )}

         {readings.map((r, i) => r.spike_bpm !== null && (
            <g key={`spike-${r.recorded_at}`} className="spike-marker">
               <path d={`M${x(times[i]) - 5},${y(r.spike_bpm) - 5} l10,10 m0,-10 l-10,10`} />
               <title>{`Sensor spike of ${r.spike_bpm} bpm, removed by the engine`}</title>
            </g>
         ))}

         {fitLine && <polyline className="fit-line" points={fitLine} />}
         {peak && (
            <g>
               <circle className="peak-marker" cx={x(peak.t)} cy={y(peak.bpm)} r={6} />
               <text className="peak-label" x={x(peak.t)} y={y(peak.bpm) - 12} textAnchor="middle">
                  Peak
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
