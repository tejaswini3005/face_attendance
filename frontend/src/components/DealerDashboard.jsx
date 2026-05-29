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
  const [verifyId, setVerifyId] = useState(''); // NEW: verification ID state
  const { employees, loading, error, setError, fetchEmployees, updateEmployeeName, deleteEmployee } = useEmployees();
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');


  const [permissions, setPermissions] = useState([]);

  useEffect(() => {
    api
      .get("/my-permissions")
      .then((res) => setPermissions(res.data.permissions))
      .catch(() => setPermissions([]));
  }, []);

  const can = (perm) => permissions.includes(perm);

  // Sync local status with hook error
  useEffect(() => {
    if (error) setStatus(error);
  }, [error]);

  useEffect(() => {
    if (mode === 'manage') fetchEmployees();
  }, [mode, fetchEmployees]);

  const handleVerifyCapture = async (imageData) => {
    // Frontend validation for a 6-digit ID
    if (!/^\d{6}$/.test(verifyId)) {
      setStatus('❌ Please enter a valid 6-digit ID first');
      return;
    }

    try {
      setStatus('⌛ Verifying...');
      
      // Check if imageData is array (3 images) or string (single image)
      const payload = {
        employee_id: verifyId,
      };

      if (Array.isArray(imageData)) {
        // Multi-image mode (2 images)
        payload.images = imageData;
        console.log(`Sending ${imageData.length} images for verification`);
      } else {
        // Single image mode (backward compatibility)
        payload.image = imageData;
        console.log('Sending 1 image for verification');
      }

      const response = await api.post('/verify', payload);

      const imageCount = Array.isArray(imageData) ? imageData.length : 1;
      setStatus(
        `✅ Welcome ${response.data.name} (ID: ${response.data.employee_id}) - ${imageCount} image(s) used`
      );
      setTimeout(() => {
        setMode(null);
        setVerifyId('');
      }, 3000);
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
    (emp) =>
      emp.name.toLowerCase().includes(search.toLowerCase()) ||
      emp.employee_id.includes(search)
  );

  // ---- Verify mode (UPDATED) ----
  if (mode === 'verify') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button
              onClick={() => {
                setMode(null);
                setVerifyId('');
              }}
              className={styles.backButton}
            >
              ‹
            </button>
            <h2>Verify Attendance</h2>
          </div>

          <div style={{ padding: '0 20px 20px' }}>
            <label style={{ display: 'block', marginBottom: '8px', fontWeight: 'bold' }}>
              Enter 6-Digit LMS ID
            </label>
            <input
              type="text"
              maxLength="6"
              placeholder="e.g. 123456"
              value={verifyId}
              onChange={(e) => setVerifyId(e.target.value.replace(/\D/g, ''))} // digits only
              className={styles.input}
              style={{ fontSize: '1.2rem', textAlign: 'center', letterSpacing: '4px' }}
            />
          </div>

          <StatusBanner message={status} onDismiss={() => setStatus('')} />

          {/* Only show camera once a 6-digit ID is entered */}
          {verifyId.length === 6 ? (
            <FacePrefilter onCaptureReady={handleVerifyCapture} />
          ) : (
            <div className={styles.placeholder}>Please enter your ID to start camera</div>
          )}
        </div>
      </div>
    );
  }

  // ---- Register mode ----
  if (mode === 'register') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Register New</h2>
          </div>
          <RegisterEmployeeForm onRegister={handleRegister} onCancel={() => setMode(null)} />
        </div>
      </div>
    );
  }

  // ---- Manage mode ----
  if (mode === 'manage') {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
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
            <div className={styles.loadingText}>
              <Spinner /> Loading…
            </div>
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

  // ---- Main menu ----
  return (
    <div className={styles.dashboard}>
      <div className={styles.dashboardInner}>
        <div className={styles.dashboardHeader}>
          <div>
            <h1>Dealer Dashboard</h1>
            <p>Attendance management</p>
          </div>
          <button onClick={handleLogout} className={styles.logoutButton}>
            Logout
          </button>
        </div>
        <div className={styles.menuGrid}>
          <button onClick={() => setMode("verify")} className={styles.menuCard}>
            ✅ Verify Attendance
          </button>
          {can("add_employee") && (
            <button
              onClick={() => setMode("register")}
              className={styles.menuCard}
            >
              ➕ Register New
            </button>
          )}
          {(can("delete_employee") || can("update_face_id")) && (
            <button
              onClick={() => setMode("manage")}
              className={styles.menuCard}
            >
              📋 Manage Employees
            </button>
          )}
          {can("access_reports") && (
            <button
              onClick={() => setMode("reports")}
              className={styles.menuCard}
            >
              📊 Reports
            </button>
          )}
          {can("modify_attendance") && (
            <button
              onClick={() => setMode("attendance")}
              className={styles.menuCard}
            >
              ✏️ Modify Attendance
            </button>
          )}
        </div>{" "}
        <StatusBanner message={status} onDismiss={() => setStatus("")} />
      </div>
    </div>
  );
}

export default DealerDashboard;