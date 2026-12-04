import { useEffect, useState, type ReactNode } from "react";
import { AuthContext } from "./AuthContext";
import { isAxiosError } from "axios";
import axios from "../api/axios";

type AuthProviderProps = {
   children: ReactNode;
};

const AuthProvider = ({ children }: AuthProviderProps) => {
   const [isAuthenticated, setIsAuthenticated] = useState(false);
   const [isLoading, setIsLoading] = useState(true);
   const [authError, setAuthError] = useState<string | null>(null);

   useEffect(() => {
      // abort controller to cancel request if provider unmounts
      const controller = new AbortController();

      // checking for exisiting sessions
      async function restoreSession() {
         try {
            // authenticate users
            await axios.get("/auth/me", { signal: controller.signal });
            setIsAuthenticated(true);
         } catch (error) {
            // error handling
            if (controller.signal.aborted) return;

            if (isAxiosError(error) && error.response?.status === 401) {
               setIsAuthenticated(false);
            } else {
               console.error("Cannot restore session", error);
               setAuthError("Cannot check your session");
            }
         } finally {
            // end loading state unless request is canceled
            if (!controller.signal.aborted) {
               setIsLoading(false);
            }
         }
      }
      void restoreSession();
      return () => controller.abort();
   }, []);

   return (
      <AuthContext.Provider
         value={{ isAuthenticated, setIsAuthenticated, isLoading, authError }}>
         {children}
      </AuthContext.Provider>
   );
};
export default AuthProvider;
