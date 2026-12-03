"""Start the SerbisyoQ web app:  python run.py  ->  http://localhost:8000"""

import uvicorn

from app.config import settings

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.reload,
        reload_dirs=["app", "database"] if settings.reload else None,
    )
