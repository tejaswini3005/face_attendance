import React, { useState, useRef } from "react";
import Webcam from "react-webcam";

const AutomatedRegister = () => {
  const webcamRef = useRef(null);
  const [employeeId, setEmployeeId] = useState("");
  const [name, setName] = useState("");
  const [status, setStatus] = useState("");
  const [isCapturing, setIsCapturing] = useState(false);

  // Hardware constraints: Forces the webcam to stream at 640x480 resolution
  const videoConstraints = {
  width: { ideal: 1920 },  
  height: { ideal: 1080 },
    facingMode: "user"
  };

  const base64ToBlob = (base64Data, contentType = "image/jpeg") => {
    const byteCharacters = atob(base64Data.split(",")[1]);
    const byteArrays = [];
    for (let offset = 0; offset < byteCharacters.length; offset += 512) {
      const slice = byteCharacters.slice(offset, offset + 512);
      const byteNumbers = new Array(slice.length);
      for (let i = 0; i < slice.length; i++) {
        byteNumbers[i] = slice.charCodeAt(i);
      }
      const byteArray = new Uint8Array(byteNumbers);
      byteArrays.push(byteArray);
    }
    return new Blob(byteArrays, { type: contentType });
  };

  const executeAutomatedCapture = async () => {
    if (!employeeId || !name) {
      setStatus("Please enter Employee ID and Name first.");
      return;
    }

    setIsCapturing(true);
    const capturedFiles = [];
    const prompts = [
      "Look straight at the camera...",
      "Tilt your head slightly left...",
      "Tilt your head slightly right...",
      "Look slightly up...",
      "Smile or adjust expression..."
    ];

    for (let i = 0; i < prompts.length; i++) {
      setStatus(`[Frame ${i + 1}/5] ${prompts[i]}`);
      await new Promise((resolve) => setTimeout(resolve, 800)); // Slightly increased delay for adjustments

      if (webcamRef.current) {
        const imageSrc = webcamRef.current.getScreenshot();
        if (imageSrc) {
          const blob = base64ToBlob(imageSrc);
          capturedFiles.push({ blob, filename: `frame_${i}.jpg` });
        }
      }
    }

    setStatus("Analyzing and compiling face profile. Sending to server...");
    sendBatchToServer(capturedFiles);
  };

  const sendBatchToServer = async (fileArray) => {
    const formData = new FormData();
    formData.append("employee_id", employeeId);
    formData.append("name", name);
    
    fileArray.forEach((item) => {
      formData.append("files", item.blob, item.filename);
    });

    try {
      const response = await fetch("http://localhost:8000/api/register", {
        method: "POST",
        body: formData,
      });

      const data = await response.json();

if (response.ok) {
  setStatus(`✅ Success: ${data.message || "Operation complete!"}`);
} else {
  // Safely unpack error details to prevent [object Object] rendering
  let errorMsg = "Registration failed.";
  if (data && data.detail) {
    if (typeof data.detail === "string") {
      errorMsg = data.detail;
    } else if (typeof data.detail === "object") {
      // Handles complex Pydantic validation lists or custom error objects
      errorMsg = data.detail.message || JSON.stringify(data.detail);
    }
  }
  setStatus(`❌ Error: ${errorMsg}`);
}
    } catch (error) {
      setStatus("❌ Network error connecting to face-attendance server.");
    } finally {
      setIsCapturing(false);
    }
  };

  return (
    <div style={{ textAlign: "center", maxWidth: "500px", margin: "auto" }}>
      <h3>Automated Multi-Angle Enrollment</h3>
      <input type="text" placeholder="ID" value={employeeId} onChange={e => setEmployeeId(e.target.value)} disabled={isCapturing} /><br/>
      <input type="text" placeholder="Full Name" value={name} onChange={e => setName(e.target.value)} disabled={isCapturing} /><br/><br/>
      
      {/* Wrapper container to manage UI sizing while keeping stream resolution high */}
      <div style={{ width: "100%", maxWidth: "400px", margin: "0 auto", overflow: "hidden", borderRadius: "8px" }}>
        <Webcam 
          audio={false} 
          ref={webcamRef} 
          screenshotFormat="image/jpeg" 
          videoConstraints={videoConstraints}
          style={{ width: "100%", height: "auto", transform: "scaleX(-1)" }} // Mirrors the display for natural UX
        />
      </div>
      
      <br/>
      <button onClick={executeAutomatedCapture} disabled={isCapturing}>
        {isCapturing ? "Capturing Stream..." : "Start Automatic Enrollment"}
      </button>
      <p style={{ fontWeight: "bold", color: "#333" }}>{status}</p>
    </div>
  );
};

export default AutomatedRegister;