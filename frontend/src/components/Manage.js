import React, { useState, useEffect } from 'react';
import axios from 'axios';
import WebcamCapture from './WebcamCapture';

function Manage() {
  const [employees, setEmployees] = useState([]);
  const [editingId, setEditingId] = useState(null);
  const [newName, setNewName] = useState('');
  const [capturingFor, setCapturingFor] = useState(null); // employee_id to update face

  const fetchEmployees = () => {
    axios.get('http://localhost:8000/api/employees')
      .then(res => setEmployees(res.data))
      .catch(err => console.error(err));
  };

  useEffect(() => {
    fetchEmployees();
  }, []);

  const handleDelete = (empId) => {
    if (window.confirm('Delete this employee?')) {
      axios.delete(`http://localhost:8000/api/employees/${empId}`)
        .then(() => {
          setEmployees(prev => prev.filter(e => e.employee_id !== empId));
        })
        .catch(err => alert('Delete failed: ' + err.response?.data?.error));
    }
  };

  const startEdit = (emp) => {
    setEditingId(emp.employee_id);
    setNewName(emp.name);
  };

  const saveName = (empId) => {
    const formData = new FormData();
    formData.append('name', newName);
    axios.put(`http://localhost:8000/api/employees/${empId}/name`, formData)
      .then(() => {
        setEmployees(prev => prev.map(e => e.employee_id === empId ? { ...e, name: newName } : e));
        setEditingId(null);
      })
      .catch(err => alert('Update name failed'));
  };

  const handleFaceCapture = (empId) => async (blob) => {
    const formData = new FormData();
    formData.append('file', blob, 'face.jpg');
    try {
      await axios.put(`http://localhost:8000/api/employees/${empId}/face`, formData);
      setCapturingFor(null);
      alert('Face updated successfully');
    } catch (err) {
      alert('Face update failed: ' + err.response?.data?.error);
    }
  };

  return (
    <div>
      <h2>Manage Users</h2>
      {capturingFor && (
        <div style={{ border: '1px solid red', padding: '10px', margin: '10px' }}>
          <h3>Capture new face for {capturingFor}</h3>
          <WebcamCapture onCapture={handleFaceCapture(capturingFor)} />
          <button onClick={() => setCapturingFor(null)}>Cancel</button>
        </div>
      )}
      <table border="1" style={{ margin: '0 auto' }}>
        <thead>
          <tr>
            <th>Employee ID</th>
            <th>Name</th>
            <th>Created At</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {employees.map(emp => (
            <tr key={emp.employee_id}>
              <td>{emp.employee_id}</td>
              <td>
                {editingId === emp.employee_id ? (
                  <>
                    <input value={newName} onChange={e => setNewName(e.target.value)} />
                    <button onClick={() => saveName(emp.employee_id)}>Save</button>
                    <button onClick={() => setEditingId(null)}>Cancel</button>
                  </>
                ) : (
                  <>
                    {emp.name}
                    <button onClick={() => startEdit(emp)} style={{ marginLeft: '10px' }}>Edit</button>
                  </>
                )}
              </td>
              <td>{emp.created_at}</td>
              <td>
                <button onClick={() => setCapturingFor(emp.employee_id)}>Update Face</button>
                <button onClick={() => handleDelete(emp.employee_id)} style={{ marginLeft: '10px', background: 'red', color: 'white' }}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default Manage;