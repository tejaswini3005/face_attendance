// src/components/BrightnessFlash.jsx
import React from 'react';

const BrightnessFlash = ({ isActive }) => {
  if (!isActive) return null;

  return (
    <div
      style={{
        position: 'absolute',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        backgroundColor: 'white',
        opacity: 1,
        zIndex: 9999,
        transition: 'opacity 0.3s ease-in-out',
        pointerEvents: 'none',
        borderRadius: 'inherit',
        width: '100%',
        height: '100%',
      }}
    />
  );
};

export default BrightnessFlash;