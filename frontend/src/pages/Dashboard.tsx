import { useEffect, useState } from "react";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import SiteHeader from "../components/SiteHeader";
import TrendChart from "../components/TrendChart";
import type {
   Encounter, Exposure, Observation, ObservationType, Page, Profile, YearlyAverages,
} from "../types/api";

import "./Pages.css";

type Detail = { readings: Observation[]; exposure: Exposure; yearly: YearlyAverages };

function formatDate(date: string) {
   return new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, {
      year: "numeric", month: "short", day: "numeric", timeZone: "UTC",
   });
}

const Dashboard = () => {
   const [profile, setProfile] = useState<Profile | null>(null);
   const [types, setTypes] = useState<ObservationType[]>([]);
   const [encounters, setEncounters] = useState<Encounter[]>([]);
   const [code, setCode] = useState<string | null>(null);
   const [detail, setDetail] = useState<Detail | null>(null);
   const [error, setError] = useState<string | null>(null);

   useEffect(() => {
      Promise.all([
         axios.get<Profile>("/me"),
         axios.get<ObservationType[]>("/me/observation-types"),
         axios.get<Page<Encounter>>("/me/encounters", { params: { limit: 8 } }),
      ])
         .then(([p, t, e]) => {
            setProfile(p.data);
            setTypes(t.data);
            setEncounters(e.data.items);
            setCode(t.data.find((x) => x.code === "4548-4")?.code ?? t.data[0]?.code ?? null);
         })
         .catch((err) => setError(errorMessage(err)));
   }, []);

   useEffect(() => {
      if (!code) return;
      Promise.all([
         axios.get<Page<Observation>>("/me/observations", { params: { code, limit: 100 } }),
         axios.get<Exposure>("/me/analytics/exposure", { params: { code } }),
         axios.get<YearlyAverages>("/me/analytics/yearly", { params: { code } }),
      ])
         .then(([o, x, y]) => setDetail({ readings: o.data.items, exposure: x.data, yearly: y.data }))
         .catch((err) => setError(errorMessage(err)));
   }, [code]);

   const selected = types.find((t) => t.code === code);
   const exposure = detail?.exposure.code === code ? detail.exposure : null;
   const maxYearly = Math.max(...(detail?.yearly.years.map((y) => y.time_weighted_average) ?? [1]));

   return (
      <div className="page">
         <SiteHeader />
         <main className="container">
            {error && <p className="form-error" role="alert">{error}</p>}

            <section className="page-intro">
               <p className="eyebrow-text">Health overview</p>
               <h1>{profile ? `Hello, ${profile.first_name}` : "Loading your health history…"}</h1>
               <p className="muted">
                  Your lab results and vital signs over time. Pick a measurement to see its trend.
               </p>
            </section>

            <section className="type-grid" aria-label="Measurements">
               {types.map((t) => (
                  <button key={t.code} type="button"
                     className={`type-card ${t.code === code ? "active" : ""}`}
                     onClick={() => setCode(t.code)}>
                     <span className="type-name">{t.display_name}</span>
                     <strong>{t.latest_value} <small>{t.unit}</small></strong>
                     <span className="muted small">
                        {t.n_readings} readings · last {formatDate(t.latest_date)}
                     </span>
                  </button>
               ))}
            </section>

            {selected && detail && exposure && (
               <section className="card">
                  <div className="card-head">
                     <div>
                        <h2>{selected.display_name}</h2>
                        <p className="muted small">LOINC {selected.code} · unit {selected.unit}</p>
                     </div>
                  </div>

                  {exposure.status === "insufficient_data" ? (
                     <div className="notice">
                        <strong>Not enough history yet.</strong> There are only {exposure.n_points}{" "}
                        readings on different dates, and trends need at least 3. Your readings are
                        listed below.
                        <ul>
                           {detail.readings.map((r, i) => (
                              <li key={i}>{formatDate(r.effective_date)}: {r.value} {r.unit}</li>
                           ))}
                        </ul>
                     </div>
                  ) : (
                     <>
                        <TrendChart readings={detail.readings}
                           timeWeightedAverage={exposure.time_weighted_average} unit={exposure.unit} />
                        <p className="chart-caption muted small">
                           Each dot is a reading. The shaded area is the cumulative exposure, which the
                           C++ engine integrates with the trapezoid rule using the real gaps between
                           readings.
                        </p>

                        <div className="stats">
                           <div className="stat">
                              <span>Time-weighted average</span>
                              <strong>{exposure.time_weighted_average} {exposure.unit}</strong>
                           </div>
                           <div className="stat">
                              <span>Plain average of readings</span>
                              <strong>{exposure.simple_average} {exposure.unit}</strong>
                           </div>
                           <div className="stat">
                              <span>Cumulative exposure</span>
                              <strong>{exposure.cumulative} {exposure.cumulative_unit}</strong>
                           </div>
                           <div className="stat">
                              <span>Period</span>
                              <strong>{exposure.duration_years} years</strong>
                              <span className="small">{exposure.n_points} readings</span>
                           </div>
                        </div>

                        {detail.yearly.years.length > 0 && (
                           <div className="yearly">
                              <h3>Average by year</h3>
                              {detail.yearly.years.map((y) => (
                                 <div className="bar-row" key={y.year}>
                                    <span className="bar-year">{y.year}</span>
                                    <div className="bar-track">
                                       <div className="bar"
                                          style={{ width: `${(y.time_weighted_average / maxYearly) * 100}%` }} />
                                    </div>
                                    <span className="bar-value">
                                       {y.time_weighted_average} {detail.yearly.unit}
                                       <span className="muted small"> · {y.n_readings} readings</span>
                                    </span>
                                 </div>
                              ))}
                           </div>
                        )}
                     </>
                  )}
                  <p className="disclaimer">
                     For education only. These numbers are not a diagnosis or medical advice.
                  </p>
               </section>
            )}

            <section className="card">
               <h2>Recent visits</h2>
               <table className="table">
                  <thead>
                     <tr><th>Date</th><th>Type</th><th>Reason</th><th>Provider</th></tr>
                  </thead>
                  <tbody>
                     {encounters.map((e, i) => (
                        <tr key={i}>
                           <td>{formatDate(e.encounter_date)}</td>
                           <td><span className="tag">{e.encounter_type}</span></td>
                           <td>{e.reason}</td>
                           <td>{e.provider_name}</td>
                        </tr>
                     ))}
                  </tbody>
               </table>
            </section>
         </main>
      </div>
   );
};
export default Dashboard;
