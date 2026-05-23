// src/components/RegisterEmployeeForm.jsx
import React, { useState } from 'react';
import FacePrefilter from './FacePrefilter';
import StatusBanner from './common/StatusBanner';
import Spinner from './common/Spinner';
import styles from './RegisterEmployeeForm.module.css';

export function RegisterEmployeeForm({ onRegister, onCancel, initialName = '' }) {
  const [lmsId, setLmsId] = useState('');
  const [name, setName] = useState(initialName);
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);

  const isFormValid = /^\d{6}$/.test(lmsId) && name.trim().length >= 3 && name.trim().includes(' ');

  const handleCapture = async (imageData) => {
    if (!isFormValid) {
      setStatus('❌ Please fill valid LMS ID and full name before capturing.');
      return;
    }
    setLoading(true);
    setStatus('');
    try {
      const blob = await (await fetch(imageData)).blob();
      const formData = new FormData();
      formData.append('employee_id', lmsId);
      formData.append('name', name.trim());
      formData.append('file', blob, 'face.jpg');
      await onRegister(formData);
      setStatus('✅ Registration successful');
      setTimeout(() => onCancel(), 1500);
    } catch (err) {
      setStatus(`❌ Registration failed: ${err.message || 'Unknown error'}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.container}>
      <div className={styles.formFields}>
        <input
          type="text"
          inputMode="numeric"
          placeholder="6-digit LMS ID"
          value={lmsId}
          maxLength={6}
          onChange={(e) => setLmsId(e.target.value.replace(/\D/g, ''))}
          className={styles.input}
        />
        <input
          type="text"
          placeholder="Full Name (e.g. Kaustubh Patil)"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={styles.input}
        />
      </div>
      <div className={styles.cameraArea}>
        {isFormValid ? (
          <FacePrefilter onCaptureReady={handleCapture} />
        ) : (
          <p className={styles.hint}>Enter valid 6-digit LMS ID and full name to enable camera.</p>
        )}
      </div>
      {loading && <div className={styles.loading}><Spinner /> Registering…</div>}
      <StatusBanner message={status} onDismiss={() => setStatus('')} />
      <button onClick={onCancel} className={styles.cancelBtn}>Cancel</button>
    </div>
  );
}