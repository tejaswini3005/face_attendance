// File: src/App.jsx
import React, { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import Login from './components/Login';
import SuperDashboard from './components/SuperDashboard';
import DealerDashboard from './components/DealerDashboard';

function App() {
  const [user, setUser] = useState(null);

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Login setUser={setUser} />} />
        <Route
          path="/super"
          element={
            user?.role === 'super'
              ? <SuperDashboard user={user} setUser={setUser} />
              : <Navigate to="/" replace />
          }
        />
        <Route
          path="/dealer"
          element={
            user?.role === 'dealer'
              ? <DealerDashboard user={user} setUser={setUser} />
              : <Navigate to="/" replace />
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;