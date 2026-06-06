# Face Attendance System

A face-based attendance system with liveness detection, anti-spoofing, dealer/employee management, and geofenced attendance verification.

---

## Tech Stack

- **Backend**: FastAPI, SQLAlchemy, PostgreSQL
- **ML**: InsightFace (buffalo_l), YOLO v12, MiniFASNet (anti-spoof), CVLFace
- **Vector DB**: Qdrant (local or cloud)
- **Frontend**: React

---

## Local Setup

### Prerequisites

- Python 3.10
- Node.js 18+
- PostgreSQL 14+
- Git

### 1. Clone the repo

```bash
git clone https://github.com/kaustubhpatil111/face_attendance.git
cd face_attendance
git checkout VM1
```

### 2. Create virtual environment

```bash
python3.10 -m venv venv
source venv/bin/activate
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
DB_HOST=localhost
DB_PORT=5432
DB_USER=attendance_user
DB_PASSWORD=yourpassword
DB_NAME=attendance

QDRANT_URL=
QDRANT_API_KEY=

DEBUG=true
```

### 5. Setup PostgreSQL

```bash
sudo -u postgres psql -c "CREATE USER attendance_user WITH PASSWORD 'yourpassword';"
sudo -u postgres psql -c "CREATE DATABASE attendance OWNER attendance_user;"
```

### 6. Convert anti-spoof models to ONNX

```bash
pip install onnxscript
python backend/convert_fasnet_onnx.py
```

### 7. Seed the database

```bash
python seed_db.py
```

This creates a default super admin:
- **Username**: `admin`
- **Password**: `admin123`

### 8. Build the frontend

```bash
cd frontend
npm install
npm run build
cd ..
```

### 9. Run the app

```bash
uvicorn backend.app:app --host 0.0.0.0 --port 8000 --reload
```

Visit `http://localhost:8000`

---

## Deploying on Google Cloud (GCP)

### Prerequisites

- GCP account with billing enabled
- `gcloud` CLI installed and authenticated
- Docker installed locally

### 1. Create a GCP project

```bash
gcloud projects create face-attendance-prod
gcloud config set project face-attendance-prod
```

### 2. Create a VM instance (e2-standard-2 = 2vCPU, 8GB)

```bash
gcloud compute instances create face-attendance-vm \
  --machine-type=e2-standard-2 \
  --image-family=ubuntu-2204-lts \
  --image-project=ubuntu-os-cloud \
  --boot-disk-size=50GB \
  --tags=http-server,https-server \
  --zone=asia-south1-a
```

### 3. Allow HTTP/HTTPS traffic

```bash
gcloud compute firewall-rules create allow-http \
  --allow=tcp:80,tcp:443,tcp:8000 \
  --target-tags=http-server,https-server
```

### 4. SSH into the VM

```bash
gcloud compute ssh face-attendance-vm --zone=asia-south1-a
```

### 5. Install dependencies on VM

```bash
sudo apt update && sudo apt install -y python3.10 python3.10-venv python3-pip nodejs npm postgresql nginx git
```

### 6. Clone and setup the project

```bash
git clone https://github.com/kaustubhpatil111/face_attendance.git
cd face_attendance
git checkout VM1
python3.10 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 7. Setup PostgreSQL

```bash
sudo -u postgres psql -c "CREATE USER attendance_user WITH PASSWORD 'yourpassword';"
sudo -u postgres psql -c "CREATE DATABASE attendance OWNER attendance_user;"
```

### 8. Configure environment

```bash
cp .env.example .env
nano .env  # fill in DB credentials
```

### 9. Convert ONNX models and seed DB

```bash
pip install onnxscript
python backend/convert_fasnet_onnx.py
python seed_db.py
```

### 10. Build frontend

```bash
cd frontend && npm install && npm run build && cd ..
```

### 11. Create systemd service

```bash
sudo tee /etc/systemd/system/face_attendance.service > /dev/null << 'EOF'
[Unit]
Description=Face Attendance App
After=network.target postgresql.service

[Service]
User=<your-vm-username>
WorkingDirectory=/home/<your-vm-username>/face_attendance
ExecStart=/home/<your-vm-username>/face_attendance/venv/bin/uvicorn backend.app:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable face_attendance
sudo systemctl start face_attendance
```

### 12. Configure nginx

```bash
sudo tee /etc/nginx/sites-enabled/face_attendance > /dev/null << 'NGINXEOF'
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
NGINXEOF

sudo nginx -t && sudo systemctl reload nginx
```

### 13. Setup SSL (optional but recommended)

```bash
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d your-domain.com
```

### GCP Cost Estimate

| Service | Spec | Monthly |
|---|---|---|
| Compute Engine | e2-standard-2 (2vCPU, 8GB) | ~$50 |
| Cloud SQL PostgreSQL | db-f1-micro | ~$10 |
| Persistent Disk | 50GB | ~$5 |
| Qdrant Cloud | Free tier (up to 1GB) | $0 |
| **Total** | | **~$65/month** |

---

## Useful Commands

```bash
# Check app status
sudo systemctl status face_attendance

# View live logs
sudo journalctl -u face_attendance -f

# Restart after code changes
git pull origin VM1
cd frontend && npm run build && cd ..
sudo systemctl restart face_attendance

# DB migrations (if new columns added)
sudo -u postgres psql -d attendance -c "ALTER TABLE ..."
```

---

## Default Credentials

| Role | Username | Password |
|---|---|---|
| Super Admin | `admin` | `admin123` |

> Change the admin password after first login.
