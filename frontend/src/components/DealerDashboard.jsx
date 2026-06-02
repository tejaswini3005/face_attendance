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

const MODE_LMS = "lms";
const MODE_AUTO = "auto";

function safeErrorMsg(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  if (typeof err === "object") {
    if (Array.isArray(err))
      return err.map((e) => e?.msg || JSON.stringify(e)).join(", ");
    return err.message || err.detail || JSON.stringify(err);
  }
  return String(err);
}

// ─────────────────────────────────────────────────────────────
// ✏️ ManualAttendanceForm
// ─────────────────────────────────────────────────────────────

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
      await api.post("attendance/logs/manual", {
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
          }}
        >
          {manualMsg}
        </p>
      )}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// 📍 DealerLocationManager — set/view dealer GPS + overrides
// ─────────────────────────────────────────────────────────────

function DealerLocationManager() {
  const [savedLocation, setSavedLocation] = useState(null); // { latitude, longitude, radius_meters }
  const [fetchingGPS, setFetchingGPS] = useState(false);
  const [savingLocation, setSavingLocation] = useState(false);
  const [locationMsg, setLocationMsg] = useState("");
  const [radiusInput, setRadiusInput] = useState(100);

  // Override form
  const [overrides, setOverrides] = useState([]);
  const [overrideEmpId, setOverrideEmpId] = useState("");
  const [overrideLat, setOverrideLat] = useState("");
  const [overrideLon, setOverrideLon] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [overrideUntil, setOverrideUntil] = useState("");
  const [overrideMsg, setOverrideMsg] = useState("");
  const [savingOverride, setSavingOverride] = useState(false);

  // Load saved dealer location and active overrides
  useEffect(() => {
    api
      .get("dealer/location")
      .then((res) => {
        if (res.data.location_set) setSavedLocation(res.data);
        setRadiusInput(res.data.radius_meters || 100);
      })
      .catch(() => {});

    fetchOverrides();
  }, []);

  const fetchOverrides = () => {
    api
      .get("employees/location-overrides/active")
      .then((res) => setOverrides(res.data.overrides || []))
      .catch(() => setOverrides([]));
  };

  const handleSetCurrentLocation = () => {
    if (!navigator.geolocation) {
      setLocationMsg("❌ Geolocation not supported by your browser.");
      return;
    }
    setFetchingGPS(true);
    setLocationMsg("📍 Fetching your current GPS location…");

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const { latitude, longitude } = pos.coords;
        setFetchingGPS(false);
        setSavingLocation(true);
        setLocationMsg("💾 Saving location…");

        try {
          await api.put("dealer/location", {
            latitude,
            longitude,
            radius_meters: radiusInput,
          });
          setSavedLocation({
            latitude,
            longitude,
            radius_meters: radiusInput,
            location_set: true,
          });
          setLocationMsg(
            `✅ Location saved! (${latitude.toFixed(5)}, ${longitude.toFixed(5)})`,
          );
        } catch (err) {
          setLocationMsg(`❌ Failed to save: ${extractError(err)}`);
        } finally {
          setSavingLocation(false);
        }
      },
      (err) => {
        setFetchingGPS(false);
        setLocationMsg(`❌ Location access denied: ${err.message}`);
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const handleGrantOverride = async (e) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(overrideEmpId)) {
      setOverrideMsg("❌ Employee ID must be 6 digits.");
      return;
    }
    if (!overrideLat || !overrideLon || !overrideReason) {
      setOverrideMsg("❌ Please fill all required fields.");
      return;
    }

    setSavingOverride(true);
    setOverrideMsg("");

    try {
      await api.post(`employees/${overrideEmpId}/location-override`, {
        employee_id: overrideEmpId,
        override_latitude: parseFloat(overrideLat),
        override_longitude: parseFloat(overrideLon),
        reason: overrideReason,
        valid_until: overrideUntil || null,
      });
      setOverrideMsg("✅ Location override granted!");
      setOverrideEmpId("");
      setOverrideLat("");
      setOverrideLon("");
      setOverrideReason("");
      setOverrideUntil("");
      fetchOverrides();
    } catch (err) {
      setOverrideMsg(`❌ Failed: ${extractError(err)}`);
    } finally {
      setSavingOverride(false);
    }
  };

  const handleRevokeOverride = async (overrideId) => {
    try {
      await api.delete(`employees/location-override/${overrideId}`);
      setOverrides((prev) => prev.filter((o) => o.id !== overrideId));
    } catch (err) {
      setOverrideMsg(`❌ Revoke failed: ${extractError(err)}`);
    }
  };

  const handleUseEmployeeLocation = () => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      setOverrideLat(pos.coords.latitude.toFixed(6));
      setOverrideLon(pos.coords.longitude.toFixed(6));
    });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "24px" }}>
      {/* ── Dealer Location Card ── */}
      <div className={styles.manualFormCard}>
        <h4 className={styles.manualFormTitle}>📍 My Dealer Location</h4>
        <p style={{ fontSize: "0.85rem", color: "#666", marginBottom: "12px" }}>
          Employees must be within this radius to mark attendance.
        </p>

        {savedLocation?.location_set && (
          <div
            style={{
              padding: "10px 14px",
              borderRadius: "8px",
              backgroundColor: "#f0fdf4",
              border: "1px solid #86efac",
              fontSize: "0.85rem",
              color: "#15803d",
              marginBottom: "12px",
            }}
          >
            ✅ <strong>Current location:</strong> (
            {savedLocation.latitude?.toFixed(5)},{" "}
            {savedLocation.longitude?.toFixed(5)}) — radius{" "}
            <strong>{savedLocation.radius_meters}m</strong>
          </div>
        )}

        <div
          style={{
            display: "flex",
            gap: "12px",
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <label
            style={{ fontSize: "0.85rem", color: "#555", whiteSpace: "nowrap" }}
          >
            Radius (meters):
          </label>
          <input
            type="number"
            min="10"
            max="5000"
            value={radiusInput}
            onChange={(e) => setRadiusInput(Number(e.target.value))}
            className={styles.input}
            style={{ width: "100px" }}
          />
          <button
            onClick={handleSetCurrentLocation}
            disabled={fetchingGPS || savingLocation}
            className={styles.manualBtn}
          >
            {fetchingGPS
              ? "📡 Fetching GPS…"
              : savingLocation
                ? "💾 Saving…"
                : "📍 Set My Current Location"}
          </button>
        </div>

        {locationMsg && (
          <p
            style={{
              marginTop: "10px",
              fontSize: "0.85rem",
              fontWeight: "600",
              color: locationMsg.startsWith("❌") ? "#b91c1c" : "#15803d",
            }}
          >
            {locationMsg}
          </p>
        )}
      </div>

      {/* ── Grant Location Override Card ── */}
      <div className={styles.manualFormCard}>
        <h4 className={styles.manualFormTitle}>🔓 Grant Location Override</h4>
        <p style={{ fontSize: "0.85rem", color: "#666", marginBottom: "12px" }}>
          Allow an employee to mark attendance from a different location (e.g.
          client site or WFH).
        </p>

        <form onSubmit={handleGrantOverride} className={styles.manualForm}>
          <div className={styles.manualInputGroup}>
            <label className={styles.label}>Employee LMS ID *</label>
            <input
              type="text"
              placeholder="e.g. 123456"
              maxLength="6"
              value={overrideEmpId}
              onChange={(e) =>
                setOverrideEmpId(e.target.value.replace(/\D/g, ""))
              }
              className={styles.input}
              required
            />
          </div>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "1fr 1fr",
              gap: "12px",
            }}
          >
            <div className={styles.manualInputGroup} style={{ flex: 1 }}>
              <label className={styles.label}>Override Latitude *</label>
              <input
                type="number"
                step="any"
                placeholder="e.g. 18.5204"
                value={overrideLat}
                onChange={(e) => setOverrideLat(e.target.value)}
                className={styles.input}
                required
              />
            </div>
            <div className={styles.manualInputGroup}>
              <label className={styles.label}>Override Longitude *</label>
              <input
                type="number"
                step="any"
                placeholder="e.g. 73.8567"
                value={overrideLon}
                onChange={(e) => setOverrideLon(e.target.value)}
                className={styles.input}
                required
              />
            </div>
          </div>

          <button
            type="button"
            onClick={handleUseEmployeeLocation}
            style={{
              fontSize: "0.78rem",
              color: "#2563eb",
              background: "none",
              border: "none",
              cursor: "pointer",
              padding: "0 0 8px 0",
              textDecoration: "underline",
            }}
          >
            📡 Use my current GPS coordinates
          </button>

          <div className={styles.manualInputGroup}>
            <label className={styles.label}>Reason *</label>
            <input
              type="text"
              placeholder="e.g. Working from client site this week"
              value={overrideReason}
              onChange={(e) => setOverrideReason(e.target.value)}
              className={styles.input}
              required
            />
          </div>

          <div className={styles.manualInputGroup}>
            <label className={styles.label}>Valid Until (optional)</label>
            <input
              type="datetime-local"
              value={overrideUntil}
              onChange={(e) => setOverrideUntil(e.target.value)}
              className={styles.input}
            />
          </div>

          <button
            type="submit"
            className={styles.manualBtn}
            disabled={savingOverride}
          >
            {savingOverride ? "Saving…" : "Grant Override"}
          </button>
        </form>

        {overrideMsg && (
          <p
            style={{
              marginTop: "10px",
              fontSize: "0.85rem",
              fontWeight: "600",
              color: overrideMsg.startsWith("❌") ? "#b91c1c" : "#15803d",
            }}
          >
            {overrideMsg}
          </p>
        )}
      </div>

      {/* ── Active Overrides List ── */}
      {overrides.length > 0 && (
        <div className={styles.manualFormCard}>
          <h4 className={styles.manualFormTitle}>
            📋 Active Location Overrides
          </h4>
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: "10px",
              marginTop: "8px",
            }}
          >
            {overrides.map((o) => (
              <div
                key={o.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  padding: "10px 14px",
                  borderRadius: "8px",
                  backgroundColor: "#fffbeb",
                  border: "1px solid #fcd34d",
                  fontSize: "0.83rem",
                  gap: "12px",
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <strong>{o.employee_name}</strong> ({o.employee_id})
                  <br />
                  <span style={{ color: "#555" }}>
                    📍 ({o.override_latitude?.toFixed(4)},{" "}
                    {o.override_longitude?.toFixed(4)}){" — "}
                    {o.reason}
                  </span>
                  <br />
                  <span style={{ color: "#888", fontSize: "0.78rem" }}>
                    Approved by: {o.approved_by}
                    {o.valid_until
                      ? ` · Expires: ${new Date(o.valid_until).toLocaleString()}`
                      : " · No expiry"}
                  </span>
                </div>
                <button
                  onClick={() => handleRevokeOverride(o.id)}
                  style={{
                    padding: "4px 10px",
                    borderRadius: "6px",
                    fontSize: "0.78rem",
                    backgroundColor: "#fee2e2",
                    color: "#b91c1c",
                    border: "1px solid #fca5a5",
                    cursor: "pointer",
                    whiteSpace: "nowrap",
                  }}
                >
                  Revoke
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────
// 📸 AttendanceVerifier
// ─────────────────────────────────────────────────────────────

function AttendanceVerifier() {
  const [mode, setMode] = useState(MODE_LMS);
  const [lmsInput, setLmsInput] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [result, setResult] = useState(null);
  const [camError, setCamError] = useState("");

  // ✅ GPS state
  const [location, setLocation] = useState(null);
  const [locationStatus, setLocationStatus] = useState("idle");

  const videoRef = useRef(null);
  const streamRef = useRef(null);

  // Fetch GPS when verifier mounts
  useEffect(() => {
    if (!navigator.geolocation) return;
    setLocationStatus("fetching");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocation({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
        });
        setLocationStatus("success");
      },
      () => setLocationStatus("denied"),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  }, []);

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
    if (newMode === MODE_AUTO) setTimeout(() => startCamera(), 100);
  };

  useEffect(() => () => stopCamera(), [stopCamera]);

  useEffect(() => {
    if (cameraActive && streamRef.current && videoRef.current) {
      const video = videoRef.current;
      video.srcObject = streamRef.current;
      video.muted = true;
      video.playsInline = true;
      video.play().catch(console.error);
    }
  }, [cameraActive]);

  const captureAndVerify = async () => {
    if (!videoRef.current || capturing) return;
    setCapturing(true);
    setResult(null);

    const video = videoRef.current;
    let attempts = 0;
    while ((video.videoWidth === 0 || video.readyState < 2) && attempts < 15) {
      await new Promise((r) => setTimeout(r, 100));
      attempts++;
    }

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    canvas.getContext("2d").drawImage(video, 0, 0);

    try {
      let res;

      if (mode === MODE_LMS) {
        // ✅ Send as FormData with GPS
        const blob = await new Promise((r) =>
          canvas.toBlob(r, "image/jpeg", 0.95),
        );
        const fd = new FormData();
        fd.append("file", blob, "verify.jpg");
        fd.append("employee_id", lmsInput.trim());
        if (location) {
          fd.append("latitude", location.latitude.toString());
          fd.append("longitude", location.longitude.toString());
        }
        res = await api.post("attendance/verify", fd);
      } else {
        // ✅ Auto search with GPS
        const blob = await new Promise((r) =>
          canvas.toBlob(r, "image/jpeg", 0.95),
        );
        const fd = new FormData();
        fd.append("file", blob, "auto_search.jpg");
        if (location) {
          fd.append("latitude", location.latitude.toString());
          fd.append("longitude", location.longitude.toString());
        }
        res = await api.post("attendance/auto-search", fd);
      }

      stopCamera();
      setResult({ success: true, ...res.data });
      window.dispatchEvent(new CustomEvent("attendance:verified"));
    } catch (err) {
      stopCamera();
      const detail = err?.response?.data?.detail;
      const msg = safeErrorMsg(detail) || err?.message || "Verification failed";
      setResult({ error: msg, code: err?.response?.data?.detail?.code });
    } finally {
      setCapturing(false);
    }
  };

  const handleRetry = () => {
    stopCamera(); // ensures cameraActive goes false first
    setResult(null);
    startCamera(); // getUserMedia runs async → cameraActive goes true → useEffect fires
  };

  const lmsReady = mode === MODE_LMS && lmsInput.trim().length > 0;

  return (
    <div className={styles.verifySection}>
      {/* Location status banner */}
      {locationStatus !== "idle" && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: "8px",
            padding: "6px 12px",
            borderRadius: "8px",
            fontSize: "0.8rem",
            marginBottom: "12px",
            ...(locationStatus === "success"
              ? {
                  backgroundColor: "#f0fdf4",
                  border: "1px solid #86efac",
                  color: "#15803d",
                }
              : locationStatus === "fetching"
                ? {
                    backgroundColor: "#fefce8",
                    border: "1px solid #fde047",
                    color: "#854d0e",
                  }
                : {
                    backgroundColor: "#fff7ed",
                    border: "1px solid #fdba74",
                    color: "#9a3412",
                  }),
          }}
        >
          {locationStatus === "success" &&
            `📍 Location: (${location?.latitude?.toFixed(4)}, ${location?.longitude?.toFixed(4)})`}
          {locationStatus === "fetching" && "⏳ Fetching your location…"}
          {locationStatus === "denied" &&
            "⚠️ Location denied — attendance may fail if geofencing is required"}
        </div>
      )}

      {/* Mode toggle */}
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
                <strong>
                  {result.code === "OUT_OF_RANGE"
                    ? "Outside Allowed Area"
                    : "Verification Failed"}
                </strong>
                <p>{safeErrorMsg(result.error)}</p>
                {result.code === "OUT_OF_RANGE" && (
                  <p
                    style={{
                      fontSize: "0.8rem",
                      color: "#9a3412",
                      marginTop: "4px",
                    }}
                  >
                    You are too far from your dealer's location. Contact your
                    dealer if you need a location override.
                  </p>
                )}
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
                    {result.distance_meters != null && (
                      <tr>
                        <td>📍 Distance</td>
                        <td>
                          <strong>{result.distance_meters}m from dealer</strong>
                        </td>
                      </tr>
                    )}
                    {result.location_overridden && (
                      <tr>
                        <td>🔓 Override</td>
                        <td>
                          <strong style={{ color: "#f0a500" }}>
                            Location override active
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

// ─────────────────────────────────────────────────────────────
// 🏠 DealerDashboard — main component
// ─────────────────────────────────────────────────────────────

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
  const [updateFaceFor, setUpdateFaceFor] = useState(null);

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

  // ── Screens ──

  if (mode === "verify")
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

  if (mode === "register")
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

  if (mode === "manage")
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

  if (mode === "reports")
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Attendance Reports</h2>
          </div>
          <AttendanceDashboard
            canModify={false}
            showManualEntry={false}
            showExport={can("access_reports")}
          />
        </div>
      </div>
    );

  if (mode === "attendance")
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

  if (mode === "modify_attendance")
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

  // ✅ NEW: Location management screen
  if (mode === "location")
    return (
      <div className={styles.screen}>
        <div className={styles.screenContainer}>
          <div className={styles.screenHeader}>
            <button onClick={() => setMode(null)} className={styles.backButton}>
              ‹
            </button>
            <h2>Location Settings</h2>
          </div>
          <DealerLocationManager />
        </div>
      </div>
    );

  // ── Main menu ──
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
          {/* ✅ NEW: Location settings — always visible to dealer */}
          <button
            onClick={() => setMode("location")}
            className={styles.menuCard}
          >
            📍 Location Settings
          </button>
        </div>

        <StatusBanner message={status} onDismiss={() => setStatus("")} />
      </div>
    </div>
  );
}

export default DealerDashboard;
