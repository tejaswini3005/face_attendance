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

  // NEW:
  // Verification method:
  // 'id'   -> 1:1 verification
  // 'face' -> 1:N auto identification
  const [scanMethod, setScanMethod] = useState(null);

  const [verifyId, setVerifyId] = useState('');

  const {
    employees,
    loading,
    error,
    setError,
    fetchEmployees,
    updateEmployeeName,
    deleteEmployee
  } = useEmployees();

  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');

  // ---------------------------------------------------------------------------
  // Effects
  // ---------------------------------------------------------------------------

  useEffect(() => {
    if (error) {
      setStatus(error);
    }
  }, [error]);

  useEffect(() => {
    if (mode === 'manage') {
      fetchEmployees();
    }
  }, [mode, fetchEmployees]);

  // ---------------------------------------------------------------------------
  // Verify Attendance
  // ---------------------------------------------------------------------------

  const handleVerifyCapture = async (imageData) => {

    // Validate LMS ID only if using ID verification mode
    if (
      scanMethod === 'id'
      &&
      !/^\d{6}$/.test(verifyId)
    ) {

      setStatus(
        '❌ Please enter a valid 6-digit ID first'
      );

      return;
    }

    try {

      setStatus('⌛ Verifying...');

      const payload = {};

      // Attach employee_id ONLY for 1:1 mode
      if (scanMethod === 'id') {
        payload.employee_id = verifyId;
      }

      // Multi-image support
      if (Array.isArray(imageData)) {

        payload.images = imageData;

        console.log(
          `Sending ${imageData.length} images for verification`
        );

      } else {

        payload.image = imageData;

        console.log(
          'Sending single image for verification'
        );
      }

      const response = await api.post(
        '/verify',
        payload
      );

      const imageCount = Array.isArray(imageData)
        ? imageData.length
        : 1;

      setStatus(
        `✅ Welcome ${response.data.name} `
        + `(ID: ${response.data.employee_id}) `
        + `- ${imageCount} image(s) used`
      );

      setTimeout(() => {

        setMode(null);

        setVerifyId('');

        setScanMethod(null);

      }, 3000);

    } catch (err) {

      setStatus(
        `❌ Verification failed: `
        + extractError(err)
      );
    }
  };

  // ---------------------------------------------------------------------------
  // Register Employee
  // ---------------------------------------------------------------------------

  const handleRegister = async (formData) => {

    try {

      setStatus('⌛ Registering employee...');

      await api.post(
        '/register',
        formData
      );

      setStatus(
        '✅ Employee registered successfully'
      );

    } catch (err) {

      setStatus(
        `❌ Registration failed: `
        + extractError(err)
      );
    }
  };

  // ---------------------------------------------------------------------------
  // Logout
  // ---------------------------------------------------------------------------

  const handleLogout = () => {

    clearAuth();

    setUser(null);
  };

  // ---------------------------------------------------------------------------
  // Filter Employees
  // ---------------------------------------------------------------------------

  const filteredEmployees = employees.filter(
    (emp) =>
      emp.name
        .toLowerCase()
        .includes(search.toLowerCase())
      ||
      emp.employee_id.includes(search)
  );

  // ---------------------------------------------------------------------------
  // VERIFY MODE
  // ---------------------------------------------------------------------------

  if (mode === 'verify') {

    return (

      <div className={styles.screen}>

        <div className={styles.screenContainer}>

          <div className={styles.screenHeader}>

            <button
              onClick={() => {

                setMode(null);

                setVerifyId('');

                setScanMethod(null);

              }}
              className={styles.backButton}
            >
              ‹
            </button>

            <h2>Verify Attendance</h2>

          </div>

          {/* STEP 1:
              Choose verification mode */}

          {!scanMethod ? (

            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '15px',
                padding: '20px'
              }}
            >

              <button
                onClick={() => setScanMethod('face')}
                style={{
                  padding: '15px',
                  fontSize: '1.1rem',
                  backgroundColor: '#4CAF50',
                  color: 'white',
                  border: 'none',
                  borderRadius: '8px',
                  cursor: 'pointer'
                }}
              >
                📸 Quick Face Scan (Auto Detect)
              </button>

              <div
                style={{
                  textAlign: 'center',
                  color: '#666'
                }}
              >
                OR
              </div>

              <button
                onClick={() => setScanMethod('id')}
                style={{
                  padding: '15px',
                  fontSize: '1.1rem',
                  backgroundColor: '#2196F3',
                  color: 'white',
                  border: 'none',
                  borderRadius: '8px',
                  cursor: 'pointer'
                }}
              >
                🔢 Verify with LMS ID
              </button>

            </div>

          ) : (

            <>

              {/* STEP 2:
                  LMS ID Input only for ID mode */}

              {scanMethod === 'id' && (

                <div
                  style={{
                    padding: '0 20px 20px',
                    marginTop: '10px'
                  }}
                >

                  <label
                    style={{
                      display: 'block',
                      marginBottom: '8px',
                      fontWeight: 'bold'
                    }}
                  >
                    Enter 6-Digit LMS ID
                  </label>

                  <input
                    type="text"
                    maxLength="6"
                    placeholder="e.g. 123456"
                    value={verifyId}
                    onChange={(e) =>
                      setVerifyId(
                        e.target.value.replace(/\D/g, '')
                      )
                    }
                    className={styles.input}
                    style={{
                      fontSize: '1.2rem',
                      textAlign: 'center',
                      letterSpacing: '4px'
                    }}
                  />

                </div>

              )}

              <StatusBanner
                message={status}
                onDismiss={() => setStatus('')}
              />

              {/* CAMERA LOGIC */}

              {(
                scanMethod === 'face'
                ||
                (
                  scanMethod === 'id'
                  &&
                  verifyId.length === 6
                )
              ) ? (

                <FacePrefilter
                  onCaptureReady={handleVerifyCapture}
                />

              ) : (

                <div
                  className={styles.placeholder}
                  style={{
                    textAlign: 'center',
                    padding: '20px'
                  }}
                >
                  Please enter your 6-digit ID
                  to start camera
                </div>

              )}

            </>

          )}

        </div>

      </div>
    );
  }

  // ---------------------------------------------------------------------------
  // REGISTER MODE
  // ---------------------------------------------------------------------------

  if (mode === 'register') {

    return (

      <div className={styles.screen}>

        <div className={styles.screenContainer}>

          <div className={styles.screenHeader}>

            <button
              onClick={() => setMode(null)}
              className={styles.backButton}
            >
              ‹
            </button>

            <h2>Register New</h2>

          </div>

          <RegisterEmployeeForm
            onRegister={handleRegister}
            onCancel={() => setMode(null)}
          />

        </div>

      </div>
    );
  }

  // ---------------------------------------------------------------------------
  // MANAGE MODE
  // ---------------------------------------------------------------------------

  if (mode === 'manage') {

    return (

      <div className={styles.screen}>

        <div className={styles.screenContainer}>

          <div className={styles.screenHeader}>

            <button
              onClick={() => setMode(null)}
              className={styles.backButton}
            >
              ‹
            </button>

            <h2>Manage Employees</h2>

          </div>

          <input
            type="text"
            placeholder="Search by name or ID…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className={
              `${styles.input} ${styles.searchInput}`
            }
          />

          <StatusBanner
            message={status}
            onDismiss={() => setStatus('')}
          />

          {loading ? (

            <div className={styles.loadingText}>

              <Spinner />

              {' '}Loading…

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

  // ---------------------------------------------------------------------------
  // MAIN MENU
  // ---------------------------------------------------------------------------

  return (

    <div className={styles.dashboard}>

      <div className={styles.dashboardInner}>

        <div className={styles.dashboardHeader}>

          <div>

            <h1>Dealer Dashboard</h1>

            <p>Attendance management</p>

          </div>

          <button
            onClick={handleLogout}
            className={styles.logoutButton}
          >
            Logout
          </button>

        </div>

        <div className={styles.menuGrid}>

          <button
            onClick={() => setMode('verify')}
            className={styles.menuCard}
          >
            ✅ Verify Attendance
          </button>

          <button
            onClick={() => setMode('register')}
            className={styles.menuCard}
          >
            ➕ Register New
          </button>

          <button
            onClick={() => setMode('manage')}
            className={styles.menuCard}
          >
            📋 Manage Employees
          </button>

        </div>

        <StatusBanner
          message={status}
          onDismiss={() => setStatus('')}
        />

      </div>

    </div>
  );
}

export default DealerDashboard;