import SiteHeader from "../components/SiteHeader";

import "./Pages.css";

const About = () => (
   <div className="page">
      <SiteHeader />
      <main className="container narrow about-page">
         <section className="page-intro about-intro">
            <p className="eyebrow-text">About us</p>
         </section>
         <section className="card about-story">
            <div className="about-container">
               <div className="about-text-container">
                  <h2>What is MedAid?</h2>
                  <p>
                     MedAid is a healthcare portal that helps patients explore their
                     health history and understand how results change over time. Patients
                     can also search for providers by specialty, location, and insurance.
                  </p>
                  <p>
                     Our goal is to make personal health information easier to understand
                     and help patients prepare questions for their care team. MedAid is a
                     student project and does not replace professional medical advice.
                  </p>
               </div>
               <div className="image-frame">
                  <img src="/photos/priscilla-du-preez-aPa843frIzI-unsplash.jpg" />
               </div>
            </div>
         </section>

         <section className="card about-privacy">
            <h2>Your data stays in your hands</h2>
            <p>
               Patient records in this project are synthetic. Signed-in patients can view
               only the record linked to their account. Reads are recorded in an access
               log, and patients can download or delete their data.
            </p>
         </section>

         <section className="card about-architecture">
            <div className="about-section-heading">
               <div>
                  <h2>How MedAid works</h2>
               </div>
            </div>
            <div
               className="architecture-flow"
               role="list"
               aria-label="MedAid technology flow">
               <article className="architecture-node" role="listitem">
                  <p className="architecture-label">PATIENT EXPERIENCE</p>
                  <h3>Website</h3>
                  <p>Explore your dashboard, trends, and provider directory.</p>
                  <span className="architecture-tech">React · TypeScript</span>
               </article>
               <span className="architecture-arrow" aria-hidden="true">
                  →
               </span>
               <article className="architecture-node" role="listitem">
                  <p className="architecture-label">APPLICATION API</p>
                  <h3>Server</h3>
                  <p>Handles sign-in and securely connects the website to its data.</p>
                  <span className="architecture-tech">FastAPI · Python</span>
               </article>
               <span className="architecture-arrow" aria-hidden="true">
                  →
               </span>
               <article className="architecture-node" role="listitem">
                  <p className="architecture-label">DATA &amp; ANALYTICS</p>
                  <h3>Storage and engine</h3>
                  <p>Stores records and calculates time-aware trends.</p>
                  <div className="architecture-services">
                     <span>
                        Database <small>SQL</small>
                     </span>
                     <span>
                        Analytics <small>C++20 · nanobind</small>
                     </span>
                  </div>
               </article>
            </div>
         </section>

         <section className="about-faq" aria-labelledby="about-faq-title">
            <div className="about-section-heading faq-heading">
               <div>
                  <h2 id="about-faq-title">Frequently asked questions</h2>
               </div>
            </div>
            <div className="faq-grid">
               <details className="faq-item">
                  <summary>Is MedAid a medical service?</summary>
                  <p>
                     No. MedAid is an educational project for exploring health
                     information. It does not diagnose conditions or replace advice from a
                     qualified healthcare professional.
                  </p>
               </details>
               <details className="faq-item">
                  <summary>Is the health information real?</summary>
                  <p>
                     No. Patient records are synthetic, and the provider directory is
                     demonstration data. The project is designed to show how health
                     information can be organized and explored.
                  </p>
               </details>
               <details className="faq-item">
                  <summary>Why does MedAid use time-weighted averages?</summary>
                  <p>
                     Tests are not always taken at regular intervals. Utilizing MedAid's
                     C++ engine, a time-weighted average accounts for the time between
                     results, so periods with more frequent tests do not automatically
                     count more.
                  </p>
               </details>
               <details className="faq-item">
                  <summary>How can I search for providers?</summary>
                  <p>
                     Search the directory by specialty and ZIP code, set a distance, and
                     filter for providers.
                  </p>
               </details>
               <details className="faq-item">
                  <summary>How does MedAid protect patient privacy?</summary>
                  <p>
                     The app uses sign-in to associate a patient with their own record and
                     records access to patient data. All patient records used by this
                     project are synthetic.
                  </p>
               </details>
            </div>
         </section>
         <section className="card">
            <h3 className="team-heading">The team behind it all: MedEight</h3>
            <ul>
               <li>
                  <b>Jin Wang</b> <span>- Frontend and backend</span>
               </li>
               <li>
                  <b>Mubasshir Al Shahriar</b> <span>- Backend</span>
               </li>
               <li>
                  <b>Viacheslav Markov</b> <span>- Backend and engine</span>
               </li>
            </ul>
         </section>
      </main>
   </div>
);
export default About;
