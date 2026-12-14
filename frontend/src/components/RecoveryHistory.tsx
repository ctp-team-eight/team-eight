import type { RecoverySession, Trend } from "../types/api";

type Props = {
   sessions: RecoverySession[]; // oldest first
   trend: Trend | null;
};

const W = 760;
const H = 260;
const PAD = { top: 30, right: 22, bottom: 34, left: 48 };

const SOURCE = {
   strap: { label: "Strap", note: "measured with your heart-rate strap" },
   simulated: { label: "Simulated", note: "from the Simulate button, not a real heart" },
   demo: { label: "Demo data", note: "synthetic history seeded for the demo, not a real session" },
} as const;

const DIRECTION = {
   improving: "Getting faster",
   declining: "Getting slower",
   no_clear_change: "No clear change yet",
};

const time = (iso: string) => new Date(iso).getTime();
const day = (t: number) => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });

// One marker shape per source, so the label never depends on color alone.
function Marker({ source, cx, cy }: { source: RecoverySession["source"]; cx: number; cy: number }) {
   if (source === "demo") {
      return <path className="history-point demo" d={`M${cx},${cy - 6} L${cx + 6},${cy} L${cx},${cy + 6} L${cx - 6},${cy} Z`} />;
   }
   if (source === "simulated") return <rect className="history-point simulated" x={cx - 5} y={cy - 5} width={10} height={10} />;
   return <circle className="history-point strap" cx={cx} cy={cy} r={5} />;
}

// HRR60 over the saved sessions, with the trend line from GET /me/fitness. This compares the
// user with themselves, which is the most meaningful use of a home test.
const RecoveryHistory = ({ sessions, trend }: Props) => {
   const sources = [...new Set(sessions.map((s) => s.source))];
   const ok = trend?.status === "ok" && trend.first_at && trend.last_at &&
      trend.hrr60_start !== null && trend.hrr60_end !== null;

   return (
      <section className="card history-card">
         <div className="card-head">
            <div>
               <h2>Your recovery over time</h2>
               <p className="muted small">
                  The most meaningful number here: how far your heart rate falls in the first minute after the
                  squats (HRR₆₀), compared with <strong>yourself</strong>. A bigger drop means a faster recovery.
               </p>
            </div>
         </div>

         {sessions.length === 0 ? (
            <p className="muted">No saved sessions yet. Do the test above: each result is saved here.</p>
         ) : (
            <>
               <ul className="history-legend small">
                  {sources.map((src) => (
                     <li key={src}>
                        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                           <Marker source={src} cx={7} cy={7} />
                        </svg>
                        <strong>{SOURCE[src].label}</strong>: {SOURCE[src].note}
                     </li>
                  ))}
                  {ok && (
                     <li>
                        <span className="legend-trend" aria-hidden="true" /> Trend line through your sessions
                     </li>
                  )}
               </ul>
               <HistoryChart sessions={sessions} trend={ok ? trend : null} />
            </>
         )}

         {trend && trend.status === "ok" && trend.direction && (
            <p className="history-summary">
               <span className={`tag${trend.direction === "declining" ? " demo" : ""}`}>{DIRECTION[trend.direction]}</span>{" "}
               HRR₆₀ changed by {trend.change_percent !== null ? `${trend.change_percent > 0 ? "+" : ""}${trend.change_percent}%` : `${trend.change_bpm} bpm`} over{" "}
               {trend.n_sessions} sessions ({trend.per_week_bpm !== null && trend.per_week_bpm > 0 ? "+" : ""}{trend.per_week_bpm} bpm a
               week; 95% confidence interval {trend.per_week_low} to {trend.per_week_high}).
            </p>
         )}
         {trend && trend.status === "not_enough_sessions" && sessions.length > 0 && (
            <p className="muted small">
               {trend.needed_sessions - trend.n_sessions} more session{trend.needed_sessions - trend.n_sessions === 1 ? "" : "s"}{" "}
               until we can show a trend ({trend.needed_sessions} needed).
            </p>
         )}
         {trend && <p className="muted small">{trend.note} Use the same test every time (above).</p>}

         {sessions.length > 0 && (
            <details className="history-table">
               <summary className="small">Show as a table</summary>
               <table className="table">
                  <thead>
                     <tr><th>Date</th><th>Source</th><th>HRR₆₀ (bpm)</th><th>τ (s)</th><th>VO2 max estimate then</th></tr>
                  </thead>
                  <tbody>
                     {[...sessions].reverse().map((s) => (
                        <tr key={s.peak_at}>
                           <td>{new Date(s.peak_at).toLocaleString()}</td>
                           <td>{SOURCE[s.source].label}</td>
                           <td>{s.hrr60}{s.hrr60_kind === "curve" ? " (curve)" : ""}</td>
                           <td>{s.tau_seconds}</td>
                           <td>
                              {s.vo2max_estimate !== null
                                 ? `${s.vo2max_estimate} (${s.vo2max_low}–${s.vo2max_high})${s.model_version === "placeholder" ? ", placeholder model" : ""}`
                                 : "no estimate (profile incomplete)"}
                           </td>
                        </tr>
                     ))}
                  </tbody>
               </table>
            </details>
         )}
      </section>
   );
};

function HistoryChart({ sessions, trend }: { sessions: RecoverySession[]; trend: Trend | null }) {
   const times = sessions.map((s) => time(s.peak_at));
   const DAY = 86_400_000;
   let t0 = Math.min(...times);
   let t1 = Math.max(...times);
   if (t1 - t0 < DAY) {
      t0 -= DAY;
      t1 += DAY;
   }
   const values = sessions.map((s) => s.hrr60);
   if (trend) values.push(trend.hrr60_start ?? 0, trend.hrr60_end ?? 0);
   const pad = Math.max(4, (Math.max(...values) - Math.min(...values)) * 0.2);
   const lo = Math.max(0, Math.floor(Math.min(...values) - pad));
   const hi = Math.ceil(Math.max(...values) + pad);

   const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0)) * (W - PAD.left - PAD.right);
   const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom);
   const yTicks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
   const xTicks = Array.from({ length: 4 }, (_, i) => t0 + ((t1 - t0) * i) / 3);

   return (
      <svg className="trend-chart" viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`Drop in the first minute over ${sessions.length} sessions, in bpm`}>
         {yTicks.map((v) => (
            <g key={v}>
               <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
               <text className="axis-label" x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{Math.round(v)}</text>
            </g>
         ))}
         {xTicks.map((t) => (
            <text key={t} className="axis-label" x={x(t)} y={H - 10} textAnchor="middle">{day(t)}</text>
         ))}
         <text className="axis-label" x={PAD.left} y={PAD.top - 6}>bpm</text>

         {trend && trend.first_at && trend.last_at && (
            <line className="history-trend" x1={x(time(trend.first_at))} y1={y(trend.hrr60_start ?? 0)}
               x2={x(time(trend.last_at))} y2={y(trend.hrr60_end ?? 0)} />
         )}
         <polyline className="history-line" points={sessions.map((s, i) => `${x(times[i])},${y(s.hrr60)}`).join(" ")} />
         {sessions.map((s, i) => (
            <g key={s.peak_at}>
               <Marker source={s.source} cx={x(times[i])} cy={y(s.hrr60)} />
               {/* A bigger invisible target, so the tooltip is easy to hover. */}
               <circle cx={x(times[i])} cy={y(s.hrr60)} r={12} fill="transparent">
                  <title>
                     {`${new Date(s.peak_at).toLocaleString()} (${SOURCE[s.source].label})\nHRR₆₀ ${s.hrr60} bpm${s.hrr60_kind === "curve" ? " (curve)" : ""}, τ ${s.tau_seconds} s`}
                  </title>
               </circle>
            </g>
         ))}
      </svg>
   );
}

export default RecoveryHistory;
