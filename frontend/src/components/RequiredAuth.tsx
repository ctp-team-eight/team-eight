import { useContext } from "react";
import { AuthContext } from "../context/AuthContext";
import { Navigate, Outlet, useLocation } from "react-router";

const RequiredAuth = () => {
   const authContext = useContext(AuthContext);

   // check for undefined
   if (!authContext) {
      throw new Error("RequiredAuth must be used within AuthProvider");
   }
   const location = useLocation();

   const { isAuthenticated, isLoading, authError } = authContext;
   if (isLoading) {
      return <p>Currently cheking your session, thank you for your patience</p>;
   }

   if (authError) {
      return <p>{authError}</p>;
   }

   // invalid session, redirect to login
   if (!isAuthenticated) {
      return <Navigate to="/login" replace state={{ from: location }} />;
   }
   return <Outlet />;
};
export default RequiredAuth;
