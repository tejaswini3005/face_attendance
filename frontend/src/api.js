import axios from "axios";

const api = axios.create({
  baseURL: "http://localhost:8000/api",
  withCredentials: true, // ✅ IMPORTANT for auth + cookies
  timeout: 60000, // ✅ prevents hanging requests
});

export const setAuth = (username, password) => {
  const token = btoa(`${username}:${password}`);
  api.defaults.headers.common["Authorization"] = `Basic ${token}`;
  sessionStorage.setItem("auth_token", token);
};

export const clearAuth = () => {
  api.defaults.headers.common["Authorization"] = "Basic loggedout";
  sessionStorage.removeItem("auth_token");
  sessionStorage.removeItem("user");

};

// Restore auth on page load
const savedToken = sessionStorage.getItem("auth_token");
if (savedToken) {
  api.defaults.headers.common["Authorization"] = `Basic ${savedToken}`;
} else {
  api.defaults.headers.common["Authorization"] = "Basic loggedout";
}

// -------------------- ERROR HANDLING --------------------
export const extractError = (err) => {
  const data = err?.response?.data;

  if (!data) return err?.message || "Network error";

  if (typeof data.detail === "string") return data.detail;

  if (Array.isArray(data.detail)) {
    return data.detail.map((d) => d?.msg || JSON.stringify(d)).join(", ");
  }

  if (typeof data.detail === "object") {
    return data.detail.message || JSON.stringify(data.detail);
  }

  return JSON.stringify(data);
};

// -------------------- DEBUG INTERCEPTORS (VERY USEFUL) --------------------
api.interceptors.request.use(
  (config) => {
    console.log(`➡️ ${config.method?.toUpperCase()} ${config.url}`);
    return config;
  },
  (error) => Promise.reject(error),
);

api.interceptors.response.use(
  (response) => {
    console.log(`⬅️ ${response.status}`, response.config.url);
    return response;
  },
  (error) => {
    console.error("❌ API ERROR:", extractError(error));
    return Promise.reject(error);
  },
);

export const exportAttendance = async (format = "csv") => {
  try {
    const res = await api.get(`attendance/export?format=${format}`, {
      responseType: "blob",
    });
    const ext = format === "excel" ? "xlsx" : format;
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement("a");
    link.href = url;
    link.download = `attendance.${ext}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  } catch (err) {
    console.error("Export failed:", err);
  }
};

export default api;