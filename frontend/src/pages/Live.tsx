import { useCallback, useEffect, useRef, useState } from "react";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import FitnessCard from "../components/FitnessCard";
import LiveChart from "../components/LiveChart";
import RecoveryCard from "../components/RecoveryCard";
import RecoveryHistory from "../components/RecoveryHistory";
import SiteHeader from "../components/SiteHeader";
import TestProtocol from "../components/TestProtocol";
import { bluetoothSupported, connectHeartRateStrap, type Strap } from "../live/heartRate";
import { createSimulator, type SimPhase } from "../live/simulate";
import type { Fitness, LiveSummary, Page, RecoverySession } from "../types/api";

import "./Pages.css";

const WINDOW_MINUTES = 60; // the whole session, up to an hour
const POLL_MS = 2000; // ask the server for the latest readings this often
const SEND_MS = 1000; // send at most one reading a second
// While a recovery result is shown, its saved row keeps improving: ask for the fitness
// estimate again at most this often (docs/fitness-api.md).
const FITNESS_MS = 10_000;

type Mode = "idle" | "connecting" | "strap" | "simulating";

function formatDuration(minutes: number | null) {
   if (minutes === null) return "";
   const total = Math.round(minutes * 60);
   return total < 60 ? `${total} s` : `${Math.floor(total / 60)} min ${total % 60} s`;
}

const Live = () => {
   const [summary, setSummary] = useState<LiveSummary | null>(null);
   const [mode, setMode] = useState<Mode>("idle");
   const [strapName, setStrapName] = useState<string | null>(null);
   const [error, setError] = useState<string | null>(null);
   const [cleared, setCleared] = useState(false);
   const [simPhase, setSimPhase] = useState<SimPhase | null>(null);
   const strap = useRef<Strap | null>(null);
   const simTimer = useRef<number | null>(null);
   const lastSent = useRef(0);
   // Goes up on every Clear. A refresh that started before the Clear is ignored when it
   // arrives, so it can't put the old readings back on the screen.
   const generation = useRef(0);
   const supported = bluetoothSupported();
   const [fitness, setFitness] = useState<Fitness | null>(null);
   const [sessions, setSessions] = useState<RecoverySession[]>([]);
   const lastFitness = useRef(0);

   // The estimate and the saved history (newest first from the API, oldest first for the chart).
   const loadFitness = useCallback(() => {
      lastFitness.current = Date.now();
      Promise.all([
         axios.get<Fitness>("/me/fitness"),
         axios.get<Page<RecoverySession>>("/me/recovery-sessions", { params: { limit: 100 } }),
      ])
         .then(([f, h]) => {
            setFitness(f.data);
            setSessions([...h.data.items].reverse());
         })
         .catch((err) => setError(errorMessage(err)));
   }, []);

   useEffect(() => loadFitness(), [loadFitness]);

   // A new result (status "ok", or a new peak while ok): load the estimate now, then at most
   // every FITNESS_MS while the result stays on screen.
   const recovery = summary?.recovery;
   const resultKey = recovery?.status === "ok" ? `${recovery.peak_at}|${recovery.session_saved}` : null;
   useEffect(() => {
      if (resultKey === null) return;
      if (Date.now() - lastFitness.current > POLL_MS) loadFitness();
      const timer = window.setInterval(() => {
         if (Date.now() - lastFitness.current >= FITNESS_MS) loadFitness();
      }, 1000);
      return () => window.clearInterval(timer);
   }, [resultKey, loadFitness]);

   const refresh = useCallback(() => {
      const started = generation.current;
      axios.get<LiveSummary>("/me/live", { params: { minutes: WINDOW_MINUTES } })
         .then((r) => {
            if (started === generation.current) setSummary(r.data);
         })
         .catch((err) => setError(errorMessage(err)));
   }, []);

   // The chart shows what the server saved, not what the browser saw, so a working
   // chart proves the whole path: strap -> browser -> server -> database -> C++ engine.
   useEffect(() => {
      refresh();
      const timer = window.setInterval(refresh, POLL_MS);
      return () => window.clearInterval(timer);
   }, [refresh]);

   const send = useCallback((bpm: number, source: "strap" | "simulated") => {
      const now = Date.now();
      if (now - lastSent.current < SEND_MS) return;
      lastSent.current = now;
      axios.post("/me/live/readings", { bpm, source }).catch((err) => setError(errorMessage(err)));
   }, []);

   const stop = useCallback(() => {
      strap.current?.disconnect();
      strap.current = null;
      if (simTimer.current !== null) window.clearInterval(simTimer.current);
      simTimer.current = null;
      setSimPhase(null);
      setMode("idle");
   }, []);

   // Disconnect when leaving the page.
   useEffect(() => stop, [stop]);

   async function connect(showAll: boolean) {
      stop();
      setError(null);
      setCleared(false);
      setMode("connecting");
      try {
         strap.current = await connectHeartRateStrap(
            (bpm) => send(bpm, "strap"),
            () => {
               strap.current = null;
               setMode("idle");
               setError("The strap disconnected. Check it's on the skin, then connect again.");
            },
            showAll,
         );
         setStrapName(strap.current.name);
         setMode("strap");
      } catch (err) {
         setMode("idle");
         // Closing the picker without choosing a device isn't an error.
         if (err instanceof DOMException && err.name === "NotFoundError") return;
         setError(err instanceof Error ? err.message : "Couldn't connect to the strap.");
      }
   }

   // Made-up readings for when there's no strap: rest, exercise, then an exponential
   // recovery, so the engine has a recovery to measure (see live/simulate.ts).
   function simulate() {
      stop();
      setError(null);
      setCleared(false);
      const next = createSimulator();
      const tick = () => {
         const reading = next();
         setSimPhase(reading.phase);
         send(reading.bpm, "simulated");
      };
      tick();
      simTimer.current = window.setInterval(tick, SEND_MS);
      setMode("simulating");
   }

   // Ends the session (disconnects the strap or stops Simulate) and erases its readings,
   // so the next person starts from an empty chart.
   async function clear() {
      stop();
      generation.current += 1;
      setSummary(null);
      setError(null);
      try {
         await axios.delete("/me/live/readings");
         setCleared(true);
         refresh();
      } catch (err) {
         setError(errorMessage(err));
      }
   }

   const ok = summary?.status === "ok";

   return (
      <div className="page">
         <SiteHeader />
         <main className="container">
            {error && <p className="form-error" role="alert">{error}</p>}
            {cleared && <p className="demo-hint" role="status">Cleared. Ready for the next person.</p>}

            <section className="page-intro">
               <p className="eyebrow-text">Live</p>
               <h1>Live heart rate</h1>
               <p className="muted">
                  Readings from a Bluetooth heart-rate strap go from your browser to our server
                  about once a second. Every {POLL_MS / 1000} seconds the C++ engine cleans the
                  signal, recalculates the time-weighted average, and measures how fast your heart
                  rate recovers after exercise.
               </p>
            </section>

            <section className="card">
               <div className="live-controls">
                  {mode === "strap" || mode === "simulating" ? (
                     <>
                        <span className="live-status">
                           <span className="live-dot" aria-hidden="true" />
                           {mode === "strap" ? `Connected to ${strapName}` : `Simulating: ${simPhase ?? "starting"}`}
                        </span>
                        <button className="secondary-cta" type="button" onClick={stop}>
                           {mode === "strap" ? "Disconnect" : "Stop"}
                        </button>
                     </>
                  ) : (
                     <>
                        {supported && (
                           <button className="primary-cta" type="button" disabled={mode === "connecting"}
                              onClick={() => connect(false)}>
                              {mode === "connecting" ? "Connecting…" : "Connect heart-rate strap"}
                           </button>
                        )}
                        <button className="secondary-cta" type="button" onClick={simulate}>
                           Simulate readings
                        </button>
                     </>
                  )}
                  <button className="text-button" type="button" onClick={clear}>
                     Clear for next person
                  </button>
               </div>
               {supported && mode !== "strap" && (
                  <button className="text-button small" type="button" onClick={() => connect(true)}>
                     Strap not in the list? Show all devices
                  </button>
               )}
               {!supported && (
                  <p className="notice small">
                     This browser can't use Bluetooth. Open this page in Chrome or Edge on a laptop to
                     connect a strap, or use <strong>Simulate readings</strong>.
                  </p>
               )}
            </section>

            <TestProtocol />

            <section className="card">
               <div className="live-now">
                  <div>
                     <span className="muted small">Heart rate now</span>
                     <strong className="live-bpm">
                        {summary?.latest ? summary.latest.bpm : "--"} <small>bpm</small>
                     </strong>
                     {summary?.latest?.source === "simulated" && <span className="tag demo">Simulated</span>}
                  </div>
               </div>

               {summary && summary.readings.length > 0 ? (
                  <>
                     <LiveChart readings={summary.readings} timeWeightedAverage={summary.time_weighted_average}
                        curve={summary.recovery.curve} peakAt={summary.recovery.peak_at} />
                     <p className="chart-caption muted small">
                        {summary.recovery.curve.length > 0 && (
                           <><span className="legend-fit" aria-hidden="true" /> Recovery curve fitted by the engine. </>
                        )}
                        Signal cleaning: {summary.spikes_removed} sensor{" "}
                        {summary.spikes_removed === 1 ? "spike" : "spikes"} removed
                        {summary.spikes_removed > 0 && <> (<span className="legend-spike">×</span>)</>}, {summary.gaps}{" "}
                        {summary.gaps === 1 ? "gap" : "gaps"} skipped (no readings for over{" "}
                        {summary.gap_seconds} s, so the strap was off).
                     </p>
                     {!ok && (
                        <p className="muted small">
                           Waiting for at least 3 readings before calculating an average…
                        </p>
                     )}
                  </>
               ) : (
                  <p className="muted">
                     No readings yet. Connect a strap or press Simulate.
                  </p>
               )}

               {ok && summary && (
                  <div className="stats">
                     <div className="stat">
                        <span>Time-weighted average (C++ engine, gaps skipped)</span>
                        <strong>{summary.time_weighted_average} bpm</strong>
                     </div>
                     <div className="stat">
                        <span>Plain average of readings</span>
                        <strong>{summary.simple_average} bpm</strong>
                     </div>
                     <div className="stat">
                        <span>Readings</span>
                        <strong>{summary.n_points}</strong>
                        <span className="small">over {formatDuration(summary.duration_minutes)}</span>
                     </div>
                  </div>
               )}
               <p className="disclaimer">
                  For education only. These numbers are not a diagnosis or medical advice.
               </p>
            </section>

            {summary && summary.readings.length > 0 && <RecoveryCard recovery={summary.recovery} />}

            {/* The estimate appears once a valid recovery has been saved (or to ask for the profile). */}
            {fitness && (fitness.status === "ok" || fitness.status === "missing_profile") && (
               <FitnessCard fitness={fitness} />
            )}
            {fitness && <RecoveryHistory sessions={sessions} trend={fitness.trend} />}
         </main>
      </div>
   );
};
export default Live;
