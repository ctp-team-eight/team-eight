import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import SiteHeader from "../components/SiteHeader";
import type { Page, Provider, Specialty } from "../types/api";

import "./Pages.css";

const STATUS_LABEL = {
   accepts: "Accepts",
   may_accept: "May accept",
   in_network: "In network",
};

const DEFAULT_ZIP = "10027";

const Providers = () => {
   // A link such as /providers?specialty=cardiology (from the fitness card) starts the search
   // with that specialty, and a zip if it has one.
   const [params, setParams] = useSearchParams();
   const initialSpecialty = params.get("specialty") ?? "";
   const initialZip = params.get("zip") ?? DEFAULT_ZIP;
   const [specialties, setSpecialties] = useState<Specialty[]>([]);
   const [specialty, setSpecialty] = useState(initialSpecialty);
   const [zip, setZip] = useState(initialZip);
   const [radius, setRadius] = useState("5");
   const [medicare, setMedicare] = useState(false);
   const [results, setResults] = useState<Page<Provider> | null>(null);
   const [error, setError] = useState<string | null>(null);
   // The submitted search. Changing it runs the request below.
   const [query, setQuery] = useState({
      specialty: initialSpecialty,
      zip: initialZip,
      radius: "5",
      medicare: false,
   });

   function search(e: FormEvent) {
      e.preventDefault();
      setError(null);
      setQuery({ specialty, zip, radius, medicare });
      // Keep the URL in step, so the search can be shared or reloaded.
      const next = new URLSearchParams();
      if (specialty) next.set("specialty", specialty);
      if (zip && zip !== DEFAULT_ZIP) next.set("zip", zip);
      setParams(next, { replace: true });
   }

   useEffect(() => {
      axios
         .get<Specialty[]>("/specialties")
         .then((r) => setSpecialties(r.data))
         .catch(() => {});
   }, []);

   useEffect(() => {
      axios
         .get<Page<Provider>>("/providers", {
            params: {
               specialty: query.specialty || undefined,
               zip: query.zip || undefined,
               radius_miles: query.zip ? query.radius : undefined,
               accepts_medicare: query.medicare || undefined,
               limit: 50,
            },
         })
         .then((r) => setResults(r.data))
         .catch((err) => {
            setError(errorMessage(err));
            setResults(null);
         });
   }, [query]);

   return (
      <div className="page">
         <SiteHeader />
         <main className="container">
            <section className="page-intro">
               <p className="eyebrow-text">Find care</p>
               <h1>Find a provider</h1>
               <p className="muted">
                  Search by specialty and distance, and check which insurance they take.
               </p>
            </section>

            <form className="card search-form" onSubmit={search}>
               <label>
                  Specialty
                  <select
                     value={specialty}
                     onChange={(e) => setSpecialty(e.target.value)}>
                     <option value="">Any specialty</option>
                     {specialties.map((s) => (
                        <option key={s.id} value={s.id}>
                           {s.name}
                        </option>
                     ))}
                  </select>
               </label>
               <label>
                  Zip code
                  <input
                     value={zip}
                     inputMode="numeric"
                     maxLength={5}
                     placeholder="10027"
                     onChange={(e) => setZip(e.target.value)}
                  />
               </label>
               <label>
                  Within
                  <select value={radius} onChange={(e) => setRadius(e.target.value)}>
                     {["2", "5", "10", "25"].map((r) => (
                        <option key={r} value={r}>
                           {r} miles
                        </option>
                     ))}
                  </select>
               </label>
               <label className="checkbox">
                  <input
                     type="checkbox"
                     checked={medicare}
                     onChange={(e) => setMedicare(e.target.checked)}
                  />
                  Accepts Medicare
               </label>
               <button className="primary-cta" type="submit">
                  Search
               </button>
            </form>

            {error && (
               <p className="form-error" role="alert">
                  {error}
               </p>
            )}

            {results && (
               <section>
                  <p className="muted small results-count">
                     {results.total} provider{results.total === 1 ? "" : "s"} found
                  </p>
                  <div className="provider-grid">
                     {results.items.map((p) => (
                        <article className="card provider-card" key={p.npi}>
                           <div className="card-head">
                              <div>
                                 <h3>
                                    {p.name}
                                    {p.credential && `, ${p.credential}`}
                                 </h3>
                                 <p className="specialty">{p.specialty.name}</p>
                              </div>
                              {p.distance_miles !== null && (
                                 <span className="tag">{p.distance_miles} mi</span>
                              )}
                           </div>
                           <p className="muted small">
                              {p.address}, {p.city}, {p.state} {p.zip}
                              <br />
                              {p.phone && `${p.phone} · `}NPI {p.npi}
                           </p>
                           <ul className="insurance">
                              {p.insurance.map((i) => (
                                 <li key={i.name}>
                                    <span>{i.name}</span>
                                    <span className="tag">{STATUS_LABEL[i.status]}</span>
                                    {i.source === "demo" && (
                                       <span className="tag demo">Demo data</span>
                                    )}
                                    {i.source === "cms" && (
                                       <span className="tag">CMS</span>
                                    )}
                                 </li>
                              ))}
                           </ul>
                        </article>
                     ))}
                  </div>
               </section>
            )}
            <p className="disclaimer">
               The demo uses simulated providers by default. CMS listings show Medicare
               assignment status, and distances are estimated from ZIP codes. Confirm
               coverage with the provider and your insurer.
            </p>
         </main>
      </div>
   );
};
export default Providers;
