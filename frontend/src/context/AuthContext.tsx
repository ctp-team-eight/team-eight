import { createContext } from "react";

export interface AuthContextValue {
   isAuthenticated: boolean;
   setIsAuthenticated: (value: boolean) => void;
   isLoading: boolean;
   authError: string | null;
}
export const AuthContext = createContext<AuthContextValue | undefined>(undefined);
