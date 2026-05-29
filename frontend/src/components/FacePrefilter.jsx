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
              setStatus('Camera ready – click "Capture"');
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
        setStatus('Camera ready – click "Capture"');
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
    
    // Fix 1: Temporarily append to DOM (hidden) to force hardware rendering
    canvas.style.display = 'none';
    document.body.appendChild(canvas);

    // Fix 2: Add willReadFrequently to optimize for getImageData calls
    const ctx = canvas.getContext('2d', { willReadFrequently: true });

    // Fill with bright red to test
    ctx.fillStyle = 'red';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // Fix 3: Explicitly define width and height in drawImage
    try {
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    } catch (e) {
      console.error('drawImage failed:', e);
      setStatus('Capture error – check console');
      document.body.removeChild(canvas); // Cleanup on error
      return;
    }

    // Check a pixel
    const pixel = ctx.getImageData(10, 10, 1, 1).data;
    console.log('Pixel at (10,10):', pixel);

    // Fix 4: Alert you immediately in the console if anti-fingerprinting is active
    if (pixel[0] === 0 && pixel[1] === 0 && pixel[2] === 0 && pixel[3] === 0) {
      console.warn("⚠️ WARNING: Canvas read returned [0,0,0,0]. Your browser's Privacy Shields or Canvas Anti-Fingerprinting is blocking image capture! Disable extensions/shields for 127.0.0.1.");
    }

    // Draw green crosshair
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
    
    // Cleanup the hidden canvas
    document.body.removeChild(canvas);

    onCaptureReady(dataUrl);
    setStatus('Captured! Sending…');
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
        {captureEnabled && (
          <button onClick={capture} className={styles.captureBtn}>Capture</button>
        )}
      </div>
      <p className={styles.statusText}>{status}</p>
    </div>
  );
};

export default FacePrefilter;