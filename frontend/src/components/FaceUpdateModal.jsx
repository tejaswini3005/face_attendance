// src/components/FaceUpdateModal.jsx
import React from 'react';
import FacePrefilter from './FacePrefilter';
import styles from './FaceUpdateModal.module.css';

export function FaceUpdateModal({ employeeId, onCapture, onClose }) {
  const handleCapture = async (imagesArray) => {
    const formData = new FormData();
    const imagesToProcess = Array.isArray(imagesArray) ? imagesArray : [imagesArray];
    for (let i = 0; i < imagesToProcess.length; i++) {
      const res = await fetch(imagesToProcess[i]);
      const blob = await res.blob();
      formData.append('files', blob, `face_${i + 1}.jpg`);
    }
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