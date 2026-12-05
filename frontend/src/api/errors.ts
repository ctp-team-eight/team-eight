import { isAxiosError } from "axios";

// Every backend error has the shape { error: { code, message, details } }.
export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
   if (isAxiosError(error)) {
      const message = error.response?.data?.error?.message;
      if (typeof message === "string") return message;
      if (!error.response) return "Can't reach the server. Is the backend running?";
   }
   return fallback;
}
