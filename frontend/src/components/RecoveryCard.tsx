import { SQUATS, SQUAT_S } from "../live/protocol";
import type { LiveRecovery } from "../types/api";

type Props = { recovery: LiveRecovery };

const pm = (se: number | null) => (se === null ? "" : ` ± ${se}`);

// Heart-rate recovery after the last exercise peak, as the C++ engine measured it.
const RecoveryCard = ({ recovery: r }: Props) => {
   const since = Math.round(r.seconds_since_peak ?? 0);

   return (
      <section className="card recovery-card">
         <div className="card-head">
            <div>
               <h2>Heart-rate recovery</h2>
               <p className="muted small">
                  How fast your heart rate falls after exercise. The C++ engine finds the peak by
                  itself and fits a curve to the fall.
               </p>
            </div>
         </div>

         {r.peak_at_start && r.status !== "no_exercise" && (
            <p className="notice small">
               The recording started at the peak, so the climb wasn't recorded and the real peak may
               have been a little earlier and higher. For an exact result, connect the strap first,
               then exercise.
            </p>
         )}

         {r.status === "no_exercise" && (
            <p className="recovery-step">
               <strong>No exercise detected yet.</strong> Follow the test above: {SQUATS} squats
               in {SQUAT_S} seconds, then <strong>stand still</strong>. Connect the band before you
               start, so the engine sees your heart rate climb, finds the peak and starts measuring.
            </p>
         )}

         {r.status === "in_progress" && (since < 3 ? (
            <p className="recovery-step">
               Exercise detected: peak so far <strong>{r.peak_bpm} bpm</strong>. When you stop, stand
               still.
            </p>
         ) : (
            <div className="recovery-step">
               <p>
                  Measuring recovery from the peak of <strong>{r.peak_bpm} bpm</strong>:{" "}
                  {since < r.needed_seconds
                     ? `${since} s of the ${r.needed_seconds} s needed. Keep still.`
                     : `${since} s so far. The curve isn't clear yet, keep still.`}
               </p>
               <div className="bar-track" aria-hidden="true">
                  <div className="bar" style={{ width: `${Math.min(100, (since / r.needed_seconds) * 100)}%` }} />
               </div>
            </div>
         ))}

         {r.status === "band_moved" && (
            <p className="recovery-step">
               <strong>The band moved.</strong> The readings fell faster than a heart can slow down,
               so there's no result for this recording. Keep the band still on your arm and try
               again.
            </p>
         )}

         {r.status === "unclear" && (
            <p className="recovery-step">
               After the peak of {r.peak_bpm} bpm the heart rate didn't fall clearly enough to fit a
               curve. Stand still for a minute after exercising, then try again.
            </p>
         )}

         {r.status === "ok" && (
            <>
               <div className="stats">
                  <div className="stat stat-highlight">
                     <span>Drop in the first minute (HRR₆₀)</span>
                     <strong>{r.hrr60_measured ?? r.hrr60} bpm</strong>
                     <span className="small">
                        {r.hrr60_measured !== null ? "measured" : "predicted by the curve, under 60 s so far"}
                     </span>
                  </div>
                  <div className="stat">
                     <span>Recovery time constant τ</span>
                     <strong>{r.tau_seconds}{pm(r.tau_seconds_se)} s</strong>
                     <span className="small">time to fall 63% of the way to rest</span>
                  </div>
                  <div className="stat">
                     <span>Predicted resting rate</span>
                     <strong>{r.resting_bpm}{pm(r.resting_bpm_se)} bpm</strong>
                     <span className="small">where the curve levels off</span>
                  </div>
                  <div className="stat">
                     <span>Fit quality</span>
                     <strong>R² = {r.r_squared}</strong>
                     <span className="small">
                        {r.n_points} readings · typical miss {r.rmse} bpm · {r.iterations} iterations
                     </span>
                  </div>
               </div>
               <p className="formula">
                  Fitted curve: HR(t) = {r.resting_bpm} + {r.amplitude_bpm} · e<sup>−t / {r.tau_seconds} s</sup>
               </p>
               {r.session_saved && (
                  <p className="small"><span className="tag">Saved</span> This result is in your recovery history below.</p>
               )}
               <p className="muted small">
                  The engine fits this curve with the Levenberg–Marquardt method (nonlinear least
                  squares), written in C++ and checked against SciPy. The ± values are standard errors:
                  they shrink as more of the recovery is recorded.
               </p>
            </>
         )}

         <p className="disclaimer">
            For reference, a drop of more than 12 bpm in the first minute after a treadmill test is
            usually considered normal (Cole et al., NEJM, 1999). A few squats are a much smaller test,
            so treat this as a rough guide, not a diagnosis.
         </p>
      </section>
   );
};
export default RecoveryCard;
