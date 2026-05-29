// File: src/api.js
import axios from 'axios';

const api = axios.create({
  baseURL: 'https://face-attendance.ddns.net/api',
});

export const setAuth = (username, password) => {
  const token = btoa(`${username}:${password}`);
  api.defaults.headers.common['Authorization'] = `Basic ${token}`;
};

export const clearAuth = () => {
  delete api.defaults.headers.common['Authorization'];
};

export const extractError = (err) => {
  const detail = err?.response?.data?.detail;
  if (!detail) {
    return err?.message || 'An unexpected error occurred';
  }
  if (Array.isArray(detail)) {
    return detail.map((d) => d?.msg || JSON.stringify(d)).join(', ');
  }
  if (typeof detail === 'string') return detail;
  return JSON.stringify(detail);
};

export default api;