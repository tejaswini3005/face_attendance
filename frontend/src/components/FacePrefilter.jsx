// src/components/FacePrefilter.jsx
import React, { useRef, useState, useEffect, useCallback } from 'react';
import styles from './FacePrefilter.module.css';
import BrightnessFlash from './BrightnessFlash';

const FacePrefilter = ({ onCaptureReady }) => {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const mountedRef = useRef(true);
  const videoReadyRef = useRef(false);

  const [status, setStatus] = useState('Press "Start Camera"');
  const [camError, setCamError] = useState('');
  const [cameraActive, setCameraActive] = useState(false);
  const [isBrightening, setIsBrightening] = useState(false);
  const [captureEnabled, setCaptureEnabled] = useState(false);
  const [captureCount, setCaptureCount] = useState(0);
  const [capturedImages, setCapturedImages] = useState([]);

  const stopVideoTracks = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(t => t.stop());
      streamRef.current = null;
    }
  };

  const resetVideoElement = () => {
    if (videoRef.current) {
      videoRef.current.pause();
      videoRef.current.srcObject = null;
      videoRef.current.load();
    }
  };

  const startCamera = useCallback(async () => {
    if (!mountedRef.current) return;
    setCamError('');
    setStatus('Requesting camera…');
    setCaptureEnabled(false);
    videoReadyRef.current = false;

    stopVideoTracks();
    resetVideoElement();

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' }
      });
      streamRef.current = stream;
      const video = videoRef.current;
      if (!video || !mountedRef.current) return;

      video.srcObject = stream;
      video.muted = true;
      video.playsInline = true;
      video.style.width = '100%';
      video.style.height = 'auto';

      video.addEventListener('playing', () => {
        if (!mountedRef.current) return;
        if (video.videoWidth === 0 || video.videoHeight === 0) {
          setStatus('Video stream empty – retrying…');
          setTimeout(() => {
            if (video.videoWidth > 0 && video.videoHeight > 0) {
              videoReadyRef.current = true;
              setCameraActive(true);
              setCaptureEnabled(true);
              setStatus('Camera ready – Capture Image 1/3 (face straight)');
            } else {
              setCamError('Could not obtain video frame size.');
              setStatus('Camera error');
            }
          }, 500);
          return;
        }
        videoReadyRef.current = true;
        setCameraActive(true);
        setCaptureEnabled(true);
        setStatus('Camera ready – Capture Image 1/3 (face straight)');
      }, { once: true });

      video.addEventListener('error', (e) => {
        setCamError('Video playback error');
        setStatus('Camera error');
        console.error(e);
      });

      await video.play();
    } catch (err) {
      console.error(err);
      setCamError(`Camera error: ${err.message}`);
      setStatus('Camera unavailable');
    }
  }, []);

  const stopCamera = () => {
    setCameraActive(false);
    setCaptureEnabled(false);
    stopVideoTracks();
    resetVideoElement();
    videoReadyRef.current = false;
    setCaptureCount(0);
    setCapturedImages([]);
    setStatus('Camera stopped');
  };

  const capture = () => {
    const video = videoRef.current;
    if (!videoReadyRef.current || video.readyState < 2 || video.videoWidth === 0) {
      setStatus('Camera not ready. Please wait.');
      return;
    }

    // Brightness flash effect
    setIsBrightening(true);
    setCaptureEnabled(false);

    setTimeout(() => {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      const pixel = ctx.getImageData(10, 10, 1, 1).data;
      console.log('Pixel at (10,10):', pixel);

      if (pixel[0] === 0 && pixel[1] === 0 && pixel[2] === 0 && pixel[3] === 0) {
        console.warn("⚠️ WARNING: Canvas read returned [0,0,0,0]. Your browser's Privacy Shields or Canvas Anti-Fingerprinting is blocking image capture!");
      }

      const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      console.log('Data URL length:', dataUrl.length);

      // Restore brightness smoothly
      setTimeout(() => {
        setIsBrightening(false);

        const newCaptures = [...capturedImages, dataUrl];
        setCapturedImages(newCaptures);
        const newCount = captureCount + 1;
        setCaptureCount(newCount);

        if (newCount === 1) {
          setStatus('✅ Image 1/3 captured! Now tilt or turn your face slightly (different angle)');
          setCaptureEnabled(true);
        } else if (newCount === 2) {
          setStatus('✅ Image 2/3 captured! Smile, or change lighting/glasses if desired');
          setCaptureEnabled(true);
        } else if (newCount === 3) {
          setStatus('✅ All 3 images captured! Processing...');
          setCaptureEnabled(false);
          setTimeout(async () => {
            try {
              console.log('=== CALLING onCaptureReady ===');
              await onCaptureReady(newCaptures);
              console.log('=== onCaptureReady SUCCESS ===');
            } catch (err) {
              console.error('=== onCaptureReady FAILED ===');
              console.error(err);
            }
          }, 500);
        }
      }, 400);
    }, 300);
  };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopVideoTracks();
      resetVideoElement();
    };
  }, []);

  return (
    <div className={styles.container}>
      <BrightnessFlash isActive={isBrightening} />
      {camError ? (
        <div className={styles.errorBox}>
          <span>⚠️ {camError}</span>
        </div>
      ) : (
        <div className={styles.videoWrapper}>
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className={styles.video}
          />
        </div>
      )}

      <div className={styles.controls}>
        {!cameraActive ? (
          <button onClick={startCamera} className={styles.actionBtn}>Start Camera</button>
        ) : (
          <button onClick={stopCamera} className={styles.actionBtn}>Stop Camera</button>
        )}
        {captureEnabled && captureCount < 3 && (
          <button onClick={capture} className={styles.captureBtn}>
            Capture {captureCount + 1}/3
          </button>
        )}
      </div>

      <div className={styles.captureProgress}>
        {captureCount > 0 && (
          <div style={{ textAlign: 'center', marginBottom: '10px' }}>
            <span style={{ fontSize: '0.9rem', color: '#666' }}>
              Progress: {captureCount} / 3 images captured
            </span>
            <div style={{ display: 'flex', justifyContent: 'center', gap: '5px', marginTop: '5px' }}>
              {[1, 2, 3].map((num) => (
                <div
                  key={num}
                  style={{
                    width: '20px',
                    height: '20px',
                    borderRadius: '50%',
                    backgroundColor: captureCount >= num ? '#4CAF50' : '#ddd',
                    transition: 'background-color 0.3s',
                  }}
                />
              ))}
            </div>
          </div>
        )}
      </div>
      <p className={styles.statusText}>{status}</p>
    </div>
  );
};

export default FacePrefilter;