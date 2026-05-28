// src/components/SuperDashboard.jsx
import React, { useState, useEffect, useRef, useCallback } from 'react';
import { EmployeeTable } from './EmployeeTable';
import { RegisterEmployeeForm } from './RegisterEmployeeForm';
import { FaceUpdateModal } from './FaceUpdateModal';
import StatusBanner from './common/StatusBanner';
import Spinner from './common/Spinner';
import { useEmployees } from '../hooks/useEmployees';
import api, { clearAuth, extractError } from '../api';
import styles from './SuperDashboard.module.css';

/* ─────────────────────────────────────────────
   Verification Mode Constants
───────────────────────────────────────────── */
const MODE_LMS  = 'lms';
const MODE_AUTO = 'auto';

/* ─────────────────────────────────────────────
   Helper: safely stringify an error for display
───────────────────────────────────────────── */
function safeErrorMsg(err) {
  if (!err) return 'Unknown error';
  if (typeof err === 'string') return err;
  if (typeof err === 'object') {
    // FastAPI validation error array: [{type, loc, msg, input}]
    if (Array.isArray(err)) {
      return err.map((e) => e?.msg || JSON.stringify(e)).join(', ');
    }
    return err.message || err.detail || JSON.stringify(err);
  }
  return String(err);
}

/* ─────────────────────────────────────────────
   AttendanceVerifier – self-contained sub-component
   Handles both LMS-ID mode and Auto-Search mode
───────────────────────────────────────────── */
function AttendanceVerifier() {
  const [mode, setMode]               = useState(MODE_LMS);
  const [lmsInput, setLmsInput]       = useState('');
  const [cameraActive, setCameraActive] = useState(false);
  const [capturing, setCapturing]     = useState(false);
  const [result, setResult]           = useState(null);
  const [camError, setCamError]       = useState('');
  const videoRef  = useRef(null);
  const streamRef = useRef(null);

  /* ── Camera helpers ── */
  const startCamera = useCallback(async () => {
    setCamError('');
    setResult(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        // Wait for video to be fully ready so first frame is not black
        await new Promise((resolve) => {
          videoRef.current.onloadedmetadata = resolve;
        });
      }
      setCameraActive(true);
    } catch {
      setCamError('Camera access denied or unavailable.');
    }
  }, []);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setCameraActive(false);
  }, []);

  /* Switch mode — stop camera, reset state */
  const switchMode = (newMode) => {
    stopCamera();
    setResult(null);
    setLmsInput('');
    setCamError('');
    setMode(newMode);
    // Auto mode: start camera immediately
    if (newMode === MODE_AUTO) {
      setTimeout(() => startCamera(), 100);
    }
  };

  /* Cleanup on unmount */
  useEffect(() => () => stopCamera(), [stopCamera]);

  /* ── Capture & verify ── */
  const captureAndVerify = async () => {
    if (!videoRef.current) return;

    // Extra delay so camera sensor has time to expose properly
    await new Promise((resolve) => setTimeout(resolve, 400));

    setCapturing(true);
    setResult(null);

    const video  = videoRef.current;
    const canvas = document.createElement('canvas');
    canvas.width  = video.videoWidth  || 640;
    canvas.height = video.videoHeight || 480;
    canvas.getContext('2d').drawImage(video, 0, 0);

    canvas.toBlob(async (blob) => {
      const fd = new FormData();
      fd.append('file', blob, 'capture.jpg');

      try {
        let res;
        if (mode === MODE_LMS) {
          fd.append('employee_id', lmsInput.trim());
          res = await api.post('/attendance/verify', fd);
        } else {
          res = await api.post('/attendance/auto-search', fd);
        }
        stopCamera();
        setResult({ success: true, ...res.data });
      } catch (err) {
        const detail = err?.response?.data?.detail;
        const msg    = safeErrorMsg(detail) || err?.message || 'Verification failed';
        setResult({ error: msg });
      } finally {
        setCapturing(false);
      }
    }, 'image/jpeg', 0.95);
  };

  const handleRetry = () => {
    setResult(null);
    startCamera();
  };

  const lmsReady = mode === MODE_LMS && lmsInput.trim().length > 0;

  return (
    <div className={styles.verifySection}>

      {/* ── Mode Toggle ── */}
      <div className={styles.modeToggle}>
        <button
          className={`${styles.modeBtn} ${mode === MODE_LMS ? styles.modeBtnActive : ''}`}
          onClick={() => switchMode(MODE_LMS)}
        >
          <span className={styles.modeBtnIcon}>🪪</span>
          <span>
            <strong>Mode 1</strong>
            <small>LMS ID + Face</small>
          </span>
        </button>
        <button
          className={`${styles.modeBtn} ${mode === MODE_AUTO ? styles.modeBtnActive : ''}`}
          onClick={() => switchMode(MODE_AUTO)}
        >
          <span className={styles.modeBtnIcon}>🔎</span>
          <span>
            <strong>Mode 2</strong>
            <small>Auto Vector Search</small>
          </span>
        </button>
      </div>

      {/* ── Mode description ── */}
      <p className={styles.modeDesc}>
        {mode === MODE_LMS
          ? "Enter the employee's LMS ID, activate camera, then capture to verify."
          : 'Capture face directly — system searches the vector database automatically (≥ 90% similarity).'}
      </p>

      {/* ── LMS Input (Mode 1 only) ── */}
      {mode === MODE_LMS && (
        <div className={styles.lmsRow}>
          <input
            className={styles.input}
            placeholder="Enter LMS ID…"
            value={lmsInput}
            onChange={(e) => setLmsInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && lmsReady && !cameraActive && startCamera()}
          />
          <button
            className={styles.primaryBtn}
            onClick={startCamera}
            disabled={!lmsReady || cameraActive}
          >
            {cameraActive ? '📷 Camera On' : '📷 Activate Camera'}
          </button>
        </div>
      )}

      {/* ── Camera Error ── */}
      {camError && <p className={styles.camError}>⚠️ {camError}</p>}

      {/* ── Camera Portal ── */}
      {cameraActive && !result && (
        <div className={styles.cameraPortal}>
          <div className={styles.videoWrapper}>
            <video ref={videoRef} autoPlay muted playsInline className={styles.video} />
            <div className={styles.videoOverlay} />
            <div className={styles.focusFrame} />
          </div>
          <div className={styles.captureRow}>
            <button
              className={styles.captureBtn}
              onClick={captureAndVerify}
              disabled={capturing}
            >
              {capturing
                ? <><span className={styles.captureSpinner} /> Verifying…</>
                : '📸 Capture & Verify'}
            </button>
            <button className={styles.cancelCamBtn} onClick={stopCamera}>Cancel</button>
          </div>
        </div>
      )}

      {/* ── Result ── */}
      {result && (
        <div className={`${styles.resultCard} ${result.error ? styles.resultError : styles.resultSuccess}`}>
          {result.error ? (
            <>
              <span className={styles.resultIcon}>❌</span>
              <div>
                <strong>Verification Failed</strong>
                <p>{safeErrorMsg(result.error)}</p>
              </div>
            </>
          ) : (
            <>
              <span className={styles.resultIcon}>✅</span>
              <div className={styles.resultInfo}>
                <strong>{result.message || 'Attendance Marked Successfully'}</strong>
                <table className={styles.resultTable}>
                  <tbody>
                    <tr>
                      <td>👤 Name</td>
                      <td><strong>{result.employee_name}</strong></td>
                    </tr>
                    <tr>
                      <td>🪪 LMS ID</td>
                      <td><strong>{result.lms_id || result.employee_id}</strong></td>
                    </tr>
                    {result.similarity != null && (
                      <tr>
                        <td>📊 Similarity</td>
                        <td><strong>{(result.similarity * 100).toFixed(1)}%</strong></td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </>
          )}
          <button className={styles.retryBtn} onClick={handleRetry}>Try Again</button>
        </div>
      )}
    </div>
  );
}

/* ─────────────────────────────────────────────
   SuperDashboard – main component
───────────────────────────────────────────── */
function SuperDashboard({ setUser }) {
  const {
    employees, loading, error, setError,
    fetchEmployees, updateEmployeeName, deleteEmployee,
  } = useEmployees();

  const [users, setUsers]                 = useState([]);
  const [userMsg, setUserMsg]             = useState('');
  const [showAddForm, setShowAddForm]     = useState(false);
  const [updateFaceFor, setUpdateFaceFor] = useState(null);
  const [searchLmsId, setSearchLmsId]     = useState('');
  const [searchResult, setSearchResult]   = useState(null);
  const [newUsername, setNewUsername]     = useState('');
  const [newPassword, setNewPassword]     = useState('');
  const [newRole, setNewRole]             = useState('dealer');

  useEffect(() => {
    fetchEmployees();
    fetchUsers();
  }, []);

  useEffect(() => {
    if (error) setUserMsg(error);
  }, [error]);

  const fetchUsers = async () => {
    try {
      const res = await api.get('/admin/users');
      setUsers(res.data);
    } catch (err) {
      setUserMsg(`❌ Failed to load users: ${extractError(err)}`);
    }
  };

  const handleSearch = async () => {
    if (!searchLmsId.trim()) return;
    setSearchResult(null);
    try {
      const res = await api.get(`/admin/search/${searchLmsId.trim()}`);
      setSearchResult(res.data);
    } catch (err) {
      setSearchResult({ error: extractError(err) });
    }
  };

  const handleUpdateFace = async (empId, formData) => {
    await api.put(`/employees/${empId}/face`, formData);
    setUserMsg('✅ Face updated');
  };

  const handleCreateUser = async () => {
    if (!newUsername.trim() || !newPassword.trim()) {
      setUserMsg('❌ Username and password required');
      return;
    }
    const fd = new FormData();
    fd.append('username', newUsername.trim());
    fd.append('password', newPassword);
    fd.append('role', newRole);
    try {
      await api.post('/admin/users', fd);
      setUserMsg(`✅ User "${newUsername}" created`);
      setNewUsername('');
      setNewPassword('');
      setNewRole('dealer');
      fetchUsers();
    } catch (err) {
      setUserMsg(`❌ Create failed: ${extractError(err)}`);
    }
  };

  const handleDeleteUser = async (userId, username) => {
    if (!window.confirm(`Delete user "${username}"?`)) return;
    try {
      await api.delete(`/admin/users/${userId}`);
      setUserMsg(`✅ User "${username}" deleted`);
      fetchUsers();
    } catch (err) {
      setUserMsg(`❌ Delete failed: ${extractError(err)}`);
    }
  };

  const handleRegister = async (formData) => {
    await api.post('/register', formData);
    fetchEmployees();
  };

  const handleLogout = () => {
    clearAuth();
    setUser(null);
  };

  const extraColumns = [
    {
      label: 'Registered',
      render: (emp) => new Date(emp.created_at).toLocaleString(),
    },
    {
      label: 'Actions',
      render: (emp) => (
        <button
          onClick={() => setUpdateFaceFor(emp.employee_id)}
          className={styles.updateFaceBtn}
        >
          Update Face
        </button>
      ),
    },
  ];

  return (
    <div className={styles.dashboard}>
      <div className={styles.container}>

        {/* ── Header ── */}
        <div className={styles.header}>
          <div>
            <h1 className={styles.title}>Super Dashboard</h1>
            <p className={styles.sub}>Full system administration</p>
          </div>
          <button onClick={handleLogout} className={styles.logoutBtn}>Logout</button>
        </div>

        {/* ── Search Card ── */}
        <div className={styles.card}>
          <h3 className={styles.cardTitle}>🔍 Search Employee by LMS ID</h3>
          <div className={styles.searchRow}>
            <input
              type="text"
              value={searchLmsId}
              onChange={(e) => setSearchLmsId(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
              className={styles.input}
              placeholder="Enter LMS ID…"
            />
            <button onClick={handleSearch} className={styles.primaryBtn}>Search</button>
          </div>
          {searchResult && (
            <div className={styles.resultBox}>
              {searchResult.error ? (
                <p className={styles.errorText}>❌ {safeErrorMsg(searchResult.error)}</p>
              ) : (
                <table className={styles.infoTable}>
                  <tbody>
                    <tr><th>LMS ID</th><td>{searchLmsId}</td></tr>
                    <tr><th>Name</th><td>{searchResult.name}</td></tr>
                    <tr><th>Registered</th><td>{searchResult.exists ? '✅ Yes' : '❌ No'}</td></tr>
                    <tr><th>Attended</th><td>{searchResult.verified ? '✅ Yes' : '❌ No'}</td></tr>
                    <tr><th>Last Verification</th><td>{searchResult.timestamp || 'Never'}</td></tr>
                  </tbody>
                </table>
              )}
            </div>
          )}
        </div>

        {/* ── Attendance Verification Card ── */}
        <div className={styles.card}>
          <h3 className={styles.cardTitle}>🎯 Attendance Verification</h3>
          <AttendanceVerifier />
        </div>

        {/* ── Employee Records Card ── */}
        <div className={styles.card}>
          <div className={styles.flexBetween}>
            <h3 className={styles.cardTitle}>📋 Employee Records</h3>
            <button onClick={() => setShowAddForm(true)} className={styles.addBtn}>
              ➕ Add New Employee
            </button>
          </div>
          <StatusBanner message={userMsg} onDismiss={() => setUserMsg('')} />
          {loading ? (
            <div className={styles.loadingRow}><Spinner /> Loading…</div>
          ) : (
            <EmployeeTable
              employees={employees}
              onUpdateName={updateEmployeeName}
              onDelete={deleteEmployee}
              extraColumns={extraColumns}
            />
          )}
        </div>

        {/* ── System Users Card ── */}
        <div className={styles.card}>
          <h3 className={styles.cardTitle}>👥 System Users</h3>
          <div className={styles.userFormRow}>
            <input
              placeholder="Username"
              value={newUsername}
              onChange={(e) => setNewUsername(e.target.value)}
              className={styles.input}
            />
            <input
              type="password"
              placeholder="Password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className={styles.input}
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value)}
              className={styles.select}
            >
              <option value="dealer">Dealer</option>
              <option value="super">Super User</option>
            </select>
            <button onClick={handleCreateUser} className={styles.primaryBtn}>Add User</button>
          </div>
          <div className={styles.tableResponsive}>
            <table className={styles.userTable}>
              <thead>
                <tr>
                  <th>ID</th><th>Username</th><th>Role</th><th>Created</th><th></th>
                </tr>
              </thead>
              <tbody>
                {users.length === 0 ? (
                  <tr><td colSpan={5} className={styles.emptyRow}>No users found.</td></tr>
                ) : users.map((u) => (
                  <tr key={u.id}>
                    <td>{u.id}</td>
                    <td>{u.username}</td>
                    <td>{u.role === 'super' ? '👑 Super' : '🔹 Dealer'}</td>
                    <td>{new Date(u.created_at).toLocaleString()}</td>
                    <td>
                      <button
                        onClick={() => handleDeleteUser(u.id, u.username)}
                        className={styles.dangerBtnSm}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

      </div>

      {/* ── Modals ── */}
      {showAddForm && (
        <div className={styles.modalOverlay} onClick={() => setShowAddForm(false)}>
          <div className={styles.modalCard} onClick={(e) => e.stopPropagation()}>
            <RegisterEmployeeForm
              onRegister={handleRegister}
              onCancel={() => setShowAddForm(false)}
            />
          </div>
        </div>
      )}

      {updateFaceFor && (
        <FaceUpdateModal
          employeeId={updateFaceFor}
          onCapture={handleUpdateFace}
          onClose={() => setUpdateFaceFor(null)}
        />
      )}
    </div>
  );
}

export default SuperDashboard;