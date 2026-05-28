// src/hooks/useEmployees.js
import { useState, useCallback } from 'react';
import api, { extractError } from '../api';

export function useEmployees() {
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const fetchEmployees = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get('/employees');
      setEmployees(res.data);
    } catch (err) {
      setError(`❌ Failed to load employees: ${extractError(err)}`);
    } finally {
      setLoading(false);
    }
  }, []);

  const updateEmployeeName = useCallback(async (empId, newName) => {
    const formData = new FormData();
    formData.append('name', newName);
    try {
      await api.put(`/employees/${empId}/name`, formData);
      await fetchEmployees(); // refresh list
      return { success: true };
    } catch (err) {
      const msg = `❌ Update failed: ${extractError(err)}`;
      setError(msg);
      return { success: false, error: msg };
    }
  }, [fetchEmployees]);

  const deleteEmployee = useCallback(async (empId) => {
    try {
      await api.delete(`/employees/${empId}`);
      await fetchEmployees();
      return { success: true };
    } catch (err) {
      const msg = `❌ Delete failed: ${extractError(err)}`;
      setError(msg);
      return { success: false, error: msg };
    }
  }, [fetchEmployees]);

  return {
    employees,
    loading,
    error,
    setError,
    fetchEmployees,
    updateEmployeeName,
    deleteEmployee,
  };
}