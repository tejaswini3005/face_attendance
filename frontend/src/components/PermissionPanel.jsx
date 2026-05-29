import React, { useState, useEffect } from "react";
import api, { extractError } from "../api";
import styles from "./PermissionPanel.module.css";

const PERMISSION_LABELS = {
  add_employee: "➕ Add Employee",
  delete_employee: "🗑️ Delete Employee",
  update_face_id: "📷 Update Face ID",
  modify_attendance: "✏️ Modify Attendance",
  access_reports: "📊 Access Reports",
  admin_controls: "👑 Admin Controls",
};

function PermissionPanel({ users }) {
  const [userPermissions, setUserPermissions] = useState({});
  const [allPermissions, setAllPermissions] = useState([]);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchAllPermissions();
    fetchAllUserPermissions();
  }, [users]);

  const fetchAllPermissions = async () => {
    try {
      const res = await api.get("/permissions/all");
      setAllPermissions(res.data.permissions);
    } catch (err) {
      setMessage(`❌ ${extractError(err)}`);
    }
  };

  const fetchAllUserPermissions = async () => {
    const dealers = users.filter((u) => u.role === "dealer");
    const permsMap = {};
    for (const user of dealers) {
      try {
        const res = await api.get(`/permissions/${user.id}`);
        permsMap[user.id] = res.data.permissions;
      } catch {
        permsMap[user.id] = [];
      }
    }
    setUserPermissions(permsMap);
  };

  const togglePermission = async (userId, permission, currentlyGranted) => {
    setLoading(true);
    try {
      if (currentlyGranted) {
        await api.delete(
          `/permissions/${userId}/revoke?permission=${permission}`,
        );
        setMessage(`✅ Permission revoked successfully`);
      } else {
        await api.post(`/permissions/${userId}/grant?permission=${permission}`);
        setMessage(`✅ Permission granted successfully`);
      }
      setUserPermissions((prev) => {
        const updated = { ...prev };
        if (currentlyGranted) {
          updated[userId] = updated[userId].filter((p) => p !== permission);
        } else {
          updated[userId] = [...(updated[userId] || []), permission];
        }
        return updated;
      });
    } catch (err) {
      setMessage(`❌ ${extractError(err)}`);
    } finally {
      setLoading(false);
      setTimeout(() => setMessage(""), 3000);
    }
  };

  const dealers = users.filter((u) => u.role === "dealer");

  if (dealers.length === 0) {
    return (
      <div className={styles.empty}>
        <p>No dealer users found. Create a dealer user first.</p>
      </div>
    );
  }

  return (
    <div className={styles.container}>
      {message && (
        <div className={styles.banner}>
          <span>{message}</span>
          <button onClick={() => setMessage("")}>✕</button>
        </div>
      )}
      {dealers.map((user) => (
        <div key={user.id} className={styles.userCard}>
          <div className={styles.userHeader}>
            <div className={styles.userInfo}>
              <span className={styles.username}>🔹 {user.username}</span>
              <span className={styles.userId}>ID: {user.id}</span>
            </div>
            <span className={styles.roleTag}>Dealer</span>
          </div>
          <div className={styles.permissionsGrid}>
            {allPermissions.map((perm) => {
              const granted = (userPermissions[user.id] || []).includes(perm);
              return (
                <button
                  key={perm}
                  onClick={() => togglePermission(user.id, perm, granted)}
                  disabled={loading}
                  className={`${styles.permBtn} ${granted ? styles.granted : styles.revoked}`}
                >
                  <span className={styles.permLabel}>
                    {PERMISSION_LABELS[perm] || perm}
                  </span>
                  <span className={styles.permStatus}>
                    {granted ? "✅ Granted" : "❌ Revoked"}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

export default PermissionPanel;
