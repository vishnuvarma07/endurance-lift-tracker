import { Navigate } from "react-router-dom";

// Route guard: render the page only if a token is stored, otherwise redirect to login.
// It only checks that a token exists. An expired token is caught later, when the API returns 401.
function ProtectedRoute({ children }) {
  const token = localStorage.getItem("token");

  if (!token) {
    return <Navigate to="/" replace />;
  }

  return children;
}

export default ProtectedRoute;