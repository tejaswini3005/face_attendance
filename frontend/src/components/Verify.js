import React, { useState, useRef, useEffect } from 'react';

function Verify() {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const [stream, setStream] = useState(null);
  const [statusMessage, setStatusMessage] = useState("Position your face...");
  const [isCompleted, setIsCompleted] = useState(false);
  const [employee, setEmployee] = useState(null);

const startStream = async () => {
  try {
    const s = await navigator.mediaDevices.getUserMedia({ 
      video: { 
        width: { ideal: 640 }, 
        height: { ideal: 480 },
        facingMode: "user"
      } 
    });
    videoRef.current.srcObject = s;
    setStream(s);
  } catch (err) {
    setStatusMessage("Camera access denied");
  }
};

  const stopStream = () => {
    if (stream) {
      stream.getTracks().forEach(track => track.stop());
      setStream(null);
    }
  };

  useEffect(() => {
    startStream();
    return () => stopStream();
  }, []);

  useEffect(() => {
    if (!stream || isCompleted) return;

    const interval = setInterval(async () => {
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (!video || !canvas) return;

      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);

      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.9));
      const formData = new FormData();
      formData.append('file', blob, 'verify.jpg');

      try {
        const res = await fetch('http://localhost:8000/api/verify', { method: 'POST', body: formData });
        const data = await res.json();
        if (data.status === 'success') {
          setEmployee({ name: data.name, employee_id: data.employee_id, distance: data.distance });
          setStatusMessage(`Welcome ${data.name}!`);
          setIsCompleted(true);
          clearInterval(interval);
          stopStream();
        } else if (data.status === 'failed') {
          setStatusMessage('⚠️ Spoof attempt detected!');
        } else {
          setStatusMessage(data.message || 'Scanning...');
        }
      } catch (err) {
        console.error('Stream error:', err);
      }
    }, 800);

    return () => clearInterval(interval);
  }, [stream, isCompleted]);

return (
  <div style={{ textAlign: 'center' }}>
    <h2>{statusMessage}</h2>
    {!isCompleted && (
      <>
        {/* Manage responsive viewports safely with styles instead of rigid HTML attributes */}
        <div style={{ width: "100%", maxWidth: "500px", margin: "0 auto", overflow: "hidden", borderRadius: "8px" }}>
          <video 
            ref={videoRef} 
            autoPlay 
            muted 
            style={{ width: "100%", height: "auto", transform: "scaleX(-1)" }} 
          />
        </div>
        <canvas ref={canvasRef} style={{ display: 'none' }} />
        <p>Smile naturally – attendance will be captured automatically.</p>
      </>
    )}
    {employee && (
      <div style={{ border: '2px solid green', padding: '1rem', margin: '1rem' }}>
        <h3>{employee.name}</h3>
        <p>ID: {employee.employee_id}</p>
        <p>Match distance: {employee.distance.toFixed(4)}</p>
      </div>
    )}
  </div>
);
}

export default Verify;