import { useEffect, useRef, useState } from "react";
import { REST_S, SARTOR_URL, SQUATS, SQUAT_S, STILL_S } from "../live/protocol";

const BEAT_S = SQUAT_S / SQUATS / 2; // 0.75 s: down on one beat, up on the next (80 beats a minute)
const COUNTDOWN_S = 3;

// The fixed home test (live/protocol.ts) with a pacer: a beat every 0.75 s for the squats.
type Phase = "idle" | "rest" | "countdown" | "squats" | "still" | "done";

function mmss(seconds: number) {
   const s = Math.max(0, Math.ceil(seconds));
   return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// A short click: higher for "down", lower for "up". Scheduled on the audio clock, so the
// beat stays even even if the page is busy.
function click(ctx: AudioContext, at: number, high: boolean) {
   const osc = ctx.createOscillator();
   const gain = ctx.createGain();
   osc.frequency.value = high ? 1040 : 660;
   gain.gain.setValueAtTime(0.0001, at);
   gain.gain.exponentialRampToValueAtTime(0.25, at + 0.005);
   gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.09);
   osc.connect(gain).connect(ctx.destination);
   osc.start(at);
   osc.stop(at + 0.1);
}

const TestProtocol = () => {
   const [phase, setPhase] = useState<Phase>("idle");
   const [elapsed, setElapsed] = useState(0); // seconds into the current phase
   const [sound, setSound] = useState(true);
   const started = useRef(0);
   const audio = useRef<AudioContext | null>(null);

   function stopAudio() {
      audio.current?.close().catch(() => {});
      audio.current = null;
   }

   function enter(next: Phase) {
      started.current = performance.now();
      setElapsed(0);
      setPhase(next);
   }

   function startRest() {
      stopAudio();
      enter("rest");
   }

   function startSquats() {
      stopAudio();
      if (sound && typeof AudioContext !== "undefined") {
         // Created in the click handler: browsers only allow sound after a user action.
         const ctx = new AudioContext();
         const t0 = ctx.currentTime + COUNTDOWN_S;
         for (let k = 0; k < COUNTDOWN_S; k++) click(ctx, ctx.currentTime + k, false);
         for (let k = 0; k < SQUATS * 2; k++) click(ctx, t0 + k * BEAT_S, k % 2 === 0);
         click(ctx, t0 + SQUAT_S, true);
         audio.current = ctx;
      }
      enter("countdown");
   }

   function reset() {
      stopAudio();
      setPhase("idle");
   }

   // Moves through the phases on a timer.
   useEffect(() => {
      if (phase === "idle" || phase === "done") return;
      const length = { rest: REST_S, countdown: COUNTDOWN_S, squats: SQUAT_S, still: STILL_S }[phase];
      const next: Record<string, Phase> = { rest: "idle", countdown: "squats", squats: "still", still: "done" };
      const timer = window.setInterval(() => {
         const t = (performance.now() - started.current) / 1000;
         if (t >= length) {
            if (phase === "squats") stopAudio();
            if (phase === "rest") setPhase("idle"); // ready for the squats
            else enter(next[phase]);
         } else {
            setElapsed(t);
         }
      }, 50);
      return () => window.clearInterval(timer);
   }, [phase]);

   useEffect(() => stopAudio, []);

   const squat = Math.min(SQUATS, Math.floor(elapsed / (2 * BEAT_S)) + 1);
   const down = elapsed % (2 * BEAT_S) < BEAT_S;

   return (
      <section className="card protocol-card">
         <div className="card-head">
            <div>
               <h2>The test: the same every time</h2>
               <p className="muted small">
                  Follow these steps exactly, every session. Only sessions done the same way can be compared.
               </p>
            </div>
         </div>
         <ol className="protocol-steps">
            <li>Put the band on your upper arm and <strong>connect it</strong> (or press Simulate).</li>
            <li><strong>Stand still for 1 minute.</strong></li>
            <li>
               Do <strong>{SQUATS} squats in {SQUAT_S} seconds</strong>, one every 1.5 seconds: down on one
               beat, up on the next. Thighs about level with the floor, back straight, arms forward.
            </li>
            <li>
               <strong>Stand still for 2 minutes</strong>, arms by your sides. Don't walk, talk or touch
               the band. Your result appears 30 seconds in.
            </li>
         </ol>

         <div className="pacer" aria-live="polite">
            {phase === "idle" && (
               <div className="pacer-controls">
                  <button className="secondary-cta" type="button" onClick={startRest}>1-minute rest timer</button>
                  <button className="primary-cta" type="button" onClick={startSquats}>Start squat pacer</button>
                  <label className="checkbox small">
                     <input type="checkbox" checked={sound} onChange={(e) => setSound(e.target.checked)} />
                     Beat sound
                  </label>
               </div>
            )}
            {phase === "rest" && (
               <div className="pacer-now">
                  <strong>Stand still</strong>
                  <span>{mmss(REST_S - elapsed)} left, then start the squats</span>
               </div>
            )}
            {phase === "countdown" && (
               <div className="pacer-now">
                  <strong>{COUNTDOWN_S - Math.floor(elapsed)}</strong>
                  <span>Get ready: squats start on the next beat</span>
               </div>
            )}
            {phase === "squats" && (
               <div className="pacer-now">
                  <strong className={down ? "pacer-down" : "pacer-up"}>{down ? "Down" : "Up"}</strong>
                  <span>Squat {squat} of {SQUATS} · {mmss(SQUAT_S - elapsed)} left</span>
                  <div className="bar-track" aria-hidden="true">
                     <div className="bar" style={{ width: `${(elapsed / SQUAT_S) * 100}%` }} />
                  </div>
               </div>
            )}
            {phase === "still" && (
               <div className="pacer-now">
                  <strong>Stand still</strong>
                  <span>{mmss(STILL_S - elapsed)} left. Keep the band still.</span>
                  <div className="bar-track" aria-hidden="true">
                     <div className="bar" style={{ width: `${(elapsed / STILL_S) * 100}%` }} />
                  </div>
               </div>
            )}
            {phase === "done" && (
               <div className="pacer-now">
                  <strong>Done</strong>
                  <span>Your result and fitness estimate are below.</span>
               </div>
            )}
            {phase !== "idle" && (
               <button className="text-button small" type="button" onClick={reset}>
                  {phase === "done" ? "Reset the pacer" : "Stop the pacer"}
               </button>
            )}
         </div>

         <details className="protocol-why">
            <summary>Why this protocol?</summary>
            <ul>
               <li>
                  <strong>Effort changes the result a lot.</strong> The harder you exercise, the further your
                  heart rate has to fall, so the drop in the first minute grows. For the same person, a gentle and
                  a hard set of squats can move the fitness estimate by about 5 mL/kg/min, as much as the
                  model's whole typical error. A fixed number of squats at a fixed pace keeps the effort the same,
                  so a change between sessions is about you, not about the workout.
               </li>
               <li>
                  <strong>It's an established test.</strong> 30 squats in 45 seconds is the exercise of the
                  Ruffier test, and a study used exactly this to estimate fitness from heart-rate recovery, with
                  very repeatable results from one week to the next (<a href={SARTOR_URL} target="_blank"
                     rel="noopener noreferrer">Sartor et al., PLoS One, 2016</a>).
               </li>
               <li>
                  <strong>Standing still afterwards</strong> keeps the band steady (the engine refuses a
                  recording when the band moves) and is how our engine was tested. In that study people lay down
                  to recover, so its accuracy doesn't carry over to this app.
               </li>
               <li>
                  <strong>1 minute of rest first</strong> lets the heart rate settle, so every session starts from
                  a similar place. <strong>2 minutes after</strong> gives the engine the 60 seconds it needs to
                  measure the drop, and time to pin down the curve.
               </li>
            </ul>
         </details>
      </section>
   );
};
export default TestProtocol;
