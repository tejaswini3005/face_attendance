import axios from "axios";

const api = axios.create({
  baseURL: "http://127.0.0.1:8000/api",
});

export const setAuth = (username, password) => {
  const token = btoa(`${username}:${password}`);
  api.defaults.headers.common["Authorization"] = `Basic ${token}`;
  // Save to sessionStorage so it persists across re-renders
  sessionStorage.setItem("auth_token", token);
};

export const clearAuth = () => {
  delete api.defaults.headers.common["Authorization"];
  sessionStorage.removeItem("auth_token");
};

// Restore auth on page load
const savedToken = sessionStorage.getItem("auth_token");
if (savedToken) {
  api.defaults.headers.common["Authorization"] = `Basic ${savedToken}`;
}

export const extractError = (err) => {
  const detail = err?.response?.data?.detail;
  if (!detail) {
    return err?.message || "An unexpected error occurred";
  }
  if (Array.isArray(detail)) {
    return detail.map((d) => d?.msg || JSON.stringify(d)).join(", ");
  }
  if (typeof detail === "string") return detail;
  return JSON.stringify(detail);
};

export default api;
