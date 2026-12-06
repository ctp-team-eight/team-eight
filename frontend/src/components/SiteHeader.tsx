import { useContext } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import axios from "../api/axios";
import { AuthContext } from "../context/AuthContext";

import "../pages/Landing.css";

const SiteHeader = () => {
   const auth = useContext(AuthContext);
   if (!auth) throw new Error("SiteHeader must be used within AuthProvider");
   const { isAuthenticated, isLoading, setIsAuthenticated } = auth;
   const navigate = useNavigate();

   async function logout() {
      try {
         await axios.post("/auth/logout");
      } finally {
         setIsAuthenticated(false);
         navigate("/");
      }
   }

   return (
      <header className="landing-header">
         <div className="landing-nav">
            <Link className="brand" to="/" aria-label="MedAid home">
               <span>MedAid</span>
            </Link>

            <nav className="navbar" aria-label="Primary navigation">
               {isAuthenticated && <NavLink to="/dashboard">Dashboard</NavLink>}
               {isAuthenticated && <NavLink to="/live">Live</NavLink>}
               <NavLink to="/providers">Find providers</NavLink>
               {isAuthenticated && <NavLink to="/profile">My data</NavLink>}
               <NavLink to="/about">About us</NavLink>
            </nav>

            <div className="user-actions">
               {isLoading ? null : isAuthenticated ? (
                  <button className="nav-button nav-button-text" type="button" onClick={logout}>
                     Log out
                  </button>
               ) : (
                  <>
                     <Link className="nav-button nav-button-text" to="/login">
                        Log in
                     </Link>
                     <Link className="nav-button nav-button-primary" to="/signup">
                        Get started
                     </Link>
                  </>
               )}
            </div>
         </div>
      </header>
   );
};
export default SiteHeader;
