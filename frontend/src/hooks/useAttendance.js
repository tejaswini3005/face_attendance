import { useState, useCallback, useEffect } from "react";
import api, { extractError } from "../api";

export function useAttendance() {
  const [logs, setLogs] = useState([]);
  const [employeeLogs, setEmployeeLogs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const fetchLogs = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.get("attendance/logs");
      const data = res.data;
      setLogs(Array.isArray(data) ? data : (data.logs ?? []));
    } catch (err) {
      setError(`Failed to load logs: ${extractError(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchEmployeeLogs = useCallback(async (employeeId) => {
    if (!employeeId?.trim()) return;
    setEmployeeLogs([]);
    setLoading(true);
    setError("");
    try {
      const res = await api.get(`attendance/logs/${employeeId.trim()}`);
      setEmployeeLogs(res.data);
    } catch (err) {
      if (err.response?.status === 404) {
        setEmployeeLogs([]);
      } else {
        setError(`Failed to load employee logs: ${extractError(err)}`);
        setEmployeeLogs([]);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const filterByDate = useCallback(
    (date) => {
      if (!date) return logs;
      return logs.filter((log) => log.timestamp?.startsWith(date));
    },
    [logs],
  );

  const groupByMonth = useCallback((targetLogs) => {
    if (!targetLogs?.length) return {};
    return targetLogs.reduce((acc, log) => {
      const month = log.timestamp?.slice(0, 7);
      if (!month) return acc;
      if (!acc[month]) acc[month] = [];
      acc[month].push(log);
      return acc;
    }, {});
  }, []);

  const getSummary = useCallback((targetLogs) => {
    if (!targetLogs?.length) return { total: 0, present: 0, uniqueDates: 0 };
    const dates = new Set(targetLogs.map((l) => l.timestamp?.slice(0, 10)));
    return {
      total: targetLogs.length,
      present: targetLogs.filter((l) => l.status === "present").length,
      uniqueDates: dates.size,
    };
  }, []);

  useEffect(() => {
    const handler = () => fetchLogs();
    window.addEventListener("attendance:verified", handler);
    return () => window.removeEventListener("attendance:verified", handler);
  }, [fetchLogs]);

  return {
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
  };
}
