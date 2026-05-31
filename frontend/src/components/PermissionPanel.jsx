import React, { useState, useEffect } from "react";
import api, { extractError } from "../api";
import styles from "./PermissionPanel.module.css";

const PERMISSION_LABELS = {
  add_employee: "➕ Add Employee",
  delete_employee: "🗑️ Delete Employee",
  update_face_id: "📷 Update Face ID",
  modify_attendance: "✏️ Modify Attendance",
  access_reports: "📊 Access Reports",
  admin_controls: "⚙️ Admin Controls",
};

function PermissionPanel({ users }) {
  const [userPermissions, setUserPermissions] = useState({});
  const [allPermissions, setAllPermissions] = useState([]);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [selectedUser, setSelectedUser] = useState(null); 

  useEffect(() => {
    fetchAllPermissions();
    fetchAllUserPermissions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [users]);

  const fetchAllPermissions = async () => {
    try {
      const res = await api.get("permissions/all");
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
        const res = await api.get(`permissions/${user.id}`);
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
          `permissions/${userId}/revoke?permission=${permission}`,
        );
        setMessage(`✅ Permission revoked successfully`);
      } else {
        await api.post(`permissions/${userId}/grant?permission=${permission}`);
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
      {/* ── Dealer List Table ── */}
      <table className={styles.dealerTable}>
        <thead>
          <tr>
            <th>Username</th>
            <th>Permissions Granted</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {dealers.map((user) => {
            const grantedCount = (userPermissions[user.id] || []).length;
            return (
              <tr key={user.id}>
                <td>🔹 {user.username}</td>
                <td>
                  <span
                    style={{
                      color: grantedCount > 0 ? "#16a34a" : "#dc2626",
                      fontWeight: "500",
                    }}
                  >
                    {grantedCount} / {allPermissions.length}
                  </span>
                </td>
                <td>
                  <button
                    className={styles.manageBtn}
                    onClick={() => setSelectedUser(user)}
                  >
                    🔐 Manage
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {/* ── Modal ── */}
      {selectedUser && (
        <div
          className={styles.modalOverlay}
          onClick={() => setSelectedUser(null)}
        >
          <div className={styles.modalBox} onClick={(e) => e.stopPropagation()}>
            {/* Modal Header */}
            <div className={styles.modalHeader}>
              <div>
                <h3>🔐 Manage Permissions</h3>
                <p
                  style={{
                    color: "#6b7280",
                    fontSize: "14px",
                    margin: "4px 0 0",
                  }}
                >
                  🔹 {selectedUser.username} — ID: {selectedUser.id}
                </p>
              </div>
              <button
                className={styles.closeBtn}
                onClick={() => setSelectedUser(null)}
              >
                ✕
              </button>
            </div>

            {/* Status Banner */}
            {message && (
              <div className={styles.banner}>
                <span>{message}</span>
                <button onClick={() => setMessage("")}>✕</button>
              </div>
            )}

            {/* Permissions Grid */}
            <div className={styles.permissionsGrid}>
              {allPermissions.map((perm) => {
                const granted = (
                  userPermissions[selectedUser.id] || []
                ).includes(perm);
                return (
                  <button
                    key={perm}
                    onClick={() =>
                      togglePermission(selectedUser.id, perm, granted)
                    }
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

            {/* Modal Footer */}
            <div className={styles.modalFooter}>
              <button
                className={styles.doneBtn}
                onClick={() => setSelectedUser(null)}
              >
                 Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default PermissionPanel;
