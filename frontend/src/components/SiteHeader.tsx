import { useContext, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import axios from "../api/axios";
import { AuthContext } from "../context/AuthContext";

import "../pages/Pages.css";

const SiteHeader = () => {
   const auth = useContext(AuthContext);
   if (!auth) throw new Error("SiteHeader must be used within AuthProvider");
   const { isAuthenticated, isLoading, setIsAuthenticated } = auth;
   const navigate = useNavigate();
   // On phones the links fold into a menu that the ☰ button opens.
   const [menuOpen, setMenuOpen] = useState(false);
   const close = () => setMenuOpen(false);

   async function logout() {
      close();
      try {
         await axios.post("/auth/logout");
      } finally {
         setIsAuthenticated(false);
         navigate("/");
      }
   }

   return (
      <header className={`landing-header ${menuOpen ? "menu-open" : ""}`}>
         <div className="landing-nav">
            <Link className="brand" to="/" aria-label="MedAid home" onClick={close}>
               <span>MedAid</span>
            </Link>

            <button
               className="menu-toggle"
               type="button"
               aria-expanded={menuOpen}
               aria-controls="site-menu"
               aria-label={menuOpen ? "Close menu" : "Open menu"}
               onClick={() => setMenuOpen((open) => !open)}>
               <span aria-hidden="true">{menuOpen ? "✕" : "☰"}</span>
            </button>

            <div className="site-menu" id="site-menu">
               <nav className="navbar" aria-label="Primary navigation">
                  <NavLink to="/" onClick={close}>
                     Home
                  </NavLink>
                  {isAuthenticated && (
                     <NavLink to="/dashboard" onClick={close}>
                        Dashboard
                     </NavLink>
                  )}
                  {isAuthenticated && (
                     <NavLink to="/live" onClick={close}>
                        Live
                     </NavLink>
                  )}
                  <NavLink to="/providers" onClick={close}>
                     Find providers
                  </NavLink>
                  {isAuthenticated && (
                     <NavLink to="/profile" onClick={close}>
                        My data
                     </NavLink>
                  )}
                  <NavLink to="/about" onClick={close}>
                     About us
                  </NavLink>
               </nav>

               <div className="user-actions">
                  {isLoading ? null : isAuthenticated ? (
                     <button
                        className="nav-button nav-button-text"
                        type="button"
                        onClick={logout}>
                        Log out
                     </button>
                  ) : (
                     <>
                        <Link
                           className="nav-button nav-button-text"
                           to="/login"
                           onClick={close}>
                           Log in
                        </Link>
                        <Link
                           className="nav-button nav-button-primary"
                           to="/signup"
                           onClick={close}>
                           Get started
                        </Link>
                     </>
                  )}
               </div>
            </div>
         </div>
      </header>
   );
};
export default SiteHeader;
