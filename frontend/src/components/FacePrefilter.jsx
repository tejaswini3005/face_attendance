// src/components/FacePrefilter.jsx
import React, { useRef, useState, useEffect, useCallback } from 'react';
import styles from './FacePrefilter.module.css';

const FacePrefilter = ({ onCaptureReady }) => {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const mountedRef = useRef(true);
  const videoReadyRef = useRef(false);    // true when frame is visible

  const [status, setStatus] = useState('Press "Start Camera"');
  const [camError, setCamError] = useState('');
  const [cameraActive, setCameraActive] = useState(false);
  const [captureEnabled, setCaptureEnabled] = useState(false);
  const [captureCount, setCaptureCount] = useState(0);  // Track 2-image captures
  const [capturedImages, setCapturedImages] = useState([]);  // Store 2 images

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

      // Wait until the video actually starts playing (first frame rendered)
      video.addEventListener('playing', () => {
        if (!mountedRef.current) return;
        // Double-check that the video has dimensions (non-zero)
        if (video.videoWidth === 0 || video.videoHeight === 0) {
          setStatus('Video stream empty – retrying…');
          // Retry after a short delay (sometimes the first frame is zero)
          setTimeout(() => {
            if (video.videoWidth > 0 && video.videoHeight > 0) {
              videoReadyRef.current = true;
              setCameraActive(true);
              setCaptureEnabled(true);
              setStatus('Camera ready – Capture Image 1/2 (face straight)');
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
        setStatus('Camera ready – Capture Image 1/2 (face straight)');
      }, { once: true });

      video.addEventListener('error', (e) => {
        setCamError('Video playback error');
        setStatus('Camera error');
        console.error(e);
      });

      // Kick off playback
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
    console.log('=== Capture Debug ===');
    console.log('videoReadyRef:', videoReadyRef.current);
    console.log('readyState:', video.readyState);
    console.log('networkState:', video.networkState);
    console.log('paused:', video.paused);
    console.log('videoWidth:', video.videoWidth, 'videoHeight:', video.videoHeight);
    console.log('currentTime:', video.currentTime);
    
    if (!videoReadyRef.current || video.readyState < 2 || video.videoWidth === 0) {
      setStatus('Camera not ready. Please wait.');
      return;
    }

    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    
    canvas.style.display = 'none';
    document.body.appendChild(canvas);

    const ctx = canvas.getContext('2d', { willReadFrequently: true });

    ctx.fillStyle = 'red';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    try {
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    } catch (e) {
      console.error('drawImage failed:', e);
      setStatus('Capture error – check console');
      document.body.removeChild(canvas);
      return;
    }

    const pixel = ctx.getImageData(10, 10, 1, 1).data;
    console.log('Pixel at (10,10):', pixel);

    if (pixel[0] === 0 && pixel[1] === 0 && pixel[2] === 0 && pixel[3] === 0) {
      console.warn("⚠️ WARNING: Canvas read returned [0,0,0,0]. Your browser's Privacy Shields or Canvas Anti-Fingerprinting is blocking image capture! Disable extensions/shields for 127.0.0.1.");
    }

    ctx.strokeStyle = '#00ff00';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(canvas.width / 2 - 10, canvas.height / 2);
    ctx.lineTo(canvas.width / 2 + 10, canvas.height / 2);
    ctx.moveTo(canvas.width / 2, canvas.height / 2 - 10);
    ctx.lineTo(canvas.width / 2, canvas.height / 2 + 10);
    ctx.stroke();

    const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
    console.log('Data URL length:', dataUrl.length);
    
    document.body.removeChild(canvas);

    // ── 2-Image Capture Flow (UPDATED) ────────────────────────
    const newCaptures = [...capturedImages, dataUrl];
    setCapturedImages(newCaptures);
    const newCount = captureCount + 1;
    setCaptureCount(newCount);

    if (newCount === 1) {
      setStatus('✅ Image 1/2 captured! Now tilt or turn your face slightly');
    } else if (newCount === 2) {
      setStatus('✅ All 2 images captured! Processing...');
      setCaptureEnabled(false);
      
      // Send all 2 images as array to DealerDashboard
      setTimeout(async () => {
  try {
    console.log('=== CALLING onCaptureReady ===');
    console.log('Captured images:', newCaptures);

    await onCaptureReady(newCaptures);

    console.log('=== onCaptureReady SUCCESS ===');

  } catch (err) {
    console.error('=== onCaptureReady FAILED ===');
    console.error(err);
  }
}, 500);
    }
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
      {camError ? (
        <div className={styles.errorBox}>
          <span>⚠️ {camError}</span>
        </div>
      ) : (
        <div className={styles.videoWrapper}>
          <video ref={videoRef} autoPlay playsInline muted className={styles.video} />
        </div>
      )}

      <div className={styles.controls}>
        {!cameraActive ? (
          <button onClick={startCamera} className={styles.actionBtn}>Start Camera</button>
        ) : (
          <button onClick={stopCamera} className={styles.actionBtn}>Stop Camera</button>
        )}
        {captureEnabled && captureCount < 2 && (
          <button onClick={capture} className={styles.captureBtn}>
            Capture {captureCount + 1}/2
          </button>
        )}
      </div>
      <div className={styles.captureProgress}>
        {captureCount > 0 && (
          <div style={{ textAlign: 'center', marginBottom: '10px' }}>
            <span style={{ fontSize: '0.9rem', color: '#666' }}>
              Progress: {captureCount} / 2 images captured
            </span>
            <div style={{ display: 'flex', justifyContent: 'center', gap: '5px', marginTop: '5px' }}>
              {[1, 2].map((num) => (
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