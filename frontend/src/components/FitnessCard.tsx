import { Link } from "react-router";
import type { Fitness, Percentile, Recommendation, VO2Estimate } from "../types/api";
import { SQUATS, SQUAT_S } from "../live/protocol";

type Props = { fitness: Fitness };

const FEATURE_LABEL: Record<string, string> = {
   tau: "your recovery time constant τ",
   hrr60: "your drop in the first minute (HRR₆₀)",
   age: "your age",
   bmi: "your BMI",
   sex_female: "sex",
};

const SOURCE_LABEL = { demo: "Demo data", simulated: "Simulated", strap: "Strap" };

function ordinal(n: number) {
   const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
   return `${n}${s}`;
}

function signed(x: number) {
   return `${x > 0 ? "+" : x < 0 ? "−" : "±"}${Math.abs(x).toFixed(1)}`;
}

function shortDate(iso: string) {
   return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

// Two estimates on one scale, each with its 80% range: what the recovery added is the gap.
function RangeRows({ estimate, baseline }: { estimate: VO2Estimate; baseline: VO2Estimate | null }) {
   const rows = [{ e: estimate, label: "With your recovery", main: true }];
   if (baseline) rows.push({ e: baseline, label: "Age, sex and BMI alone", main: false });
   const lo = Math.floor(Math.min(...rows.map((r) => r.e.low)) - 2);
   const hi = Math.ceil(Math.max(...rows.map((r) => r.e.high)) + 2);
   const pos = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
   return (
      <div className="range-rows" role="img"
         aria-label={rows.map((r) => `${r.label}: ${r.e.vo2max}, range ${r.e.low} to ${r.e.high}`).join("; ")}>
         {rows.map(({ e, label, main }) => (
            <div className={`range-row${main ? " main" : ""}`} key={label}>
               <span className="range-label">{label}</span>
               <div className="range-track">
                  <div className="range-band" style={{ left: pos(e.low), width: `calc(${pos(e.high)} - ${pos(e.low)})` }} />
                  <div className="range-dot" style={{ left: pos(e.vo2max) }} />
               </div>
               <span className="range-values">{e.vo2max} <small>({e.low}–{e.high})</small></span>
            </div>
         ))}
         <div className="range-axis" aria-hidden="true">
            <span>{lo}</span><span>{hi} mL/kg/min</span>
         </div>
      </div>
   );
}

function PercentileStat({ p, title }: { p: Percentile | null; title: string }) {
   if (!p) return null;
   const group = `${p.sex === "female" ? "women" : "men"}${p.age_band ? ` aged ${p.age_band}` : ""}`;
   let value: string;
   let detail: string;
   if (p.status === "ok" && p.percentile !== null) {
      value = p.bound === "below" ? "5th percentile or below"
         : p.bound === "above" ? "95th percentile or above" : `${ordinal(p.percentile)} percentile`;
      detail = `among ${group} in the dataset (${p.n_people} people)`;
   } else if (p.status === "too_few_people") {
      value = "Too few people to compare";
      detail = `Not enough ${group} in the dataset (${p.n_people} people, at least 30 needed)`;
   } else {
      value = "No comparison";
      detail = "The dataset has no age group for your age.";
   }
   return (
      <div className="stat">
         <span>{title}: {p.value} {p.unit}</span>
         <strong>{value}</strong>
         <span className="small">{detail}</span>
         <span className="small percentile-caveat">{p.caveat}</span>
      </div>
   );
}

function RecommendationItem({ r }: { r: Recommendation }) {
   return (
      <li className={`rec${r.code === "slow_recovery" ? " rec-doctor" : ""}`}>
         <h3>{r.title}</h3>
         <p>{r.text}</p>
         <p className="muted small">Why: {r.reason}</p>
         {(r.source || r.link) && (
            <p className="rec-links small">
               {r.link && <Link className="text-link" to={r.link.href}>{r.link.label}</Link>}
               {r.source && (
                  <a className="text-link" href={r.source.url} target="_blank" rel="noopener noreferrer">
                     Source: {r.source.label}
                  </a>
               )}
            </p>
         )}
      </li>
   );
}

// "Your fitness estimate": the VO2 max estimate from GET /me/fitness, with its range, what age,
// sex and BMI alone say, the percentiles, the recommendations and how it works. Always an
// estimate, never a diagnosis.
const FitnessCard = ({ fitness: f }: Props) => {
   const a = f.about;

   if (f.status === "missing_profile") {
      const rec = f.recommendations.find((r) => r.code === "complete_profile");
      return (
         <section className="card fitness-card">
            <h2>Your fitness estimate</h2>
            {a.model_is_placeholder && <PlaceholderBanner />}
            <div className="notice">
               <p><strong>{rec?.title ?? "Add your details"}</strong></p>
               <p>{rec?.text ?? "Add your details on the My data page to get a fitness estimate."}</p>
               <p className="muted small">{rec?.reason}</p>
               <Link className="primary-cta" to={rec?.link?.href ?? "/profile"}>
                  {rec?.link?.label ?? "Go to My data"}
               </Link>
            </div>
         </section>
      );
   }
   if (f.status !== "ok" || !f.estimate) return null;

   const e = f.estimate;
   const base = f.estimate_without_session;
   const s = f.latest_session;
   const outside = e.outside_training_range;
   const recs = f.recommendations.filter((r) => r.code !== "complete_profile");

   return (
      <section className="card fitness-card">
         <div className="card-head">
            <div>
               <h2>Your fitness estimate</h2>
               <p className="muted small">
                  VO2 max: the most oxygen your body can use per minute, per kg of body weight. It's the standard
                  measure of aerobic fitness. Here it's <strong>estimated</strong>, not measured.
               </p>
            </div>
            {s && s.source !== "strap" && <span className="tag demo">{SOURCE_LABEL[s.source]}</span>}
         </div>
         {a.model_is_placeholder && <PlaceholderBanner />}

         <div className="fitness-headline">
            <p className="fitness-number">
               about <strong>{e.vo2max}</strong> <small>{e.unit}</small>
            </p>
            <p>
               likely between <strong>{e.low}</strong> and <strong>{e.high}</strong> ({Math.round(e.level * 100)}% range)
            </p>
            {s && (
               <p className="muted small">
                  From your session on {shortDate(s.peak_at)}: drop in the first minute {s.hrr60} bpm
                  {s.hrr60_kind === "curve" ? " (from the curve)" : ""}, τ {s.tau_seconds} s.
               </p>
            )}
         </div>

         <RangeRows estimate={e} baseline={base} />
         {base && (
            <p className="small fitness-adjustment">
               Age, sex and BMI alone say about <strong>{base.vo2max}</strong>. Your recovery changed the estimate
               by <strong>{signed(e.vo2max - base.vo2max)} {e.unit}</strong>. On lab tests, adding the recovery made
               the estimate only a little more accurate (typical error {a.cv_mae.toFixed(1)} instead
               of {a.cv_mae_without_session.toFixed(1)} {e.unit}), so most of this number comes from age, sex and BMI.
            </p>
         )}

         {outside.length > 0 && (
            <p className="notice small">
               <strong>Outside what the model learned from:</strong>{" "}
               {outside.map((x) => FEATURE_LABEL[x] ?? x).join(", ")}. The model treats such a value as the nearest
               one it knows, so treat this estimate with extra caution.
               {outside.includes("tau") && " After squats, τ is usually shorter than after the treadmill tests the model learned from."}
            </p>
         )}

         <p className="protocol-note small">
            <strong>Compare sessions only when they were done the same way</strong> ({SQUATS} squats in {SQUAT_S} seconds,
            then 2 minutes standing still). How hard you exercise changes the result about as much as the
            estimate's whole typical error.
         </p>

         <div className="stats">
            <PercentileStat p={f.percentiles.vo2max} title="VO2 max estimate" />
            <PercentileStat p={f.percentiles.hrr60} title="Drop in the first minute" />
         </div>

         {recs.length > 0 && (
            <>
               <h3 className="fitness-subhead">Suggestions</h3>
               <ul className="recs">
                  {recs.map((r) => <RecommendationItem r={r} key={r.code} />)}
               </ul>
            </>
         )}

         <div className="how-it-works">
            <h3 className="fitness-subhead">How this works</h3>
            <dl>
               <div>
                  <dt>Data</dt>
                  <dd>
                     {a.n_tests ?? "?"} maximal treadmill tests from {a.n_people ?? "?"} people at a sports medicine lab,
                     mostly athletes: <a href={a.dataset_doi} target="_blank" rel="noopener noreferrer">{a.dataset_citation}</a>
                  </dd>
               </div>
               <div>
                  <dt>Model</dt>
                  <dd>{a.model_description} (trained {a.trained_on}).</dd>
               </div>
               <div>
                  <dt>Accuracy</dt>
                  <dd>
                     Typical error ±{a.cv_mae.toFixed(1)} mL/kg/min (cross-validated on people the model never saw).
                     {a.interval_coverage !== null && (
                        <> The {Math.round(a.interval_level * 100)}% range held the true value{" "}
                           {Math.round(a.interval_coverage * 100)}% of the time.</>
                     )}
                  </dd>
               </div>
            </dl>
            <p className="disclaimer">{a.disclaimer}</p>
            <p className="license-note">{a.license_note}</p>
         </div>
      </section>
   );
};

function PlaceholderBanner() {
   return (
      <p className="placeholder-banner" role="status">
         <strong>Placeholder model:</strong> these numbers are made up for development.
      </p>
   );
}

export default FitnessCard;
