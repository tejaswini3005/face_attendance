// src/components/SuperDashboard.jsx

import React, { useState, useEffect } from 'react';
import { EmployeeTable } from './EmployeeTable';
import { RegisterEmployeeForm } from './RegisterEmployeeForm';
import { FaceUpdateModal } from './FaceUpdateModal';
import StatusBanner from './common/StatusBanner';
import Spinner from './common/Spinner';
import { useEmployees } from '../hooks/useEmployees';
import api, { clearAuth, extractError } from '../api';
import styles from './SuperDashboard.module.css';

function SuperDashboard({ setUser }) {

  const {
    employees,
    loading,
    error,
    setError,
    fetchEmployees,
    updateEmployeeName,
    deleteEmployee
  } = useEmployees();

  const [users, setUsers] = useState([]);
  const [userMsg, setUserMsg] = useState('');
  const [showAddForm, setShowAddForm] = useState(false);
  const [updateFaceFor, setUpdateFaceFor] = useState(null);
  const [searchLmsId, setSearchLmsId] = useState('');
  const [searchResult, setSearchResult] = useState(null);

  // ------------------------------------------------------------------
  // User creation state
  // ------------------------------------------------------------------

  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState('dealer');

  // ------------------------------------------------------------------
  // Permission state
  // ------------------------------------------------------------------

  const [canAddEmployee, setCanAddEmployee] = useState(true);
  const [canDeleteEmployee, setCanDeleteEmployee] = useState(false);
  const [canViewLogs, setCanViewLogs] = useState(true);
  const [canRegisterDevices, setCanRegisterDevices] = useState(false);

  useEffect(() => {
    fetchEmployees();
    fetchUsers();
  }, []);

  useEffect(() => {
    if (error) setUserMsg(error);
  }, [error]);

  // ------------------------------------------------------------------
  // Fetch Users
  // ------------------------------------------------------------------

  const fetchUsers = async () => {

    try {

      const res = await api.get('/admin/users');

      setUsers(res.data);

    } catch (err) {

      setUserMsg(
        `❌ Failed to load users: ${extractError(err)}`
      );
    }
  };

  // ------------------------------------------------------------------
  // Search Employee
  // ------------------------------------------------------------------

  const handleSearch = async () => {

    if (!searchLmsId.trim()) return;

    try {

      const res = await api.get(
        `/admin/search/${searchLmsId.trim()}`
      );

      setSearchResult(res.data);

    } catch (err) {

      setSearchResult({
        error: extractError(err)
      });
    }
  };

  // ------------------------------------------------------------------
  // Update Face
  // ------------------------------------------------------------------

  const handleUpdateFace = async (
    empId,
    formData
  ) => {

    try {

      await api.put(
        `/employees/${empId}/face`,
        formData
      );

      setUserMsg('✅ Face updated');

    } catch (err) {

      setUserMsg(
        `❌ Update failed: ${extractError(err)}`
      );
    }
  };

  // ------------------------------------------------------------------
  // Create User
  // ------------------------------------------------------------------

  const handleCreateUser = async () => {

    if (
      !newUsername.trim() ||
      !newPassword.trim()
    ) {

      setUserMsg(
        '❌ Username and password required'
      );

      return;
    }

    const fd = new FormData();

    fd.append(
      'username',
      newUsername.trim()
    );

    fd.append(
      'password',
      newPassword
    );

    fd.append(
      'role',
      newRole
    );

    // Permissions
    fd.append(
      'can_add_employee',
      canAddEmployee
    );

    fd.append(
      'can_delete_employee',
      canDeleteEmployee
    );

    fd.append(
      'can_view_all_logs',
      canViewLogs
    );

    fd.append(
      'can_register_devices',
      canRegisterDevices
    );

    try {

      await api.post(
        '/admin/users',
        fd
      );

      setUserMsg(
        `✅ User "${newUsername}" created`
      );

      // Reset form
      setNewUsername('');
      setNewPassword('');
      setNewRole('dealer');

      setCanAddEmployee(true);
      setCanDeleteEmployee(false);
      setCanViewLogs(true);
      setCanRegisterDevices(false);

      fetchUsers();

    } catch (err) {

      setUserMsg(
        `❌ Create failed: ${extractError(err)}`
      );
    }
  };

  // ------------------------------------------------------------------
  // Delete User
  // ------------------------------------------------------------------

  const handleDeleteUser = async (
    userId,
    username
  ) => {

    if (
      !window.confirm(
        `Delete user "${username}"?`
      )
    ) return;

    try {

      await api.delete(
        `/admin/users/${userId}`
      );

      setUserMsg(
        `✅ User "${username}" deleted`
      );

      fetchUsers();

    } catch (err) {

      setUserMsg(
        `❌ Delete failed: ${extractError(err)}`
      );
    }
  };

  // ------------------------------------------------------------------
  // Update Permissions
  // ------------------------------------------------------------------

  const handleUpdatePermission = async (
    userId,
    field,
    value,
    currentPerms
  ) => {

    try {

      const payload = {

        can_add_employee:
          currentPerms?.can_add_employee ?? false,

        can_delete_employee:
          currentPerms?.can_delete_employee ?? false,

        can_view_all_logs:
          currentPerms?.can_view_all_logs ?? false,

        can_register_devices:
          currentPerms?.can_register_devices ?? false,

        [field]: value
      };

      await api.put(
        `/admin/users/${userId}/permissions`,
        payload
      );

      setUserMsg(
        '✅ Permissions updated successfully'
      );

      fetchUsers();

    } catch (err) {

      setUserMsg(
        `❌ Failed to update permissions: ${extractError(err)}`
      );
    }
  };

  // ------------------------------------------------------------------
  // Register Employee
  // ------------------------------------------------------------------

  const handleRegister = async (
    formData
  ) => {

    await api.post(
      '/register',
      formData
    );

    fetchEmployees();
  };

  // ------------------------------------------------------------------
  // Logout
  // ------------------------------------------------------------------

  const handleLogout = () => {

    clearAuth();

    setUser(null);
  };

  // ------------------------------------------------------------------
  // Extra Employee Table Columns
  // ------------------------------------------------------------------

  const extraColumns = [

    {
      label: 'Registered',

      render: (emp) =>
        new Date(
          emp.created_at
        ).toLocaleString()
    },

    {
      label: 'Actions',

      render: (emp) => (

        <button
          onClick={() =>
            setUpdateFaceFor(
              emp.employee_id
            )
          }
          className={styles.updateFaceBtn}
        >
          Update Face
        </button>

      )
    }
  ];

  return (

    <div className={styles.dashboard}>

      <div className={styles.container}>

        {/* Header */}

        <div className={styles.header}>

          <div>
            <h1>Super Dashboard</h1>
            <p>Full system administration</p>
          </div>

          <button
            onClick={handleLogout}
            className={styles.logoutBtn}
          >
            Logout
          </button>

        </div>

        {/* Search Card */}

        <div className={styles.card}>

          <h3>
            🔍 Search Employee by LMS ID
          </h3>

          <div className={styles.searchRow}>

            <input
              type="text"
              value={searchLmsId}
              onChange={(e) =>
                setSearchLmsId(
                  e.target.value
                )
              }
              onKeyDown={(e) =>
                e.key === 'Enter' &&
                handleSearch()
              }
              className={styles.input}
            />

            <button
              onClick={handleSearch}
              className={styles.primaryBtn}
            >
              Search
            </button>

          </div>

          {searchResult && (

            <div className={styles.resultBox}>

              {searchResult.error ? (

                <p>
                  ❌ {searchResult.error}
                </p>

              ) : (

                <table>

                  <tbody>

                    <tr>
                      <th>LMS ID</th>
                      <td>{searchLmsId}</td>
                    </tr>

                    <tr>
                      <th>Name</th>
                      <td>{searchResult.name}</td>
                    </tr>

                    <tr>
                      <th>Registered</th>
                      <td>
                        {searchResult.exists
                          ? '✅ Yes'
                          : '❌ No'}
                      </td>
                    </tr>

                    <tr>
                      <th>Attended</th>
                      <td>
                        {searchResult.verified
                          ? '✅ Yes'
                          : '❌ No'}
                      </td>
                    </tr>

                    <tr>
                      <th>
                        Last Verification
                      </th>

                      <td>
                        {
                          searchResult.timestamp ||
                          'Never'
                        }
                      </td>
                    </tr>

                  </tbody>

                </table>

              )}

            </div>

          )}

        </div>

        {/* Employee Records */}

        <div className={styles.card}>

          <div className={styles.flexBetween}>

            <h3>
              📋 Employee Records
            </h3>

            <button
              onClick={() =>
                setShowAddForm(true)
              }
              className={styles.addBtn}
            >
              ➕ Add New Employee
            </button>

          </div>

          <StatusBanner
            message={userMsg}
            onDismiss={() =>
              setUserMsg('')
            }
          />

          {loading ? (

            <div>
              <Spinner /> Loading…
            </div>

          ) : (

            <EmployeeTable
              employees={employees}
              onUpdateName={
                updateEmployeeName
              }
              onDelete={deleteEmployee}
              extraColumns={extraColumns}
            />

          )}

        </div>

        {/* Users Management */}

        <div className={styles.card}>

          <h3>
            👥 System Users (Dealers)
          </h3>

          {/* User Form */}

          <div
            className={styles.userFormRow}
            style={{
              flexWrap: 'wrap',
              gap: '15px'
            }}
          >

            <input
              placeholder="Dealer Name/Email"
              value={newUsername}
              onChange={(e) =>
                setNewUsername(
                  e.target.value
                )
              }
              className={styles.input}
            />

            <input
              type="password"
              placeholder="Password"
              value={newPassword}
              onChange={(e) =>
                setNewPassword(
                  e.target.value
                )
              }
              className={styles.input}
            />

            {/* Permissions */}

            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '6px'
              }}
            >

              <label>
                <input
                  type="checkbox"
                  checked={canAddEmployee}
                  onChange={(e) =>
                    setCanAddEmployee(
                      e.target.checked
                    )
                  }
                />
                {' '}
                Can Add Employees
              </label>

              <label>
                <input
                  type="checkbox"
                  checked={canDeleteEmployee}
                  onChange={(e) =>
                    setCanDeleteEmployee(
                      e.target.checked
                    )
                  }
                />
                {' '}
                Can Delete Employees
              </label>

              <label>
                <input
                  type="checkbox"
                  checked={canViewLogs}
                  onChange={(e) =>
                    setCanViewLogs(
                      e.target.checked
                    )
                  }
                />
                {' '}
                Can View Logs
              </label>

              <label>
                <input
                  type="checkbox"
                  checked={canRegisterDevices}
                  onChange={(e) =>
                    setCanRegisterDevices(
                      e.target.checked
                    )
                  }
                />
                {' '}
                Can Register Devices
              </label>

            </div>

            <select
              value={newRole}
              onChange={(e) =>
                setNewRole(
                  e.target.value
                )
              }
              className={styles.select}
            >

              <option value="dealer">
                Dealer
              </option>

              <option value="super">
                Super Admin
              </option>

            </select>

            <button
              onClick={handleCreateUser}
              className={styles.primaryBtn}
            >
              Add Dealer
            </button>

          </div>

          {/* Users Table */}

          <div className={styles.tableResponsive}>

            <table className={styles.userTable}>

              <thead>

                <tr>

                  <th>ID</th>
                  <th>Username</th>
                  <th>Role</th>
                  <th>Permissions</th>
                  <th>Created</th>
                  <th></th>

                </tr>

              </thead>

              <tbody>

                {users.map((u) => (

                  <tr key={u.id}>

                    <td title={u.id}>
                      {String(u.id).substring(0, 8)}
                      ...
                    </td>

                    <td>
                      {u.username}
                    </td>

                    <td>

                      {u.role === 'super'
                        ? '👑 Super'
                        : '🔹 Dealer'}

                    </td>

                    {/* Permissions */}

                    <td>

                      {u.role === 'dealer' ? (

                        <div
                          style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: '5px',
                            fontSize: '0.85rem'
                          }}
                        >

                          <label>
                            <input
                              type="checkbox"
                              checked={
                                u.permissions
                                  ?.can_add_employee ||
                                false
                              }
                              onChange={(e) =>
                                handleUpdatePermission(
                                  u.id,
                                  'can_add_employee',
                                  e.target.checked,
                                  u.permissions
                                )
                              }
                            />
                            {' '}
                            Add Employees
                          </label>

                          <label>
                            <input
                              type="checkbox"
                              checked={
                                u.permissions
                                  ?.can_delete_employee ||
                                false
                              }
                              onChange={(e) =>
                                handleUpdatePermission(
                                  u.id,
                                  'can_delete_employee',
                                  e.target.checked,
                                  u.permissions
                                )
                              }
                            />
                            {' '}
                            Delete Employees
                          </label>

                          <label>
                            <input
                              type="checkbox"
                              checked={
                                u.permissions
                                  ?.can_view_all_logs ||
                                false
                              }
                              onChange={(e) =>
                                handleUpdatePermission(
                                  u.id,
                                  'can_view_all_logs',
                                  e.target.checked,
                                  u.permissions
                                )
                              }
                            />
                            {' '}
                            View Logs
                          </label>

                          <label>
                            <input
                              type="checkbox"
                              checked={
                                u.permissions
                                  ?.can_register_devices ||
                                false
                              }
                              onChange={(e) =>
                                handleUpdatePermission(
                                  u.id,
                                  'can_register_devices',
                                  e.target.checked,
                                  u.permissions
                                )
                              }
                            />
                            {' '}
                            Register Devices
                          </label>

                        </div>

                      ) : (

                        <span
                          style={{
                            color: '#888'
                          }}
                        >
                          All Access
                        </span>

                      )}

                    </td>

                    <td>

                      {new Date(
                        u.created_at
                      ).toLocaleString()}

                    </td>

                    <td>

                      <button
                        onClick={() =>
                          handleDeleteUser(
                            u.id,
                            u.username
                          )
                        }
                        className={
                          styles.dangerBtnSm
                        }
                      >
                        Delete
                      </button>

                    </td>

                  </tr>

                ))}

              </tbody>

            </table>

          </div>

        </div>

      </div>

      {/* Add Employee Modal */}

      {showAddForm && (

        <div className={styles.modalOverlay}>

          <div className={styles.modalCard}>

            <RegisterEmployeeForm
              onRegister={handleRegister}
              onCancel={() =>
                setShowAddForm(false)
              }
            />

          </div>

        </div>

      )}

      {/* Face Update Modal */}

      {updateFaceFor && (

        <FaceUpdateModal
          employeeId={updateFaceFor}
          onCapture={handleUpdateFace}
          onClose={() =>
            setUpdateFaceFor(null)
          }
        />

      )}

    </div>
  );
}

export default SuperDashboard;