// src/components/FaceUpdateModal.jsx
import React from 'react';
import FacePrefilter from './FacePrefilter';
import styles from './FaceUpdateModal.module.css';

export function FaceUpdateModal({ employeeId, onCapture, onClose }) {
  const handleCapture = async (imageData) => {
    const blob = await (await fetch(imageData)).blob();
    const formData = new FormData();
    formData.append('files', blob, 'face.jpg');
    await onCapture(employeeId, formData);
    onClose();
  };

  return (
    <div className={styles.modalOverlay}>
      <div className={styles.modalContent}>
        <h3>Update Face – ID: {employeeId}</h3>
        <FacePrefilter onCaptureReady={handleCapture} />
        <button onClick={onClose} className={styles.cancelBtn}>Cancel</button>
      </div>
    </div>
  );
}