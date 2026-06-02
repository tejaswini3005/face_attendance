// File: src/App.jsx
import React, { useState } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import Login from "./components/Login";
import SuperDashboard from "./components/SuperDashboard";
import DealerDashboard from "./components/DealerDashboard";

function App() {
  const [user, setUser] = useState(() => {
    // Rehydrate user from sessionStorage on refresh
    const saved = sessionStorage.getItem("user");
    return saved ? JSON.parse(saved) : null;
  });

  // Wrap setUser to also persist to sessionStorage
  const handleSetUser = (userData) => {
    if (userData) {
      sessionStorage.setItem("user", JSON.stringify(userData));
    } else {
      sessionStorage.removeItem("user");
    }
    setUser(userData);
  };

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Login setUser={handleSetUser} />} />
        <Route
          path="/super"
          element={
            user?.role === "super" ? (
              <SuperDashboard user={user} setUser={handleSetUser} />
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route
          path="/dealer"
          element={
            user?.role === "dealer" ? (
              <DealerDashboard user={user} setUser={handleSetUser} />
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;