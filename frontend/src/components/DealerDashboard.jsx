// src/components/DealerDashboard.jsx
import React, { useState, useEffect, useRef, useCallback } from "react";
import { EmployeeTable } from "./EmployeeTable";
import { RegisterEmployeeForm } from "./RegisterEmployeeForm";
import StatusBanner from "./common/StatusBanner";
import Spinner from "./common/Spinner";
import { useEmployees } from "../hooks/useEmployees";
import api, { clearAuth, extractError } from "../api";
import styles from "./DealerDashboard.module.css";
import AttendanceDashboard from "./AttendanceDashboard";
import { FaceUpdateModal } from "./FaceUpdateModal";

/* ─────────────────────────────────────────────
   Verification Mode Constants
───────────────────────────────────────────── */
const MODE_LMS = "lms";
const MODE_AUTO = "auto";

function safeErrorMsg(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  if (typeof err === "object") {
    if (Array.isArray(err)) {
      return err.map((e) => e?.msg || JSON.stringify(e)).join(", ");
    }
    return err.message || err.detail || JSON.stringify(err);
  }
  return String(err);
}

/* ─────────────────────────────────────────────
   ManualAttendanceForm — standalone component
   Used only in "Modify Attendance" mode
───────────────────────────────────────────── */
function ManualAttendanceForm() {
  const [manualEmpId, setManualEmpId] = useState("");
  const [manualStatus, setManualStatus] = useState("present");
  const [manualMsg, setManualMsg] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(manualEmpId)) {
      setManualMsg("❌ LMS ID must be exactly 6 digits.");
      return;
    }
    try {
      await api.post("attendance/logs", {
        employee_id: manualEmpId,
        status: manualStatus,
      });
      setManualMsg("✅ Attendance manually logged successfully!");
      setManualEmpId("");
      setTimeout(() => setManualMsg(""), 3000);
    } catch (err) {
      setManualMsg(`❌ Failed: ${extractError(err)}`);
    }
  };

  return (
    <div className={styles.manualFormCard}>
      <h4 className={styles.manualFormTitle}>✏️ Log Manual Attendance</h4>
      <form onSubmit={handleSubmit} className={styles.manualForm}>
        <div className={styles.manualInputGroup}>
          <label className={styles.label}>6-Digit LMS ID</label>
          <input
            type="text"
            placeholder="e.g. 123456"
            maxLength="6"
            value={manualEmpId}
            onChange={(e) => setManualEmpId(e.target.value.replace(/\D/g, ""))}
            className={styles.input}
            required
          />
        </div>
        <div className={styles.manualInputGroup}>
          <label className={styles.label}>Biometric Status</label>
          <select
            value={manualStatus}
            onChange={(e) => setManualStatus(e.target.value)}
            className={styles.select}
          >
            <option value="present">Present</option>
            <option value="late">Late</option>
            <option value="absent">Absent</option>
          </select>
        </div>
        <button type="submit" className={styles.manualBtn}>
          Log Attendance
        </button>
      </form>
      {manualMsg && (
        <p
          style={{
            marginTop: "10px",
            fontSize: "0.85rem",
            fontWeight: "600",
            color: manualMsg.startsWith("❌") ? "#b91c1c" : "#15803d",
            margin: "10px 0 0 0",
          }}
        >
          {manualMsg}
        </p>
      )}
    </div>
  );
}

/* ─────────────────────────────────────────────
   AttendanceVerifier
───────────────────────────────────────────── */
function AttendanceVerifier() {
  const [mode, setMode] = useState(MODE_LMS);
  const [lmsInput, setLmsInput] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [result, setResult] = useState(null);
  const [camError, setCamError] = useState("");
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const startCamera = useCallback(async () => {
    setCamError("");
    setResult(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: "user",
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
      });
      streamRef.current = stream;
      setCameraActive(true);
    } catch (err) {
      console.error(err);
      setCamError("Camera access denied or unavailable.");
    }
  }, []);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setCameraActive(false);
  }, []);

  const switchMode = (newMode) => {
    stopCamera();
    setResult(null);
    setLmsInput("");
    setCamError("");
    setMode(newMode);
    if (newMode === MODE_AUTO) {
      setTimeout(() => startCamera(), 100);
    }
  };

  useEffect(() => () => stopCamera(), [stopCamera]);

  useEffect(() => {
    if (cameraActive && streamRef.current && videoRef.current) {
      const video = videoRef.current;
      video.srcObject = streamRef.current;
      video.muted = true;
      video.playsInline = true;
      video.play().catch((err) => console.error("Error playing video:", err));
    }
  }, [cameraActive]);

  const captureAndVerify = async () => {
    if (!videoRef.current || capturing) return;

    setCapturing(true);
    setResult(null);

    const video = videoRef.current;

    let attempts = 0;
    while ((video.videoWidth === 0 || video.readyState < 2) && attempts < 15) {
      await new Promise((resolve) => setTimeout(resolve, 100));
      attempts++;
    }

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    const ctx = canvas.getContext("2d");

    ctx.drawImage(video, 0, 0);

    if (attempts > 0) {
      await new Promise((resolve) => setTimeout(resolve, 200));
      ctx.drawImage(video, 0, 0);
    }

    try {
      let res;

      if (mode === MODE_LMS) {
        const b64 = canvas.toDataURL("image/jpeg", 0.95);
        res = await api.post("attendance/verify", {
          employee_id: lmsInput.trim(),
          image: b64,
          capture_timestamp: new Date().toISOString(),
          capture_mode: "single_image_verification",
        });
      } else {
        const blob = await new Promise((resolve) =>
          canvas.toBlob(resolve, "image/jpeg", 0.95),
        );
        const fd = new FormData();
        fd.append("file", blob, "verification_capture.jpg");
        fd.append("capture_timestamp", new Date().toISOString());
        fd.append("capture_mode", "single_image_verification");
        res = await api.post("attendance/auto-search", fd);
      }

      stopCamera();
      setResult({ success: true, ...res.data });
      window.dispatchEvent(new CustomEvent("attendance:verified"));
    } catch (err) {
      const detail = err?.response?.data?.detail;
      const msg = safeErrorMsg(detail) || err?.message || "Verification failed";
      setResult({ error: msg });
    } finally {
      setCapturing(false);
    }
  };

  const handleRetry = () => {
    setResult(null);
    startCamera();
  };

  const lmsReady = mode === MODE_LMS && lmsInput.trim().length > 0;

  return (
    <div className={styles.verifySection}>
      <div className={styles.modeToggle}>
        <button
          className={`${styles.modeBtn} ${mode === MODE_LMS ? styles.modeBtnActive : ""}`}
          onClick={() => switchMode(MODE_LMS)}
        >
          <span className={styles.modeBtnIcon}>🪪</span>
          <span>
            <strong>Mode 1</strong>
            <small>LMS ID + Face</small>
          </span>
        </button>
        <button
          className={`${styles.modeBtn} ${mode === MODE_AUTO ? styles.modeBtnActive : ""}`}
          onClick={() => switchMode(MODE_AUTO)}
        >
          <span className={styles.modeBtnIcon}>🔎</span>
          <span>
            <strong>Mode 2</strong>
            <small>Auto Vector Search</small>
          </span>
        </button>
      </div>

      <p className={styles.modeDesc}>
        {mode === MODE_LMS
          ? "Enter your LMS ID, activate the camera, then capture to verify."
          : "Capture face directly — system searches the vector database automatically (≥ 90% similarity)."}
      </p>

      {mode === MODE_LMS && (
        <div className={styles.lmsRow}>
          <input
            className={styles.input}
            placeholder="Enter LMS ID…"
            value={lmsInput}
            onChange={(e) => setLmsInput(e.target.value)}
            onKeyDown={(e) =>
              e.key === "Enter" && lmsReady && !cameraActive && startCamera()
            }
          />
          <button
            className={styles.primaryBtn}
            onClick={startCamera}
            disabled={!lmsReady || cameraActive}
          >
            {cameraActive ? "📷 Camera On" : "📷 Activate Camera"}
          </button>
        </div>
      )}

      {camError && <p className={styles.camError}>⚠️ {camError}</p>}

      {cameraActive && !result && (
        <div className={styles.cameraPortal}>
          <div className={styles.videoWrapper}>
            <video
              ref={videoRef}
              autoPlay
              muted
              playsInline
              className={styles.video}
            />
            <div className={styles.videoOverlay} />
            <div className={styles.focusFrame} />
          </div>
          <div className={styles.captureRow}>
            <button
              className={styles.captureBtn}
              onClick={captureAndVerify}
              disabled={capturing}
            >
              {capturing ? (
                <>
                  <span className={styles.captureSpinner} /> Verifying…
                </>
              ) : (
                "📸 Capture & Verify"
              )}
            </button>
            <button className={styles.cancelCamBtn} onClick={stopCamera}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {result && (
        <div
          className={`${styles.resultCard} ${result.error ? styles.resultError : styles.resultSuccess}`}
        >
          {result.error ? (
            <>
              <span className={styles.resultIcon}>❌</span>
              <div className={styles.resultInfo}>
                <strong>Verification Failed</strong>
                <p>{safeErrorMsg(result.error)}</p>
              </div>
            </>
          ) : (
            <>
              <span className={styles.resultIcon}>✅</span>
              <div className={styles.resultInfo}>
                <strong>
                  {result.message || "Attendance Marked Successfully"}
                </strong>
                <table className={styles.resultTable}>
                  <tbody>
                    <tr>
                      <td>👤 Name</td>
                      <td>
                        <strong>{result.employee_name}</strong>
                      </td>
                    </tr>
                    <tr>
                      <td>🪪 LMS ID</td>
                      <td>
                        <strong>{result.lms_id || result.employee_id}</strong>
                      </td>
                    </tr>
                    {result.similarity != null && (
                      <tr>
                        <td>📊 Similarity</td>
                        <td>
                          <strong>
                            {(result.similarity * 100).toFixed(1)}%
                          </strong>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </>
          )}
          <button className={styles.retryBtn} onClick={handleRetry}>
            Try Again
          </button>
        </div>
      )}
    </div>
  );
}

/* ─────────────────────────────────────────────
   DealerDashboard – main component
───────────────────────────────────────────── */
function DealerDashboard({ user, setUser }) {
  const [mode, setMode] = useState(null);
  const {
    employees,
    loading,
    error,
    fetchEmployees,
    updateEmployeeName,
    deleteEmployee,
  } = useEmployees();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");

  const [permissions, setPermissions] = useState([]);

  useEffect(() => {
    const fetchPermissions = () => {
      api
        .get("my-permissions")
        .then((res) => setPermissions(res.data.permissions))
        .catch(() => setPermissions([]));
    };

    fetchPermissions();
    const interval = setInterval(fetchPermissions, 5000);
    return () => clearInterval(interval);
  }, []);

  const can = (perm) => permissions.includes(perm);

  useEffect(() => {
    if (error) setStatus(error);
  }, [error]);

  useEffect(() => {
    if (mode === "manage") fetchEmployees();
  }, [mode, fetchEmployees]);

  const handleRegister = async (formData) => {
    try {
      setStatus("⌛ Registering employee...");
      await api.post("register", formData);
      setStatus("✅ Employee registered successfully");
    } catch (err) {
      setStatus(`❌ Registration failed: ` + extractError(err));
    }
  };

  const handleLogout = () => {
    clearAuth();
    setUser(null);
  };

  const [updateFaceFor, setUpdateFaceFor] = useState(null);

  const handleUpdateFace = async (empId, formData) => {
    try {
      setStatus("⌛ Updating face...");
      await api.put(`employees/${empId}/face`, formData);
      setStatus("✅ Face updated successfully");
    } catch (err) {
      setStatus(`❌ Update failed: ${extractError(err)}`);
    }
  };

  const extraColumns = [];
  if (can("update_face_id")) {
    extraColumns.push({
      label: "Actions",
      render: (emp) => (
        <button
          onClick={() => setUpdateFaceFor(emp.employee_id)}
          style={{
            backgroundColor: "#2563eb",
            color: "white",
            border: "none",
            padding: "6px 12px",
            borderRadius: "6px",
            fontSize: "0.85rem",
            fontWeight: "600",
            cursor: "pointer",
            transition: "all 0.2s ease",
          }}
        >
          Update Face
        </button>
      ),
    });
  }

  const filteredEmployees = employees.filter(
    (emp) =>
      emp.name.toLowerCase().includes(search.toLowerCase()) ||
      emp.employee_id.includes(search),
  );

  // ---- Verify mode ----
  if (mode === "verify") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Verify Attendance</h2>
          </div>
          <StatusBanner message={status} onDismiss={() => setStatus("")} />
          <AttendanceVerifier />
        </div>
      </div>
    );
  }

  // ---- Register mode ----
  if (mode === "register") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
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

  // ---- Manage mode ----
  if (mode === "manage") {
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
          <StatusBanner message={status} onDismiss={() => setStatus("")} />
          {loading ? (
            <div className={styles.loadingText}>
              <Spinner /> Loading…
            </div>
          ) : (
            <EmployeeTable
              employees={filteredEmployees}
              onUpdateName={updateEmployeeName}
              onDelete={deleteEmployee}
              extraColumns={extraColumns}
              canEdit={can("add_employee")}
              canDelete={can("delete_employee")}
            />
          )}
          {updateFaceFor && (
            <FaceUpdateModal
              employeeId={updateFaceFor}
              onCapture={handleUpdateFace}
              onClose={() => setUpdateFaceFor(null)}
            />
          )}
        </div>
      </div>
    );
  }

  // ---- Reports mode ----
  if (mode === "reports") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Attendance Reports</h2>
          </div>
          {/* Main menu — read-only attendance view, no manual entry */}
          <AttendanceDashboard
            canModify={false}
            showManualEntry={false}
            showExport={can("access_reports")}
          />
        </div>
      </div>
    );
  }

  // ---- Attendance mode (read-only, no manual entry) ----
  if (mode === "attendance") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Attendance</h2>
          </div>
          <AttendanceDashboard
            canModify={false}
            showManualEntry={false}
            showExport={can("access_reports")}
          />
        </div>
      </div>
    );
  }

  // ---- Modify Attendance mode (manual log form only) ----
  if (mode === "modify_attendance") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Modify Attendance</h2>
          </div>
          <ManualAttendanceForm />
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
          <div className={styles.headerRight}>
            <div className={styles.userBadge}>
              <div className={styles.userAvatar}>
                {user.username?.[0]?.toUpperCase() ?? "?"}
              </div>
              <span className={styles.userName}>{user.username}</span>
            </div>
            <button onClick={handleLogout} className={styles.logoutButton}>
              Logout
            </button>
          </div>
        </div>

        <div className={styles.menuGrid}>
          {can("admin_controls") && (
            <button
              onClick={() => setMode("verify")}
              className={styles.menuCard}
            >
              ✅ Verify Attendance
            </button>
          )}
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
              onClick={() => setMode("modify_attendance")}
              className={styles.menuCard}
            >
              ✏️ Modify Attendance
            </button>
          )}
        </div>
        <StatusBanner message={status} onDismiss={() => setStatus("")} />
      </div>
    </div>
  );
}

export default DealerDashboard;
