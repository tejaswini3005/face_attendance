import React, { useState, useEffect, useMemo } from "react";
import StatusBanner from "./common/StatusBanner";
import Spinner from "./common/Spinner";
import { useAttendance } from "../hooks/useAttendance";
import api, { extractError, exportAttendance } from "../api";
import styles from "./AttendanceDashboard.module.css";

function fmtTimestamp(ts) {
  if (!ts) return "—";
  const d = new Date(ts);
  return isNaN(d)
    ? ts
    : d.toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: true,
      });
}

function fmtMonth(ym) {
  if (!ym) return ym;
  const [y, m] = ym.split("-");
  return new Date(y, m - 1).toLocaleString("en-IN", {
    month: "long",
    year: "numeric",
  });
}

function StatusBadge({ status }) {
  const cls =
    status === "present"
      ? styles.badgePresent
      : status === "late"
        ? styles.badgeLate
        : styles.badgeOther;

  return <span className={cls}>{status ?? "—"}</span>;
}

function StatCard({ value, label, accent }) {
  return (
    <div
      className={`${styles.statCard} ${accent ? styles.statCardAccent : ""}`}
    >
      <span className={styles.statValue}>{value}</span>
      <span className={styles.statLabel}>{label}</span>
    </div>
  );
}

function LogRow({ log, canModify, onStatusChange, onDelete }) {
  return (
    <tr className={styles.tr}>
      <td className={styles.tdMono}>{log.employee_id}</td>
      <td>{fmtTimestamp(log.timestamp)}</td>
      <td>
        {canModify ? (
          <select
            value={log.status}
            onChange={(e) => onStatusChange(log.id, e.target.value)}
            className={styles.inlineSelect}
          >
            <option value="present">Present</option>
            <option value="late">Late</option>
            <option value="absent">Absent</option>
          </select>
        ) : (
          <StatusBadge status={log.status} />
        )}
      </td>
      {canModify && (
        <td style={{ textAlign: "right" }}>
          <button
            onClick={() => onDelete(log.id)}
            className={styles.deleteLogBtn}
            title="Delete record"
          >
            🗑️
          </button>
        </td>
      )}
    </tr>
  );
}

function LogTable({ logs, canModify, onStatusChange, onDelete }) {
  return (
    <div className={styles.tableResponsive}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Employee ID</th>
            <th>Timestamp</th>
            <th>Status</th>
            {canModify && <th style={{ textAlign: "right" }}>Action</th>}
          </tr>
        </thead>
        <tbody>
          {logs.map((log) => (
            <LogRow
              key={`${log.employee_id}-${log.timestamp}`}
              log={log}
              canModify={canModify}
              onStatusChange={onStatusChange}
              onDelete={onDelete}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MonthlyView({ groupedLogs, canModify, onStatusChange, onDelete }) {
  const months = Object.keys(groupedLogs).sort().reverse();
  const [openMonth, setOpenMonth] = useState(months[0] ?? null);

  if (!months.length) return <p className={styles.empty}>No records found.</p>;

  return (
    <div className={styles.monthlyWrapper}>
      {months.map((month) => {
        const isOpen = openMonth === month;
        const rows = groupedLogs[month];
        const presentCount = rows.filter((r) => r.status === "present").length;

        return (
          <div
            key={month}
            className={`${styles.monthBlock} ${isOpen ? styles.monthBlockOpen : ""}`}
          >
            <button
              className={styles.monthHeader}
              onClick={() => setOpenMonth(isOpen ? null : month)}
            >
              <span className={styles.monthTitle}>{fmtMonth(month)}</span>
              <div className={styles.monthMeta}>
                <span className={styles.monthPill}>{presentCount} present</span>
                <span className={styles.monthCount}>{rows.length} records</span>
                <span className={styles.chevron}>{isOpen ? "▲" : "▼"}</span>
              </div>
            </button>

            {isOpen && (
              <LogTable
                logs={rows}
                canModify={canModify}
                onStatusChange={onStatusChange}
                onDelete={onDelete}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

function EmptyState({ message }) {
  return (
    <div className={styles.emptyState}>
      <div className={styles.emptyIcon}>◫</div>
      <p>{message}</p>
    </div>
  );
}

// showManualEntry — controls visibility of the manual log entry form
// canModify      — controls inline status editing and delete buttons
export default function AttendanceDashboard({
  canModify,
  showManualEntry = false,
  showExport = false,
}) {
  const {
    logs,
    employeeLogs,
    loading,
    error,
    setError,
    fetchLogs,
    fetchEmployeeLogs,
    filterByDate,
    groupByMonth,
    getSummary,
  } = useAttendance();

  const [view, setView] = useState("all");
  const [dateFilter, setDateFilter] = useState("");
  const [empIdInput, setEmpIdInput] = useState("");
  const [showMonthly, setShowMonthly] = useState(false);

  // Manual log form states
  const [manualEmpId, setManualEmpId] = useState("");
  const [manualStatus, setManualStatus] = useState("present");
  const [manualMsg, setManualMsg] = useState("");

  useEffect(() => {
    fetchLogs();
  }, [fetchLogs]);

  const filteredLogs = useMemo(
    () => (dateFilter ? filterByDate(dateFilter) : logs),
    [dateFilter, logs, filterByDate],
  );

  const allSummary = useMemo(
    () => getSummary(filteredLogs),
    [filteredLogs, getSummary],
  );

  const monthlyAll = useMemo(
    () => groupByMonth(filteredLogs),
    [filteredLogs, groupByMonth],
  );

  const empSummary = useMemo(
    () => getSummary(employeeLogs),
    [employeeLogs, getSummary],
  );

  const monthlyEmp = useMemo(
    () => groupByMonth(employeeLogs),
    [employeeLogs, groupByMonth],
  );

  const attendanceRate = allSummary.total
    ? Math.round((allSummary.present / allSummary.total) * 100)
    : 0;

  const empAttendanceRate = empSummary.total
    ? Math.round((empSummary.present / empSummary.total) * 100)
    : 0;

  const handleEmployeeSearch = () => {
    if (!empIdInput.trim()) return;
    fetchEmployeeLogs(empIdInput.trim());
    setShowMonthly(false);
  };

  const handleRefresh = () => {
    fetchLogs();
    setDateFilter("");
  };

  const handleViewSwitch = (v) => {
    setView(v);
    setShowMonthly(false);
  };

  // CRUD operation handlers
  const handleStatusChange = async (logId, newStatus) => {
    try {
      await api.put(`attendance/logs/${logId}`, { status: newStatus });
      fetchLogs();
      if (view === "employee" && empIdInput.trim()) {
        fetchEmployeeLogs(empIdInput.trim());
      }
    } catch (err) {
      setError(extractError(err));
    }
  };

  const handleDeleteLog = async (logId) => {
    if (
      !window.confirm(
        "Are you sure you want to permanently delete this attendance record?",
      )
    )
      return;
    try {
      await api.delete(`attendance/logs/${logId}`);
      fetchLogs();
      if (view === "employee" && empIdInput.trim()) {
        fetchEmployeeLogs(empIdInput.trim());
      }
    } catch (err) {
      setError(extractError(err));
    }
  };

  const handleManualLogSubmit = async (e) => {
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
      fetchLogs();
      if (view === "employee" && empIdInput.trim()) {
        fetchEmployeeLogs(empIdInput.trim());
      }
      setTimeout(() => setManualMsg(""), 3000);
    } catch (err) {
      setManualMsg(`❌ Failed: ${extractError(err)}`);
    }
  };

  return (
    <section className={styles.wrapper}>
      <div className={styles.sectionHeader}>
        <div className={styles.sectionTitleGroup}>
          <span className={styles.sectionIcon}>◈</span>
          <div>
            <h2 className={styles.sectionTitle}>Attendance Management</h2>
            <p className={styles.sectionSub}>
              Search, filter & review attendance records
            </p>
          </div>
        </div>
        <button
          onClick={handleRefresh}
          className={styles.refreshBtn}
          title="Refresh logs"
        >
          <span className={loading ? styles.spinIcon : ""}>↻</span> Refresh
        </button>

        {showExport && (
          <div
            className={styles.exportButtons}
            style={{ display: "flex", gap: "8px", marginLeft: "12px" }}
          >
            <button
              onClick={() => exportAttendance("csv")}
              className={styles.refreshBtn}
            >
              Export CSV
            </button>
            <button
              onClick={() => exportAttendance("excel")}
              className={styles.refreshBtn}
            >
              Export Excel
            </button>
            <button
              onClick={() => exportAttendance("pdf")}
              className={styles.refreshBtn}
            >
              Export PDF
            </button>
          </div>
        )}
      </div>

      <div className={styles.tabBar}>
        <button
          className={view === "all" ? styles.tabActive : styles.tab}
          onClick={() => handleViewSwitch("all")}
        >
          All Logs
        </button>
        <button
          className={view === "employee" ? styles.tabActive : styles.tab}
          onClick={() => handleViewSwitch("employee")}
        >
          Employee Lookup
        </button>
      </div>

      <StatusBanner message={error} onDismiss={() => setError("")} />

      {/* Manual Entry Form — only shown when showManualEntry=true */}
      {showManualEntry && (
        <div className={styles.manualFormCard}>
          <h4 className={styles.manualFormTitle}>✏️ Log Manual Attendance</h4>
          <form onSubmit={handleManualLogSubmit} className={styles.manualForm}>
            <div className={styles.manualInputGroup}>
              <label className={styles.label}>6-Digit LMS ID</label>
              <input
                type="text"
                placeholder="e.g. 123456"
                maxLength="6"
                value={manualEmpId}
                onChange={(e) =>
                  setManualEmpId(e.target.value.replace(/\D/g, ""))
                }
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
      )}

      {view === "all" && (
        <>
          <div className={styles.controlsRow}>
            <div className={styles.controlGroup}>
              <label className={styles.label}>Filter by Date</label>
              <input
                type="date"
                value={dateFilter}
                onChange={(e) => setDateFilter(e.target.value)}
                className={styles.input}
              />
            </div>
            <div className={styles.controlActions}>
              {dateFilter && (
                <button
                  onClick={() => setDateFilter("")}
                  className={styles.clearBtn}
                >
                  ✕ Clear
                </button>
              )}
              <button
                onClick={() => setShowMonthly((v) => !v)}
                className={
                  showMonthly ? styles.toggleBtnActive : styles.toggleBtn
                }
              >
                {showMonthly ? "List View" : "Monthly View"}
              </button>
            </div>
          </div>

          <div className={styles.statsRow}>
            <StatCard value={allSummary.total} label="Total Records" />
            <StatCard value={allSummary.present} label="Present" accent />
            <StatCard value={allSummary.uniqueDates} label="Unique Dates" />
            <StatCard value={`${attendanceRate}%`} label="Attendance Rate" />
          </div>

          {loading ? (
            <div className={styles.loadingRow}>
              <Spinner /> Loading records…
            </div>
          ) : showMonthly ? (
            <MonthlyView
              groupedLogs={monthlyAll}
              canModify={canModify}
              onStatusChange={handleStatusChange}
              onDelete={handleDeleteLog}
            />
          ) : filteredLogs.length === 0 ? (
            <EmptyState message="No records found." />
          ) : (
            <LogTable
              logs={filteredLogs}
              canModify={canModify}
              onStatusChange={handleStatusChange}
              onDelete={handleDeleteLog}
            />
          )}
        </>
      )}

      {view === "employee" && (
        <>
          <div className={styles.lookupBar}>
            <div className={styles.lookupInputWrap}>
              <label className={styles.label}>Employee ID</label>
              <div className={styles.searchRow}>
                <input
                  type="text"
                  maxLength="6"
                  placeholder="e.g. 123456"
                  value={empIdInput}
                  onChange={(e) =>
                    setEmpIdInput(e.target.value.replace(/\D/g, ""))
                  }
                  className={`${styles.input} ${styles.monoInput}`}
                  onKeyDown={(e) => e.key === "Enter" && handleEmployeeSearch()}
                  disabled={loading}
                />
                <button
                  onClick={handleEmployeeSearch}
                  className={styles.searchBtn}
                  disabled={empIdInput.length !== 6 || loading}
                >
                  Search
                </button>
              </div>
            </div>
          </div>

          {loading ? (
            <div className={styles.loadingRow}>
              <Spinner /> Searching…
            </div>
          ) : employeeLogs.length > 0 ? (
            <>
              <div className={styles.statsRow}>
                <StatCard value={empSummary.total} label="Total Records" />
                <StatCard value={empSummary.present} label="Present" accent />
                <StatCard
                  value={empSummary.uniqueDates}
                  label="Days Attended"
                />
                <StatCard
                  value={`${empAttendanceRate}%`}
                  label="Attendance Rate"
                />
              </div>

              <div className={styles.controlActions}>
                <button
                  onClick={() => setShowMonthly((v) => !v)}
                  className={
                    showMonthly ? styles.toggleBtnActive : styles.toggleBtn
                  }
                >
                  {showMonthly ? "List View" : "Monthly View"}
                </button>
              </div>

              {showMonthly ? (
                <MonthlyView
                  groupedLogs={monthlyEmp}
                  canModify={canModify}
                  onStatusChange={handleStatusChange}
                  onDelete={handleDeleteLog}
                />
              ) : (
                <LogTable
                  logs={employeeLogs}
                  canModify={canModify}
                  onStatusChange={handleStatusChange}
                  onDelete={handleDeleteLog}
                />
              )}
            </>
          ) : (
            <EmptyState message="Search an employee to view records." />
          )}
        </>
      )}
    </section>
  );
}
