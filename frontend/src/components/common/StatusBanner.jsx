// File: src/components/common/StatusBanner.jsx
import React from 'react';
import styles from './StatusBanner.module.css';

function StatusBanner({ message, onDismiss }) {
  if (!message) return null;
  const isError = message.startsWith('❌');
  return (
    <div className={`${styles.banner} ${isError ? styles.error : styles.success}`}>
      <span>{message}</span>
      {onDismiss && <button onClick={onDismiss} className={styles.dismiss}>×</button>}
    </div>
  );
}

export default StatusBanner;