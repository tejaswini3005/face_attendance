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

  const handleCapture = async (imagesArray) => {
    if (!isFormValid) {
      setStatus('❌ Please fill valid LMS ID and full name before capturing.');
      return;
    }
    setLoading(true);
    setStatus('');
    try {
      const formData = new FormData();
      formData.append('employee_id', lmsId);
      formData.append('name', name.trim());

      // Handle both standard single-image fallback and multi-image arrays safely
      const imagesToProcess = Array.isArray(imagesArray) ? imagesArray : [imagesArray];

      // Convert all base64 data URLs to binary blobs and append them
      for (let i = 0; i < imagesToProcess.length; i++) {
        const res = await fetch(imagesToProcess[i]);
        const blob = await res.blob();
        // Append into 'files' field for multi-upload support
        formData.append('files', blob, `face_${i + 1}.jpg`);
      }

      console.log(`Submitting registration with ${imagesToProcess.length} images.`);
      await onRegister(formData);
      
      setStatus(
        "✅ Registration successful! You can register another employee.",
      );
      setLmsId("");
      setName("");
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
        {/* FacePrefilter now handles exactly 2 snaps before calling handleCapture */}
        <FacePrefilter onCaptureReady={handleCapture} />
      </div>
      {loading && <div className={styles.loading}><Spinner /> Registering…</div>}
      <StatusBanner message={status} onDismiss={() => setStatus('')} />
      <button onClick={onCancel} className={styles.cancelBtn}>Cancel</button>
    </div>
  );
};