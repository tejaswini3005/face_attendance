// File: src/components/Login.jsx
import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { setAuth, clearAuth, extractError } from "../api";
import styles from "./Login.module.css";

function Login({ setUser }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (!username.trim() || !password.trim()) {
      setError("Username and password are required.");
      return;
    }

    setLoading(true);
    try {
      const body = new URLSearchParams();
      body.set("username", username.trim());
      body.set("password", password);

      const response = await api.post("login", body, {
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
      });

      setAuth(response.data.access_token);
      const user = {
        username: response.data.username,
        role: response.data.role,
      };
      setUser(user);
      navigate(user.role === "super" ? "/super" : "/dealer", { replace: true });
    } catch (err) {
      clearAuth();
      const msg = extractError(err);
      setError(
        msg === "Request failed with status code 401"
          ? "Invalid username or password."
          : msg,
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.loginContainer}>
      <div className={styles.card}>
        <div className={styles.logoWrapper}>
          <div className={styles.logoIcon}>
            <svg
              width="28"
              height="28"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
            >
              <path d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
              <path d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
            </svg>
          </div>
          <h1 className={styles.title}> Verification Portal</h1>
          <p className={styles.subtitle}>Face-based attendance system</p>
        </div>

        <form onSubmit={handleSubmit} noValidate>
          <div className={styles.inputGroup}>
            <label className={styles.label}>Username</label>
            <input
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter your username"
              className={styles.input}
            />
          </div>

          <div className={styles.inputGroup}>
            <label className={styles.label}>Password</label>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className={styles.input}
            />
          </div>

          {error && (
            <div className={styles.errorMessage}>
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className={styles.submitButton}
          >
            {loading ? "Signing in …" : "Sign In"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default Login;
