#!/bin/bash
export PYTHONPATH=$PYTHONPATH:$(pwd)/backend/services
# 1. ALWAYS stay in the root directory so Python can resolve the package layout
cd /home/kaustubhpatil_in/face_attendance

# 2. Strict optimization flags for low-resource 4GB RAM cloud environment
export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1
export NUMEXPR_NUM_THREADS=1

# 3. Feed Python BOTH your project path and the hidden folders where the C++ extension lives
export PYTHONPATH=/home/kaustubhpatil_in/face_attendance:/home/kaustubhpatil_in/.local/lib/python3.10/site-packages:/home/kaustubhpatil_in/.local/lib/python3.10/site-packages/rpe_index-1.2.0-py3.10-linux-x86_64.egg

# 4. Run Uvicorn targeting 'backend.app:app'
uvicorn backend.app:app --host 0.0.0.0 --port 8000 --workers 1