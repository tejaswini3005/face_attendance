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
  delete api.defaults.headers.common["Authorization"];
  sessionStorage.removeItem("auth_token");
};

// Restore auth on page load
const savedToken = sessionStorage.getItem("auth_token");
if (savedToken) {
  api.defaults.headers.common["Authorization"] = `Basic ${savedToken}`;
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
  (error) => Promise.reject(error)
);

api.interceptors.response.use(
  (response) => {
    console.log(`⬅️ ${response.status}`, response.config.url);
    return response;
  },
  (error) => {
    console.error("❌ API ERROR:", extractError(error));
    return Promise.reject(error);
  }
);

export default api;
