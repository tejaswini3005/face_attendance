#!/bin/bash
cd /home/kaustubh/face-attendance-system
export PYTHONPATH=.
uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000