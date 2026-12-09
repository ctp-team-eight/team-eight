import { useContext } from "react";
import { Link } from "react-router";
import SiteHeader from "../components/SiteHeader";
import { AuthContext } from "../context/AuthContext";

import "./Landing.css";
const Landing = () => {
   const authContext = useContext(AuthContext);
   if (!authContext) {
      throw new Error("Landing must be used within AuthProvider");
   }

   const { isAuthenticated, isLoading, authError } = authContext;
   if (authError) {
      return <p>{authError}</p>;
   }

   return (
      <div className="landing-page">
         <SiteHeader />

         <main>
            <section className="landing-main" aria-labelledby="hero-title">
               <div className="hero-copy">
                  <div className="eyebrow">
                     <span className="eyebrow-dot" />
                     Your complete health companion
                  </div>
                  <h1 id="hero-title">
                     Your health,
                     <span>all in one place.</span>
                  </h1>
                  <p className="hero-description">
                     Understand your health history, track long-term trends, and find
                     trusted providers without the confusion.
                  </p>
                  <div className="hero-actions">
                     {isLoading ? null : isAuthenticated ? (
                        <Link className="primary-cta" to="/dashboard">
                           Open dashboard
                           <span aria-hidden="true">→</span>
                        </Link>
                     ) : (
                        <Link className="primary-cta" to="/signup">
                           Start your health journey
                           <span aria-hidden="true">→</span>
                        </Link>
                     )}
                     <Link className="secondary-cta" to="/about">
                        Learn more
                     </Link>
                  </div>
                  <div className="care-promises" id="care">
                     <div>
                        <strong>Secure</strong>
                        <span>Your data stays private</span>
                     </div>
                     <div>
                        <strong>Simple</strong>
                        <span>Clear, useful insights</span>
                     </div>
                  </div>
               </div>

               <div className="hero-visual">
                  <div className="image-frame">
                     <img
                        src="/photos/nappy-J5UTvRgse7Q-unsplash.jpg"
                        alt="Healthcare professionals reviewing information together"
                     />
                  </div>
                  <div className="health-card">
                     <div className="health-card-icon" aria-hidden="true">
                        <svg viewBox="0 0 24 24">
                           <path d="M3 12h4l2-5 4 10 2-5h6" />
                        </svg>
                     </div>
                     <div>
                        <span>Health overview</span>
                        <strong>Everything is connected</strong>
                     </div>
                     <span className="status-badge">On track</span>
                  </div>
               </div>
            </section>
         </main>
      </div>
   );
};
export default Landing;
