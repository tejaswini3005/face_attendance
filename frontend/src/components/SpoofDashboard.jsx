import React, { useState, useEffect } from "react";
import api from "../api";
import styles from "./SpoofDashboard.module.css";

function fmtDay(dateStr) {
  if (!dateStr) return "—";
  const d = new Date(dateStr);
  return isNaN(d)
    ? dateStr
    : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

function fmtMonth(ym) {
  if (!ym) return ym;
  const [y, m] = ym.split("-");
  return new Date(y, m - 1).toLocaleString("en-IN", {
    month: "long",
    year: "numeric",
  });
}

function StatCard({ value, label, accent, danger }) {
  return (
    <div
      className={`${styles.statCard} ${accent ? styles.statCardAccent : ""} ${danger ? styles.statCardDanger : ""}`}
    >
      <span className={styles.statValue}>{value}</span>
      <span className={styles.statLabel}>{label}</span>
    </div>
  );
}

function BarChart({ data, labelKey, valueKey, color }) {
  if (!data || data.length === 0)
    return <p className={styles.empty}>No data available for this period.</p>;

  const max = Math.max(...data.map((d) => d[valueKey]), 1);

  return (
    <div className={styles.chartWrapper}>
      {data.map((item, i) => (
        <div key={i} className={styles.barGroup}>
          <div className={styles.barLabelTop}>{item[valueKey]}</div>
          <div className={styles.barTrack}>
            <div
              className={styles.bar}
              style={{
                height: `${Math.max((item[valueKey] / max) * 100, 4)}%`,
                background: color || "var(--danger)",
              }}
            />
          </div>
          <div className={styles.barLabel}>
            {labelKey === "day"
              ? fmtDay(item[labelKey])
              : fmtMonth(item[labelKey])}
          </div>
        </div>
      ))}
    </div>
  );
}

export default function SpoofDashboard() {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [view, setView] = useState("weekly");

  const fetchStats = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.get("/attendance/spoof-stats");
      setStats(res.data);
    } catch (err) {
      setError("Failed to load spoof statistics. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchStats();
  }, []);

  return (
    <section className={styles.wrapper}>
      {/* Header */}
      <div className={styles.sectionHeader}>
        <div className={styles.sectionTitleGroup}>
          <span className={styles.sectionIcon}>⚠</span>
          <div>
            <h2 className={styles.sectionTitle}>Spoof Attempt Analytics</h2>
            <p className={styles.sectionSub}>
              Monitor and review face spoofing attempts over time
            </p>
          </div>
        </div>
        <button
          onClick={fetchStats}
          className={styles.refreshBtn}
          title="Refresh"
        >
          <span className={loading ? styles.spinIcon : ""}>↻</span> Refresh
        </button>
      </div>

      {error && <div className={styles.errorBanner}>{error}</div>}

      {loading ? (
        <div className={styles.loadingRow}>
          <span className={styles.spinIcon}>↻</span> Loading statistics…
        </div>
      ) : stats ? (
        <>
          {/* Stat Cards */}
          <div className={styles.statsRow}>
            <StatCard
              value={stats.total_spoof_attempts}
              label="Total Spoof Attempts"
              danger
            />
            <StatCard
              value={stats.total_successful}
              label="Successful Verifications"
              accent
            />
            <StatCard
              value={`${stats.spoof_rate}%`}
              label="Spoof Rate"
              danger
            />
            <StatCard
              value={stats.weekly.reduce((s, d) => s + d.attempts, 0)}
              label="Attempts This Week"
            />
          </div>

          {/* Tab Bar */}
          <div className={styles.tabBar}>
            <button
              className={view === "weekly" ? styles.tabActive : styles.tab}
              onClick={() => setView("weekly")}
            >
              Weekly View
            </button>
            <button
              className={view === "monthly" ? styles.tabActive : styles.tab}
              onClick={() => setView("monthly")}
            >
              Monthly View
            </button>
          </div>

          {/* Chart */}
          <div className={styles.chartCard}>
            <h3 className={styles.chartTitle}>
              {view === "weekly"
                ? "Spoof Attempts — Last 7 Days"
                : "Spoof Attempts — Last 6 Months"}
            </h3>
            {view === "weekly" ? (
              <BarChart
                data={stats.weekly}
                labelKey="day"
                valueKey="attempts"
                color="#ef4444"
              />
            ) : (
              <BarChart
                data={stats.monthly}
                labelKey="month"
                valueKey="attempts"
                color="#f97316"
              />
            )}
          </div>

          {/* Recent Attempts Table */}
          <div className={styles.tableCard}>
            <h3 className={styles.chartTitle}>Recent Spoof Attempts</h3>
            {view === "weekly" && stats.weekly.length > 0 ? (
              <div className={styles.tableResponsive}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Attempts</th>
                      <th>Risk Level</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.weekly.map((row, i) => (
                      <tr key={i} className={styles.tr}>
                        <td className={styles.tdMono}>{fmtDay(row.day)}</td>
                        <td className={styles.tdMono}>{row.attempts}</td>
                        <td>
                          <span
                            className={
                              row.attempts >= 5
                                ? styles.badgeDanger
                                : row.attempts >= 2
                                  ? styles.badgeWarn
                                  : styles.badgeLow
                            }
                          >
                            {row.attempts >= 5
                              ? "HIGH"
                              : row.attempts >= 2
                                ? "MEDIUM"
                                : "LOW"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : view === "monthly" && stats.monthly.length > 0 ? (
              <div className={styles.tableResponsive}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>Attempts</th>
                      <th>Risk Level</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.monthly.map((row, i) => (
                      <tr key={i} className={styles.tr}>
                        <td>{fmtMonth(row.month)}</td>
                        <td className={styles.tdMono}>{row.attempts}</td>
                        <td>
                          <span
                            className={
                              row.attempts >= 20
                                ? styles.badgeDanger
                                : row.attempts >= 5
                                  ? styles.badgeWarn
                                  : styles.badgeLow
                            }
                          >
                            {row.attempts >= 20
                              ? "HIGH"
                              : row.attempts >= 5
                                ? "MEDIUM"
                                : "LOW"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className={styles.empty}>
                No spoof attempts recorded for this period.
              </p>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
