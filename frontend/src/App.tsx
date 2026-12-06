import { Routes, Route } from "react-router";

import "./App.css";
import Landing from "./pages/Landing";
import Profile from "./pages/Profile";
import Dashboard from "./pages/Dashboard";
import About from "./pages/About";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Providers from "./pages/Providers";
import Live from "./pages/Live";
import RequiredAuth from "./components/RequiredAuth";

function App() {
   return (
      <>
         <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/about" element={<About />} />
            <Route path="/providers" element={<Providers />} />
            <Route element={<RequiredAuth />}>
               <Route path="/profile" element={<Profile />} />
               <Route path="/dashboard" element={<Dashboard />} />
               <Route path="/live" element={<Live />} />
            </Route>
         </Routes>
      </>
   );
}

export default App;
