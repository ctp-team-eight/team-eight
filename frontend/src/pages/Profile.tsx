import { useContext, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import BodyForm from "../components/BodyForm";
import SiteHeader from "../components/SiteHeader";
import { AuthContext } from "../context/AuthContext";
import type { AccessLogEntry, Page, Profile as ProfileT } from "../types/api";

import "./Pages.css";

const Profile = () => {
   const auth = useContext(AuthContext);
   const navigate = useNavigate();
   const [profile, setProfile] = useState<ProfileT | null>(null);
   const [log, setLog] = useState<AccessLogEntry[]>([]);
   const [error, setError] = useState<string | null>(null);

   useEffect(() => {
      // Load the profile first, so its own read shows up at the top of the log.
      axios.get<ProfileT>("/me")
         .then((p) => {
            setProfile(p.data);
            return axios.get<Page<AccessLogEntry>>("/me/access-log", { params: { limit: 15 } });
         })
         .then((l) => setLog(l.data.items))
         .catch((err) => setError(errorMessage(err)));
   }, []);

   async function deleteAccount() {
      if (!window.confirm("Delete your account? You will be logged out.")) return;
      try {
         await axios.delete("/me");
         auth?.setIsAuthenticated(false);
         navigate("/");
      } catch (err) {
         setError(errorMessage(err));
      }
   }

   return (
      <div className="page">
         <SiteHeader />
         <main className="container">
            {error && <p className="form-error" role="alert">{error}</p>}
            <section className="page-intro">
               <p className="eyebrow-text">My data</p>
               <h1>Your profile and privacy</h1>
               <p className="muted">
                  Your details for the fitness estimate, who has read your records, and a copy of your data.
               </p>
            </section>

            {profile && (
               <section className="card">
                  <h2>Profile</h2>
                  <dl className="details">
                     <div><dt>Name</dt><dd>{profile.first_name} {profile.last_name}</dd></div>
                     <div><dt>Email</dt><dd>{profile.email}</dd></div>
                     <div><dt>Date of birth</dt><dd>{profile.birth_date}</dd></div>
                     <div><dt>Sex</dt><dd>{profile.sex}</dd></div>
                     <div><dt>Zip code</dt><dd>{profile.zip}</dd></div>
                     <div><dt>Height</dt><dd>{profile.height_cm !== null ? `${profile.height_cm} cm` : "not entered"}</dd></div>
                     <div>
                        <dt>Weight</dt>
                        <dd>
                           {profile.weight_kg !== null ? `${profile.weight_kg} kg` : "not entered"}
                           {profile.weight_source === "lab_record" && (
                              <span className="muted small"> (from your lab result{profile.weight_date ? ` of ${profile.weight_date}` : ""})</span>
                           )}
                        </dd>
                     </div>
                  </dl>
                  <div className="actions">
                     {/* A plain link, so the browser downloads the file with the session cookie. */}
                     <a className="secondary-cta" href="/api/v1/me/export">Download my data (JSON)</a>
                     <button className="danger-button" type="button" onClick={deleteAccount}>
                        Delete account
                     </button>
                  </div>
               </section>
            )}

            {profile && <BodyForm profile={profile} onSaved={setProfile} />}

            <section className="card">
               <h2>Access log</h2>
               <p className="muted small">Every time your records are read, it's recorded here.</p>
               <table className="table">
                  <thead><tr><th>When (UTC)</th><th>Who</th><th>What</th></tr></thead>
                  <tbody>
                     {log.map((entry, i) => (
                        <tr key={i}>
                           <td>{entry.accessed_at.replace("T", " ").replace("Z", "")}</td>
                           <td>{entry.actor}</td>
                           <td>{entry.resource}</td>
                        </tr>
                     ))}
                  </tbody>
               </table>
            </section>
         </main>
      </div>
   );
};
export default Profile;
