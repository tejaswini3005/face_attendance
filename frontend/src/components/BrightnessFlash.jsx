// src/components/BrightnessFlash.jsx
import React from 'react';

const BrightnessFlash = ({ isActive }) => {
  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        backgroundColor: 'white',
        opacity: isActive ? 1 : 0,
        zIndex: 0,
        transition: 'opacity 0.5s ease-in-out',
        pointerEvents: 'none',
        borderRadius: 'inherit',
        width: '100%',
        height: '100%',
      }}
    />
  );
};

export default BrightnessFlash;