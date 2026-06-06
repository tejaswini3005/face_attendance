// src/components/FacePrefilter.jsx
import React, { useRef, useState, useEffect, useCallback } from "react";
import styles from "./FacePrefilter.module.css";
import BrightnessFlash from "./BrightnessFlash";

const FacePrefilter = ({ onCaptureReady, onCancel }) => {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const mountedRef = useRef(true);
  const videoReadyRef = useRef(false);
  const captureTimeoutRef = useRef(null);

  const [status, setStatus] = useState('Press "Start Camera"');
  const [camError, setCamError] = useState("");
  const [cameraActive, setCameraActive] = useState(false);
  const [isBrightening, setIsBrightening] = useState(false);
  const [captureEnabled, setCaptureEnabled] = useState(false);
  const [captureCount, setCaptureCount] = useState(0);
  const [, setCapturedImages] = useState([]);
  const [captureIndicator, setCaptureIndicator] = useState(false);
  const [isCapturingSequence, setIsCapturingSequence] = useState(false);

  // ✅ NEW: Location states
  const [locationStatus, setLocationStatus] = useState("idle"); // idle | fetching | success | denied | unavailable
  const [location, setLocation] = useState(null); // { latitude, longitude }
  const [locationError, setLocationError] = useState("");


  // ─────────────────────────────────────────────────────────────
  // 📍 LOCATION HELPERS
  // ─────────────────────────────────────────────────────────────

  const fetchLocation = useCallback(() => {
    if (!navigator.geolocation) {
      setLocationStatus("unavailable");
      setLocationError("Geolocation is not supported by your browser.");
      return;
    }

    setLocationStatus("fetching");
    setLocationError("");

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (!mountedRef.current) return;
        setLocation({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
        });
        setLocationStatus("success");
        console.log(
          `[LOCATION] GPS obtained: (${pos.coords.latitude.toFixed(5)}, ${pos.coords.longitude.toFixed(5)})`
        );
      },
      (err) => {
        if (!mountedRef.current) return;
        setLocationStatus("denied");
        setLocation(null);
        switch (err.code) {
          case err.PERMISSION_DENIED:
            setLocationError("Location access denied. Attendance may fail if your dealer requires location.");
            break;
          case err.POSITION_UNAVAILABLE:
            setLocationError("Location unavailable. Please check your GPS.");
            break;
          case err.TIMEOUT:
            setLocationError("Location request timed out. Please try again.");
            break;
          default:
            setLocationError("Could not get location.");
        }
        console.warn("[LOCATION] Failed:", err.message);
      },
      {
        enableHighAccuracy: true,
        timeout: 10000,
        maximumAge: 60000, // cache for 1 min
      }
    );
  }, []);


  // ─────────────────────────────────────────────────────────────
  // 📷 CAMERA HELPERS
  // ─────────────────────────────────────────────────────────────

  const stopVideoTracks = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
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

  const showCaptureIndicator = () => {
    setCaptureIndicator(true);
    setTimeout(() => {
      if (mountedRef.current) setCaptureIndicator(false);
    }, 350);
  };

  const startCamera = useCallback(async () => {
    if (!mountedRef.current) return;
    setCamError("");
    setStatus("Requesting camera…");
    setCaptureEnabled(false);
    videoReadyRef.current = false;

    stopVideoTracks();
    resetVideoElement();

    // ✅ Fetch location when camera starts
    fetchLocation();

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user",
        },
      });

      streamRef.current = stream;
      const video = videoRef.current;
      if (!video || !mountedRef.current) return;

      video.srcObject = stream;
      video.muted = true;
      video.playsInline = true;
      video.style.width = "100%";
      video.style.height = "auto";

      video.addEventListener(
        "playing",
        () => {
          if (!mountedRef.current) return;
          if (video.videoWidth === 0 || video.videoHeight === 0) {
            setStatus("Video stream empty – retrying…");
            setTimeout(() => {
              if (video.videoWidth > 0 && video.videoHeight > 0) {
                videoReadyRef.current = true;
                setCameraActive(true);
                setCaptureEnabled(true);
                setStatus('Camera ready – click "Capture"');
              } else {
                setCamError("Could not obtain video frame size.");
                setStatus("Camera error");
              }
            }, 500);
            return;
          }
          videoReadyRef.current = true;
          setCameraActive(true);
          setCaptureEnabled(true);
          setStatus('Camera ready – click "Capture"');
        },
        { once: true }
      );

      video.addEventListener("error", (e) => {
        setCamError("Video playback error");
        setStatus("Camera error");
        console.error(e);
      });

      await video.play();
    } catch (err) {
      console.error(err);
      setCamError(`Camera error: ${err.message}`);
      setStatus("Camera unavailable");
    }
  }, [fetchLocation]);

  const stopCamera = () => {
    setCameraActive(false);
    setCaptureEnabled(false);
    stopVideoTracks();
    resetVideoElement();
    videoReadyRef.current = false;
    setCaptureCount(0);
    setCapturedImages([]);
    setLocation(null);
    setLocationStatus("idle");
    setLocationError("");
    setStatus("Camera stopped");
  };

  const captureSingleImage = async () => {
    const video = videoRef.current;
    if (!videoReadyRef.current || video.readyState < 2 || video.videoWidth === 0) {
      throw new Error("Camera not ready");
    }

    setIsBrightening(true);

    return new Promise((resolve) => {
      setTimeout(() => {
        const canvas = document.createElement("canvas");
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;

        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        const dataUrl = canvas.toDataURL("image/jpeg", 0.95);

        showCaptureIndicator();

        setTimeout(() => {
          setIsBrightening(false);
          resolve(dataUrl);
        }, 150);
      }, 200);
    });
  };


  // ─────────────────────────────────────────────────────────────
  // 📸 CAPTURE SEQUENCE
  // ─────────────────────────────────────────────────────────────

  const capture = async () => {
    if (isCapturingSequence) return;

    try {
      setIsCapturingSequence(true);
      setCaptureEnabled(false);

      // ✅ Re-fetch location if not yet obtained
      if (locationStatus !== "success") {
        setStatus("Fetching your location…");
        fetchLocation();
        // Give it 2 seconds to resolve before continuing
        await new Promise((resolve) => setTimeout(resolve, 2000));
      }

      setStatus("Capturing image 1 of 2...");
      const firstImage = await captureSingleImage();
      setCapturedImages([firstImage]);
      setCaptureCount(1);

      setStatus("Capturing image 2 automatically...");
      await new Promise((resolve) => {
        captureTimeoutRef.current = setTimeout(resolve, 1000);
      });

      const secondImage = await captureSingleImage();
      const finalImages = [firstImage, secondImage];
      setCapturedImages(finalImages);
      setCaptureCount(2);

      setStatus("✅ Both images captured successfully!");

      // ✅ Pass images AND location to parent
      setTimeout(() => {
        onCaptureReady(finalImages, location);
      }, 300);

    } catch (err) {
      console.error(err);
      setStatus("Capture failed. Please try again.");
      setCaptureEnabled(true);
    } finally {
      setIsCapturingSequence(false);
    }
  };


  // ─────────────────────────────────────────────────────────────
  // 🔁 LIFECYCLE
  // ─────────────────────────────────────────────────────────────

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (captureTimeoutRef.current) clearTimeout(captureTimeoutRef.current);
      stopVideoTracks();
      resetVideoElement();
    };
  }, []);


  // ─────────────────────────────────────────────────────────────
  // 🎨 LOCATION BADGE HELPER
  // ─────────────────────────────────────────────────────────────

  const renderLocationBadge = () => {
    if (locationStatus === "idle") return null;

    const badge = {
      fetching:    { icon: "⏳", text: "Fetching location…",          color: "#f0a500" },
      success:     { icon: "📍", text: `Location obtained`,            color: "#4CAF50" },
      denied:      { icon: "⚠️", text: locationError,                  color: "#ff9800" },
      unavailable: { icon: "❌", text: "Geolocation not supported",    color: "#f44336" },
    }[locationStatus];

    if (!badge) return null;

    return (
      <div style={{
        display: "flex",
        alignItems: "center",
        gap: "6px",
        padding: "6px 12px",
        borderRadius: "8px",
        backgroundColor: badge.color + "22",
        border: `1px solid ${badge.color}`,
        fontSize: "0.8rem",
        color: badge.color,
        marginTop: "8px",
        flexWrap: "wrap",
      }}>
        <span>{badge.icon}</span>
        <span>{badge.text}</span>
        {locationStatus === "success" && location && (
          <span style={{ opacity: 0.7, fontSize: "0.75rem" }}>
            ({location.latitude.toFixed(4)}, {location.longitude.toFixed(4)})
          </span>
        )}
        {(locationStatus === "denied" || locationStatus === "unavailable") && (
          <button
            onClick={fetchLocation}
            style={{
              marginLeft: "auto",
              padding: "2px 8px",
              fontSize: "0.75rem",
              borderRadius: "4px",
              border: `1px solid ${badge.color}`,
              background: "transparent",
              color: badge.color,
              cursor: "pointer",
            }}
          >
            Retry
          </button>
        )}
      </div>
    );
  };


  // ─────────────────────────────────────────────────────────────
  // 🖼️ RENDER
  // ─────────────────────────────────────────────────────────────

  return (
    <div className={styles.container}>
      <BrightnessFlash isActive={isBrightening} />

      {/* Camera / Error area */}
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
          {captureIndicator && (
            <div className={styles.captureIndicator}>
              <div className={styles.captureDot}></div>
              <span>Captured</span>
            </div>
          )}
        </div>
      )}

      {/* Location badge */}
      {renderLocationBadge()}

      {/* Controls */}
      <div className={styles.controls}>
        {!cameraActive ? (
          <button onClick={startCamera} className={styles.actionBtn}>
            Start Camera
          </button>
        ) : (
          <button onClick={stopCamera} className={styles.actionBtn}>
            Stop Camera
          </button>
        )}
        {captureEnabled && captureCount < 2 && (
          <button
            onClick={capture}
            className={styles.captureBtn}
            disabled={isCapturingSequence}
          >
            {isCapturingSequence ? "Capturing..." : "Capture"}
          </button>
        )}
        {onCancel && (
          <button onClick={onCancel} className={styles.cancelBtn}>
            Cancel
          </button>
        )}
      </div>

      {/* Capture progress */}
      <div className={styles.captureProgress}>
        {captureCount > 0 && (
          <div style={{ textAlign: "center", marginBottom: "10px" }}>
            <span style={{ fontSize: "0.9rem", color: "#666" }}>
              Progress: {captureCount} / 2 images captured
            </span>
            <div style={{
              display: "flex",
              justifyContent: "center",
              gap: "5px",
              marginTop: "5px",
            }}>
              {[1, 2].map((num) => (
                <div
                  key={num}
                  style={{
                    width: "20px",
                    height: "20px",
                    borderRadius: "50%",
                    backgroundColor: captureCount >= num ? "#4CAF50" : "#ddd",
                    transition: "background-color 0.3s",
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