import { BrowserRouter, Routes, Route } from "react-router-dom";

import AuthPage from "./pages/AuthPage";
import SplitsPage from "./pages/SplitsPage";
import ProtectedRoute from "./components/ProtectedRoute";
import SplitDaysPage from "./pages/SplitDaysPage";
import DayPage from "./pages/DayPage"
import StatisticsPage from "./pages/StatisticsPage";
import RegistrationPage from "./pages/RegistrationPage";


// Top-level router. Every page except login and registration is wrapped in
// ProtectedRoute, which sends signed-out visitors back to the login page.
function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<AuthPage />} />

        <Route path="/register" element={<RegistrationPage />} />

        <Route
          path="/splits"
          element={
            <ProtectedRoute>
              <SplitsPage />
            </ProtectedRoute>
          }
        />
        
        <Route
          path="/splits/:splitId"
          element={
              <ProtectedRoute>
                  <SplitDaysPage />
              </ProtectedRoute>
          }
        />

        <Route 
          path = "/splits/:splitId/days/:dayId"
          element={
            <ProtectedRoute>
                <DayPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="/stats"
          element={
              <ProtectedRoute>
                  <StatisticsPage />
              </ProtectedRoute>
          }
        />
        
      </Routes>
      
    </BrowserRouter>
  );
}

export default App;