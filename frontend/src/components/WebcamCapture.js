import React, { useRef, useState, useEffect } from 'react';

function WebcamCapture({ onCapture }) {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const [stream, setStream] = useState(null);

  const startCamera = async () => {
    try {
      // Set explicit resolution limits directly on the browser webcam interface
      const s = await navigator.mediaDevices.getUserMedia({ 
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: "user"
        } 
      });
      if (videoRef.current) {
        videoRef.current.srcObject = s;
      }
      setStream(s);
    } catch (err) {
      console.error("Camera access failed:", err);
    }
  };

  const stopCamera = () => {
    if (stream) {
      stream.getTracks().forEach(track => track.stop());
      setStream(null);
    }
  };

  // Clean up stream if component unmounts unexpectedly
  useEffect(() => {
    return () => {
      if (stream) {
        stream.getTracks().forEach(track => track.stop());
      }
    };
  }, [stream]);

  const capture = () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas) return;

    // Dynamically hooks onto the hardware stream resolution (now 640x480)
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0);
    
    canvas.toBlob(blob => {
      if (blob) {
        onCapture(blob);
      }
    }, 'image/jpeg', 0.95);
  };

  return (
    <div style={{ textAlign: 'center' }}>
      <div style={{ width: "100%", maxWidth: "400px", margin: "0 auto", overflow: "hidden", borderRadius: "8px" }}>
        <video 
          ref={videoRef} 
          autoPlay 
          playsInline
          style={{ width: "100%", height: "auto", transform: "scaleX(-1)" }} 
        />
      </div>
      <canvas ref={canvasRef} style={{ display: 'none' }} />
      <div style={{ marginTop: '10px' }}>
        {!stream ? (
          <button onClick={startCamera}>Start Camera</button>
        ) : (
          <>
            <button onClick={capture} style={{ marginRight: '5px', fontWeight: 'bold' }}>Capture Face</button>
            <button onClick={stopCamera} style={{ background: '#777', color: '#fff' }}>Stop Camera</button>
          </>
        )}
      </div>
    </div>
  );
}

export default WebcamCapture;