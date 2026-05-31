// src/components/EmployeeTable.jsx
import React, { useState } from 'react';
import styles from './EmployeeTable.module.css';

export function EmployeeTable({ employees, onUpdateName, onDelete, extraColumns = [], canEdit = true, canDelete = true }) {
  const [editingId, setEditingId] = useState(null);
  const [editName, setEditName] = useState('');

  const startEdit = (emp) => {
    setEditingId(emp.employee_id);
    setEditName(emp.name);
  };

  const cancelEdit = () => {
    setEditingId(null);
    setEditName('');
  };

  const saveEdit = async (empId) => {
    const success = await onUpdateName(empId, editName);
    if (success) cancelEdit();
  };

  if (!employees.length) {
    return <p className={styles.emptyState}>No employees found.</p>;
  }

  return (
    <div className={styles.tableWrapper}>
      <table className={styles.dataTable}>
        <thead>
          <tr>
            <th>LMS ID</th>
            <th>Name</th>
            {extraColumns.map((col, idx) => (
              <th key={idx}>{col.label}</th>
            ))}
            {canDelete && <th>Actions</th>}
          </tr>
        </thead>
        <tbody>
          {employees.map((emp) => (
            <tr key={emp.employee_id}>
              <td className={styles.monoId}>{emp.employee_id}</td>
              <td>
                {editingId === emp.employee_id ? (
                  <div className={styles.editInline}>
                    <input
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className={styles.inlineInput}
                    />
                    <button onClick={() => saveEdit(emp.employee_id)} className={styles.saveButton}>
                      Save
                    </button>
                    <button onClick={cancelEdit} className={styles.cancelButton}>
                      ✕
                    </button>
                  </div>
                ) : (
                  <div className={styles.nameCell}>
                    <span>{emp.name}</span>
                    {canEdit && (
                      <button onClick={() => startEdit(emp)} className={styles.editIcon}>
                        ✏️
                      </button>
                    )}
                  </div>
                )}
              </td>
              {extraColumns.map((col, idx) => (
                <td key={idx}>{col.render ? col.render(emp) : emp[col.key]}</td>
              ))}
              {canDelete && (
                <td>
                  <button onClick={() => onDelete(emp.employee_id)} className={styles.deleteButton}>
                    Delete
                  </button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}