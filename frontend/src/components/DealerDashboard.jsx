// src/components/DealerDashboard.jsx
import React, { useState, useEffect, useRef, useCallback } from "react";
import FacePrefilter from "./FacePrefilter";
import { EmployeeTable } from "./EmployeeTable";
import { RegisterEmployeeForm } from "./RegisterEmployeeForm";
import StatusBanner from "./common/StatusBanner";
import Spinner from "./common/Spinner";
import { useEmployees } from "../hooks/useEmployees";
import api, { clearAuth, extractError } from "../api";
import styles from "./DealerDashboard.module.css";

/* ─────────────────────────────────────────────
   Verification Mode Constants
───────────────────────────────────────────── */
const MODE_LMS = "lms";
const MODE_AUTO = "auto";

/* ─────────────────────────────────────────────
   Helper: safely stringify an error for display
───────────────────────────────────────────── */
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
   AttendanceVerifier – self-contained sub-component
   Handles both LMS-ID mode and Auto-Search mode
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

  /* ── Camera helpers ── */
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
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await new Promise((resolve) => {
          videoRef.current.onloadedmetadata = resolve;
        });
      }
      setCameraActive(true);
    } catch {
      setCamError("Camera access denied or unavailable.");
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
    setLmsInput("");
    setCamError("");
    setMode(newMode);
    if (newMode === MODE_AUTO) {
      setTimeout(() => startCamera(), 100);
    }
  };

  /* Cleanup on unmount */
  useEffect(() => () => stopCamera(), [stopCamera]);

  /* ── Capture & verify ── */
  const captureAndVerify = async () => {
    if (!videoRef.current) return;

    await new Promise((resolve) => setTimeout(resolve, 400));

    setCapturing(true);
    setResult(null);

    const video = videoRef.current;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;
    canvas.getContext("2d").drawImage(video, 0, 0);

    try {
      let res;

      if (mode === MODE_LMS) {
        // JSON + base64 — matches backend VerifyRequest model
        const b64 = canvas.toDataURL("image/jpeg", 0.95);
        res = await api.post("/attendance/verify", {
          employee_id: lmsInput.trim(),
          image: b64,
        });
      } else {
        // FormData — matches backend auto-search UploadFile
        const blob = await new Promise((resolve) =>
          canvas.toBlob(resolve, "image/jpeg", 0.95),
        );
        const fd = new FormData();
        fd.append("file", blob, "capture.jpg");
        res = await api.post("/attendance/auto-search", fd);
      }

      stopCamera();
      setResult({ success: true, ...res.data });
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
      {/* ── Mode Toggle ── */}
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

      {/* ── Mode description ── */}
      <p className={styles.modeDesc}>
        {mode === MODE_LMS
          ? "Enter your LMS ID, activate the camera, then capture to verify."
          : "Capture face directly — system searches the vector database automatically (≥ 90% similarity)."}
      </p>

      {/* ── LMS Input (Mode 1 only) ── */}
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

      {/* ── Camera Error ── */}
      {camError && <p className={styles.camError}>⚠️ {camError}</p>}

      {/* ── Camera Portal ── */}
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

      {/* ── Result ── */}
      {result && (
        <div
          className={`${styles.resultCard} ${result.error ? styles.resultError : styles.resultSuccess}`}
        >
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
function DealerDashboard({ setUser }) {
  const [mode, setMode] = useState(null);
  const [scanMethod, setScanMethod] = useState(null);
  const [verifyId, setVerifyId] = useState("");
  const {
    employees,
    loading,
    error,
    setError,
    fetchEmployees,
    updateEmployeeName,
    deleteEmployee,
  } = useEmployees();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");

  // ── Permission state ──
  const [permissions, setPermissions] = useState([]);

  useEffect(() => {
    api
      .get("/my-permissions")
      .then((res) => setPermissions(res.data.permissions))
      .catch(() => setPermissions([]));
  }, []);

  const can = (perm) => permissions.includes(perm);

  useEffect(() => {
    if (error) setStatus(error);
  }, [error]);

  useEffect(() => {
    if (mode === "manage") fetchEmployees();
  }, [mode, fetchEmployees]);

  const handleVerifyCapture = async (imageData) => {
    if (scanMethod === "id" && !/^\d{6}$/.test(verifyId)) {
      setStatus("❌ Please enter a valid 6-digit ID first");
      return;
    }
    try {
      setStatus("⌛ Verifying...");
      const payload = {};
      if (scanMethod === "id") payload.employee_id = verifyId;
      if (Array.isArray(imageData)) {
        payload.images = imageData;
      } else {
        payload.image = imageData;
      }
      const response = await api.post("/verify", payload);
      const imageCount = Array.isArray(imageData) ? imageData.length : 1;
      setStatus(
        `✅ Welcome ${response.data.name} (ID: ${response.data.employee_id}) - ${imageCount} image(s) used`,
      );
      setTimeout(() => {
        setMode(null);
        setVerifyId("");
        setScanMethod(null);
      }, 3000);
    } catch (err) {
      setStatus(`❌ Verification failed: ` + extractError(err));
    }
  };

  const handleRegister = async (formData) => {
    try {
      setStatus("⌛ Registering employee...");
      await api.post("/register", formData);
      setStatus("✅ Employee registered successfully");
    } catch (err) {
      setStatus(`❌ Registration failed: ` + extractError(err));
    }
  };

  const handleLogout = () => {
    clearAuth();
    setUser(null);
  };

  const filteredEmployees = employees.filter(
    (emp) =>
      emp.name.toLowerCase().includes(search.toLowerCase()) ||
      emp.employee_id.includes(search),
  );

  if (mode === "verify") {
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button
              onClick={() => {
                setMode(null);
                setVerifyId("");
                setScanMethod(null);
              }}
              className={styles.backButton}
            >
              ‹
            </button>
            <h2>Verify Attendance</h2>
          </div>

          <StatusBanner message={status} onDismiss={() => setStatus("")} />

          <AttendanceVerifier />
          {!scanMethod ? (
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: "15px",
                padding: "20px",
              }}
            >
              <button
                onClick={() => setScanMethod("face")}
                style={{
                  padding: "15px",
                  fontSize: "1.1rem",
                  backgroundColor: "#4CAF50",
                  color: "white",
                  border: "none",
                  borderRadius: "8px",
                  cursor: "pointer",
                }}
              >
                📸 Quick Face Scan (Auto Detect)
              </button>
              <div style={{ textAlign: "center", color: "#666" }}>OR</div>
              <button
                onClick={() => setScanMethod("id")}
                style={{
                  padding: "15px",
                  fontSize: "1.1rem",
                  backgroundColor: "#2196F3",
                  color: "white",
                  border: "none",
                  borderRadius: "8px",
                  cursor: "pointer",
                }}
              >
                🔢 Verify with LMS ID
              </button>
            </div>
          ) : (
            <>
              {scanMethod === "id" && (
                <div style={{ padding: "0 20px 20px", marginTop: "10px" }}>
                  <label
                    style={{
                      display: "block",
                      marginBottom: "8px",
                      fontWeight: "bold",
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
                      setVerifyId(e.target.value.replace(/\D/g, ""))
                    }
                    className={styles.input}
                    style={{
                      fontSize: "1.2rem",
                      textAlign: "center",
                      letterSpacing: "4px",
                    }}
                  />
                </div>
              )}
              <StatusBanner message={status} onDismiss={() => setStatus("")} />
              {scanMethod === "face" ||
              (scanMethod === "id" && verifyId.length === 6) ? (
                <FacePrefilter onCaptureReady={handleVerifyCapture} />
              ) : (
                <div
                  className={styles.placeholder}
                  style={{ textAlign: "center", padding: "20px" }}
                >
                  Please enter your 6-digit ID to start camera
                </div>
              )}
            </>
          )}
        </div>
      </div>
    );
  }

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
            />
          )}
        </div>
      </div>
    );
  }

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
        </div>
        <StatusBanner message={status} onDismiss={() => setStatus("")} />
      </div>
    </div>
  );
}

export default DealerDashboard;
