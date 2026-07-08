import axios from "axios";

const api = axios.create({
  baseURL: "/api",
  timeout: 60000,
});

const TOKEN_KEY = "access_token";

export const setAuth = (token) => {
  api.defaults.headers.common["Authorization"] = `Bearer ${token}`;
  sessionStorage.setItem(TOKEN_KEY, token);
};

export const clearAuth = () => {
  delete api.defaults.headers.common["Authorization"];
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem("user");
};

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);

// Restore auth on page load
const savedToken = getToken();
if (savedToken) {
  api.defaults.headers.common["Authorization"] = `Bearer ${savedToken}`;
}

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

api.interceptors.response.use(
  (response) => response,
  (error) => {
    // Token expired, revoked, or otherwise invalid — drop it so the app
    // doesn't keep retrying with a dead token, and let the UI redirect to login.
    if (error?.response?.status === 401) {
      clearAuth();
    }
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
