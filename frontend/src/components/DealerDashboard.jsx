// src/components/DealerDashboard.jsx
import React, { useState, useEffect } from 'react';
import FacePrefilter from './FacePrefilter';
import { EmployeeTable } from './EmployeeTable';
import { RegisterEmployeeForm } from './RegisterEmployeeForm';
import StatusBanner from './common/StatusBanner';
import Spinner from './common/Spinner';
import { useEmployees } from '../hooks/useEmployees';
import api, { clearAuth, extractError } from '../api';
import styles from './DealerDashboard.module.css';

function DealerDashboard({ setUser }) {
  const [mode, setMode] = useState(null);
  const { employees, loading, error, setError, fetchEmployees, updateEmployeeName, deleteEmployee } = useEmployees();
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');

  // Sync local status with hook error
  useEffect(() => {
    if (error) setStatus(error);
  }, [error]);

  useEffect(() => {
    if (mode === 'manage') fetchEmployees();
  }, [mode, fetchEmployees]);

  const handleVerifyCapture = async (imageData) => {
    try {
      setStatus('');
      const response = await api.post('/verify', { image: imageData });
      setStatus(`✅ Welcome ${response.data.name} (ID: ${response.data.employee_id})`);
      setTimeout(() => setMode(null), 3000);
    } catch (err) {
      setStatus(`❌ Verification failed: ${extractError(err)}`);
    }
  };

  const handleRegister = async (formData) => {
    await api.post('/register', formData);
  };

  const handleLogout = () => {
    clearAuth();
    setUser(null);
  };

  const filteredEmployees = employees.filter(
    (emp) => emp.name.toLowerCase().includes(search.toLowerCase()) || emp.employee_id.includes(search)
  );

  // ---- Render modes ----
  if (mode === 'verify') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>‹</button>
            <h2>Verify Attendance</h2>
          </div>
          <StatusBanner message={status} onDismiss={() => setStatus('')} />
          <FacePrefilter onCaptureReady={handleVerifyCapture} />
        </div>
      </div>
    );
  }

  if (mode === 'register') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>‹</button>
            <h2>Register New</h2>
          </div>
          <RegisterEmployeeForm onRegister={handleRegister} onCancel={() => setMode(null)} />
        </div>
      </div>
    );
  }

  if (mode === 'manage') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>‹</button>
            <h2>Manage Employees</h2>
          </div>
          <input
            type="text"
            placeholder="Search by name or ID…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className={`${styles.input} ${styles.searchInput}`}
          />
          <StatusBanner message={status} onDismiss={() => setStatus('')} />
          {loading ? (
            <div className={styles.loadingText}><Spinner /> Loading…</div>
          ) : (
            <EmployeeTable
              employees={filteredEmployees}
              onUpdateName={updateEmployeeName}
              onDelete={deleteEmployee}
            />
          )}
        </div>
      </div>
    );
  }

  // Main menu
  return (
    <div className={styles.dashboard}>
      <div className={styles.dashboardInner}>
        <div className={styles.dashboardHeader}>
          <div>
            <h1>Dealer Dashboard</h1>
            <p>Attendance management</p>
          </div>
          <button onClick={handleLogout} className={styles.logoutButton}>Logout</button>
        </div>
        <div className={styles.menuGrid}>
          <button onClick={() => setMode('verify')} className={styles.menuCard}>✅ Verify Attendance</button>
          <button onClick={() => setMode('register')} className={styles.menuCard}>➕ Register New</button>
          <button onClick={() => setMode('manage')} className={styles.menuCard}>📋 Manage Employees</button>
        </div>
        <StatusBanner message={status} onDismiss={() => setStatus('')} />
      </div>
    </div>
  );
}

export default DealerDashboard;