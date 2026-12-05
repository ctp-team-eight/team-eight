import { useContext, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import { AuthContext } from "../context/AuthContext";
import SiteHeader from "./SiteHeader";

import "../pages/Pages.css";

type Props = { mode: "login" | "signup" };

const AuthForm = ({ mode }: Props) => {
   const auth = useContext(AuthContext);
   if (!auth) throw new Error("AuthForm must be used within AuthProvider");
   const navigate = useNavigate();
   const location = useLocation();
   const [email, setEmail] = useState("");
   const [password, setPassword] = useState("");
   const [error, setError] = useState<string | null>(null);
   const [busy, setBusy] = useState(false);

   const isLogin = mode === "login";
   const from = (location.state as { from?: { pathname: string } } | null)?.from?.pathname ?? "/dashboard";

   async function submit(e: FormEvent) {
      e.preventDefault();
      setBusy(true);
      setError(null);
      try {
         await axios.post(isLogin ? "/auth/login" : "/auth/register", { email, password });
         auth!.setIsAuthenticated(true);
         navigate(from, { replace: true });
      } catch (err) {
         setError(errorMessage(err));
      } finally {
         setBusy(false);
      }
   }

   return (
      <div className="page">
         <SiteHeader />
         <main className="auth-main">
            <form className="card auth-card" onSubmit={submit}>
               <h1>{isLogin ? "Welcome back" : "Create your account"}</h1>
               <p className="muted">
                  {isLogin
                     ? "Log in to see your health history and trends."
                     : "Your account is linked to a synthetic demo patient record."}
               </p>

               <label>
                  Email
                  <input type="email" autoComplete="email" required value={email}
                     onChange={(e) => setEmail(e.target.value)} />
               </label>
               <label>
                  Password
                  <input type="password" required minLength={8}
                     autoComplete={isLogin ? "current-password" : "new-password"}
                     value={password} onChange={(e) => setPassword(e.target.value)} />
               </label>

               {error && <p className="form-error" role="alert">{error}</p>}

               <button className="primary-cta full" type="submit" disabled={busy}>
                  {busy ? "Please wait…" : isLogin ? "Log in" : "Create account"}
               </button>

               <p className="muted small">
                  {isLogin ? (
                     <>No account yet? <Link to="/signup">Sign up</Link></>
                  ) : (
                     <>Already have an account? <Link to="/login">Log in</Link></>
                  )}
               </p>
               {isLogin && (
                  <p className="demo-hint">
                     Demo login: <code>maria@medaid.test</code> / <code>demo1234</code>
                  </p>
               )}
            </form>
         </main>
      </div>
   );
};
export default AuthForm;
