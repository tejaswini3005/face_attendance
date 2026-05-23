// File: src/components/FacePrefilter.jsx
import React, { useRef, useEffect, useState, useCallback } from 'react';
import { FaceMesh } from '@mediapipe/face_mesh';
import styles from './FacePrefilter.module.css';

const FacePrefilter = ({ onCaptureReady }) => {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const intervalRef = useRef(null);
  const faceMeshRef = useRef(null);
  const capturedRef = useRef(false);
  const mountedRef = useRef(true);
  const processingRef = useRef(false);
  const [status, setStatus] = useState('Initializing camera…');
  const [camError, setCamError] = useState('');

  const readError = (err) => {
    if (!err) return 'Unknown error';
    if (typeof err === 'string') return err;
    if (err.message) return err.message;
    try { return JSON.stringify(err); } catch { return String(err); }
  };

  const stopVideoTracks = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop());
      streamRef.current = null;
    }
  };

  const resetVideoElement = () => {
    if (videoRef.current) {
      // Pause and remove srcObject BEFORE any further operations
      videoRef.current.pause();
      videoRef.current.srcObject = null;
      // Force a load to reset the media element state
      videoRef.current.load();
    }
  };

  const initMediaPipe = (video) => {
    if (!video || video.videoWidth === 0) return false;
    if (faceMeshRef.current) return true;

    const fm = new FaceMesh({
      locateFile: (file) => `https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/${file}`,
    });
    fm.setOptions({
      maxNumFaces: 1,
      refineLandmarks: true,
      minDetectionConfidence: 0.5,
      minTrackingConfidence: 0.5,
    });
    fm.onResults((results) => {
      if (!mountedRef.current || capturedRef.current) return;
      if (results.multiFaceLandmarks?.length > 0) {
        const lm = results.multiFaceLandmarks[0];
        const leftEye = lm[33], rightEye = lm[263], noseTip = lm[1], noseBridge = lm[168];
        const roll = Math.atan2(rightEye.y - leftEye.y, rightEye.x - leftEye.x) * 180 / Math.PI;
        const pitch = (noseTip.y - noseBridge.y) * 100;
        const yaw = (noseTip.x - (leftEye.x + rightEye.x) / 2) * 100;
        if (Math.abs(roll) < 15 && Math.abs(pitch) < 15 && Math.abs(yaw) < 15) {
          capturedRef.current = true;
          setStatus('Face aligned — capturing…');
          const canvas = document.createElement('canvas');
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          canvas.getContext('2d').drawImage(video, 0, 0);
          onCaptureReady(canvas.toDataURL('image/jpeg', 0.9));
        } else {
          setStatus(`Align face — roll ${roll.toFixed(0)}° pitch ${pitch.toFixed(0)} yaw ${yaw.toFixed(0)}`);
        }
      } else {
        setStatus('No face detected — look at camera');
      }
    });
    faceMeshRef.current = fm;
    return true;
  };

  const startFrameLoop = (video) => {
    if (intervalRef.current) clearInterval(intervalRef.current);
    intervalRef.current = setInterval(async () => {
      if (video.readyState >= 2 && faceMeshRef.current && !capturedRef.current && mountedRef.current && !processingRef.current) {
        try {
          processingRef.current = true;
          await faceMeshRef.current.send({ image: video });
        } catch (e) {
          // ignore frame errors
        } finally {
          processingRef.current = false;
        }
      }
    }, 120);
  };

  const startCamera = useCallback(async () => {
    if (!mountedRef.current) return;
    setCamError('');
    setStatus('Requesting camera…');

    // Clean up previous resources completely
    stopVideoTracks();
    resetVideoElement();
    if (faceMeshRef.current) {
      try { faceMeshRef.current.close(); } catch(e) {}
      faceMeshRef.current = null;
    }
    capturedRef.current = false;

    const constraintsList = [
      { video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' } },
      { video: { facingMode: 'user' } },
      { video: true },
    ];

    let stream = null;
    let lastErr = null;
    for (const constraints of constraintsList) {
      try {
        stream = await navigator.mediaDevices.getUserMedia(constraints);
        break;
      } catch (e) {
        lastErr = e;
      }
    }

    if (!stream) {
      setCamError(`Camera access denied: ${readError(lastErr)}`);
      setStatus('Camera unavailable');
      return;
    }

    streamRef.current = stream;
    const video = videoRef.current;
    if (!video || !mountedRef.current) return;

    // Assign the stream and wait for it to load
    video.srcObject = stream;
    video.muted = true;  // required for autoplay policies
    video.playsInline = true;

    // Wait for the 'loadedmetadata' event before calling play()
    const handleLoadedMetadata = async () => {
      video.removeEventListener('loadedmetadata', handleLoadedMetadata);
      try {
        await video.play();
        setStatus('Camera ready — detecting face…');
        // Now video dimensions are known, init MediaPipe and start loop
        if (initMediaPipe(video)) {
          startFrameLoop(video);
        } else {
          setCamError('Failed to initialize face detector');
        }
      } catch (playErr) {
        console.error('play() error:', playErr);
        setCamError(`Playback error: ${readError(playErr)}`);
        setStatus('Playback failed');
      }
    };

    video.addEventListener('loadedmetadata', handleLoadedMetadata, { once: true });
    // Fallback in case loadedmetadata doesn't fire (rare)
    setTimeout(() => {
      if (video.readyState === 0 && mountedRef.current && !video.srcObject) {
        video.dispatchEvent(new Event('loadedmetadata'));
      }
    }, 1000);
  }, []);

  const handleRetry = () => {
    startCamera();
  };

  // Start on mount
  useEffect(() => {
    mountedRef.current = true;
    startCamera();
    return () => {
      mountedRef.current = false;
      if (intervalRef.current) clearInterval(intervalRef.current);
      if (faceMeshRef.current) {
        try { faceMeshRef.current.close(); } catch(e) {}
      }
      stopVideoTracks();
      resetVideoElement();
    };
  }, [startCamera]);

  return (
    <div className={styles.container}>
      {camError ? (
        <div className={styles.errorBox}>
          <div className={styles.errorMessage}>
            <span>⚠️ {camError}</span>
            <button onClick={handleRetry} className={styles.retryBtn}>Retry Camera</button>
          </div>
        </div>
      ) : (
        <div className={styles.videoWrapper}>
          <video ref={videoRef} autoPlay playsInline muted className={styles.video} />
          <div className={styles.overlayGuide} />
        </div>
      )}
      <p className={styles.statusText}>{status}</p>
    </div>
  );
};

export default FacePrefilter;