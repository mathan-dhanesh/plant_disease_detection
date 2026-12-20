import os
import sys

# Ensure backend directory is in path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(CURRENT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    is_prod = bool(os.environ.get("RENDER") or os.environ.get("PRODUCTION"))
    uvicorn.run(
        "backend:app",
        host="0.0.0.0" if is_prod else "127.0.0.1",
        port=port,
        reload=not is_prod
    )
