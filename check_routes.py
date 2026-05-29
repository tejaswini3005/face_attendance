import sys
sys.path.insert(0, '.')
from backend.app import app
for route in app.routes:
    if hasattr(route, 'methods'):
        print(list(route.methods), route.path)