import SiteHeader from "../components/SiteHeader";

import "./Pages.css";

const About = () => (
   <div className="page">
      <SiteHeader />
      <main className="container narrow">
         <section className="page-intro">
            <p className="eyebrow-text">About us</p>
            <h1>Built by Team Eight</h1>
            <p className="muted">
               MedAid is a healthcare portal where patients can view their health history and
               long-term trends, and find providers and insurance information.
            </p>
         </section>

         <section className="card">
            <h2>Why time-weighted averages?</h2>
            <p>
               Lab results arrive at uneven intervals. If you had three tests in one bad month and
               one test the rest of the year, a plain average over-counts that month. MedAid's C++
               engine weights every reading by how long it lasted, using the trapezoid rule on the
               real gaps between dates. The result is a fairer long-term picture.
            </p>
         </section>

         <section className="card">
            <h2>How it fits together</h2>
            <div className="flow">
               <span>Website<br /><small>React + TypeScript</small></span>
               <span aria-hidden="true">→</span>
               <span>Server<br /><small>FastAPI</small></span>
               <span aria-hidden="true">→</span>
               <span>Database<br /><small>SQL</small></span>
               <span aria-hidden="true">+</span>
               <span>Engine<br /><small>C++20 via nanobind</small></span>
            </div>
         </section>

         <section className="card">
            <h2>Your privacy</h2>
            <p>
               Every patient record in this project is synthetic. Patients can only ever see their
               own data, every read of it is recorded in the access log, and you can download or
               delete your data at any time.
            </p>
         </section>
      </main>
   </div>
);
export default About;
