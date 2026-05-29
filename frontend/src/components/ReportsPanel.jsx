// src/components/ReportsPanel.jsx
import React, { useState } from "react";
import api from "../api";
import styles from "./DealerDashboard.module.css";

export default function ReportsPanel() {
  const [tab, setTab] = useState("all");          // "all" | "employee"
  const [employeeId, setEmployeeId] = useState("");
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState(false);

  const fetchAll = async () => {
    setLoading(true); setError(""); setLogs([]);
    try {
      const res = await api.get("/attendance/logs");
      setLogs(res.data.logs || res.data || []);
      setSearched(true);
    } catch (e) {
      setError(e?.response?.data?.detail || "Failed to fetch logs.");
    } finally { setLoading(false); }
  };

  const fetchByEmployee = async () => {
    if (!employeeId.trim()) return;
    setLoading(true); setError(""); setLogs([]);
    try {
      const res = await api.get(`/attendance/logs/${employeeId.trim()}`);
      setLogs(res.data.logs || res.data || []);
      setSearched(true);
    } catch (e) {
      setError(e?.response?.data?.detail || "No logs found for this employee.");
    } finally { setLoading(false); }
  };

  const formatDate = (ts) => {
    if (!ts) return "—";
    const d = new Date(ts);
    return isNaN(d) ? ts : d.toLocaleString();
  };

  return (
    <div className={styles.verifySection}>
      <h2 style={{ marginBottom: "1rem" }}>📊 Attendance Reports</h2>
      {/* Tab Toggle */}
      <div className={styles.modeToggle}>
        <button
          className={`${styles.modeBtn} ${tab === "all" ? styles.modeBtnActive : ""}`}
          onClick={() => { setTab("all"); setSearched(false); setLogs([]); setError(""); }}
        >
          <span className={styles.modeBtnIcon}>📋</span>
          <span><strong>All Logs</strong><small>Recent attendance</small></span>
        </button>
        <button
          className={`${styles.modeBtn} ${tab === "employee" ? styles.modeBtnActive : ""}`}
          onClick={() => { setTab("employee"); setSearched(false); setLogs([]); setError(""); }}
        >
          <span className={styles.modeBtnIcon}>🔍</span>
          <span><strong>By Employee</strong><small>Search by LMS ID</small></span>
        </button>
      </div>

      {/* Actions */}
      {tab === "all" && (
        <div className={styles.lmsRow} style={{ marginTop: "1rem" }}>
          <button className={styles.primaryBtn} onClick={fetchAll} disabled={loading}>
            {loading ? "Loading…" : "📥 Load All Logs"}
          </button>
        </div>
      )}

      {tab === "employee" && (
        <div className={styles.lmsRow} style={{ marginTop: "1rem" }}>
          <input
            className={styles.input}
            placeholder="Enter LMS ID…"
            value={employeeId}
            onChange={(e) => setEmployeeId(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && fetchByEmployee()}
          />
          <button className={styles.primaryBtn} onClick={fetchByEmployee} disabled={loading || !employeeId.trim()}>
            {loading ? "Searching…" : "🔍 Search"}
          </button>
        </div>
      )}

      {/* Error */}
      {error && <p className={styles.camError}>⚠️ {error}</p>}

      {/* Results */}
      {searched && !loading && (
        <>
          {logs.length === 0 ? (
            <p style={{ color: "#888", marginTop: "1rem", textAlign: "center" }}>No attendance records found.</p>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", marginTop: "1rem" }}>
                <thead>
                  <tr style={{ borderBottom: "2px solid #e0e0e0", textAlign: "left" }}>
                    <th style={{ padding: "8px 12px" }}>Employee ID</th>
                    <th style={{ padding: "8px 12px" }}>Status</th>
                    <th style={{ padding: "8px 12px" }}>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((log, i) => (
                    <tr key={i} style={{ borderBottom: "1px solid #f0f0f0" }}>
                      <td style={{ padding: "8px 12px", fontWeight: 500 }}>{log.employee_id}</td>
                      <td style={{ padding: "8px 12px" }}>
                        <span style={{
                          background: log.status === "present" ? "#d1fae5" : "#fee2e2",
                          color: log.status === "present" ? "#065f46" : "#991b1b",
                          padding: "2px 8px", borderRadius: "999px", fontSize: "0.8rem"
                        }}>
                          {log.status}
                        </span>
                      </td>
                      <td style={{ padding: "8px 12px", color: "#666" }}>{formatDate(log.timestamp)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p style={{ color: "#888", fontSize: "0.8rem", marginTop: "0.5rem" }}>
                {logs.length} record{logs.length !== 1 ? "s" : ""} found
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
