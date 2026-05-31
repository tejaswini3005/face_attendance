// src/components/AdminControlsPanel.jsx
import React, { useState, useEffect } from "react";
import styles from "./AdminControlsPanel.module.css";

export default function AdminControlsPanel() {
  const [devices, setDevices] = useState([]);
  const [deviceName, setDeviceName] = useState("");
  const [deviceType, setDeviceType] = useState("Tablet");
  const [deviceStatus, setDeviceStatus] = useState("Active");
  const [statusMsg, setStatusMsg] = useState("");

  // Load from localStorage on mount
  useEffect(() => {
    const savedDevices = localStorage.getItem("registered_devices");
    if (savedDevices) {
      setDevices(JSON.parse(savedDevices));
    } else {
      // Default mock devices
      const defaultDevices = [
        { id: "dev_1", name: "Main Entrance iPad", type: "iPad", status: "Active", date: new Date().toLocaleDateString() },
        { id: "dev_2", name: "Backdoor Lobby Camera", type: "Camera", status: "Active", date: new Date().toLocaleDateString() }
      ];
      setDevices(defaultDevices);
      localStorage.setItem("registered_devices", JSON.stringify(defaultDevices));
    }
  }, []);

  const showStatus = (msg) => {
    setStatusMsg(msg);
    setTimeout(() => setStatusMsg(""), 3000);
  };

  const handleRegisterDevice = (e) => {
    e.preventDefault();
    if (!deviceName.trim()) return;

    const newDevice = {
      id: "dev_" + Date.now(),
      name: deviceName.trim(),
      type: deviceType,
      status: deviceStatus,
      date: new Date().toLocaleDateString()
    };

    const updated = [...devices, newDevice];
    setDevices(updated);
    localStorage.setItem("registered_devices", JSON.stringify(updated));
    setDeviceName("");
    showStatus("✅ Device registered successfully!");
  };

  const handleDeregister = (id) => {
    if (!window.confirm("Are you sure you want to de-register this scanning device?")) return;
    const updated = devices.filter(d => d.id !== id);
    setDevices(updated);
    localStorage.setItem("registered_devices", JSON.stringify(updated));
    showStatus("🗑️ Device de-registered successfully");
  };

  return (
    <div className={styles.container}>
      {statusMsg && (
        <div className={styles.statusBanner}>
          <span>{statusMsg}</span>
          <button onClick={() => setStatusMsg("")}>✕</button>
        </div>
      )}

      <div className={styles.grid}>
        {/* Device Registration */}
        <div className={styles.card}>
          <h3 className={styles.cardTitle}>⚙️ Register Scanning Device</h3>
          <p className={styles.cardSub}>Authorize physical hardware units for secure biometric clock-ins.</p>

          <form onSubmit={handleRegisterDevice} className={styles.form}>
            <div className={styles.inputGroup}>
              <label className={styles.label}>Device Label Name</label>
              <input
                type="text"
                placeholder="e.g. Front Office Lobby iPad..."
                value={deviceName}
                onChange={(e) => setDeviceName(e.target.value)}
                className={styles.input}
                required
              />
            </div>

            <div className={styles.row}>
              <div className={styles.inputGroup}>
                <label className={styles.label}>Hardware Type</label>
                <select
                  value={deviceType}
                  onChange={(e) => setDeviceType(e.target.value)}
                  className={styles.select}
                >
                  <option value="Tablet">Tablet</option>
                  <option value="iPad">iPad</option>
                  <option value="Camera">Entrance Camera</option>
                  <option value="Mobile">Mobile Terminal</option>
                </select>
              </div>

              <div className={styles.inputGroup}>
                <label className={styles.label}>Initial Status</label>
                <select
                  value={deviceStatus}
                  onChange={(e) => setDeviceStatus(e.target.value)}
                  className={styles.select}
                >
                  <option value="Active">Active</option>
                  <option value="Inactive">Inactive</option>
                </select>
              </div>
            </div>

            <button type="submit" className={styles.submitBtn}>
              ⚡ Register Device
            </button>
          </form>
        </div>
      </div>

      {/* Authorized Hardware List */}
      <div className={`${styles.card} ${styles.fullWidthCard}`}>
        <h3 className={styles.cardTitle}>📱 Authorized Scanning Hardware</h3>
        <p className={styles.cardSub}>Physical scanning units authorized to communicate with Qdrant vector database.</p>

        <div className={styles.tableWrapper}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>Device ID</th>
                <th>Device Name</th>
                <th>Hardware Type</th>
                <th>Authorized Date</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {devices.length === 0 ? (
                <tr>
                  <td colSpan="6" className={styles.emptyRow}>No hardware units registered yet. Use the form above.</td>
                </tr>
              ) : (
                devices.map((dev) => (
                  <tr key={dev.id}>
                    <td className={styles.tdMono}>{dev.id}</td>
                    <td><strong>{dev.name}</strong></td>
                    <td>{dev.type}</td>
                    <td>{dev.date}</td>
                    <td>
                      <span className={dev.status === "Active" ? styles.badgeActive : styles.badgeInactive}>
                        {dev.status}
                      </span>
                    </td>
                    <td>
                      <button onClick={() => handleDeregister(dev.id)} className={styles.dangerBtn}>
                        De-Register
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
