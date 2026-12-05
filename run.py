"""Start the SerbisyoQ web app:  python run.py  ->  http://localhost:8000"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
VENV_DIR = ROOT_DIR / ".venv"
REQUIREMENTS_FILE = ROOT_DIR / "requirements.txt"


def _venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def _install_requirements(python_exe: Path) -> None:
    if not REQUIREMENTS_FILE.exists():
        return
    print("Installing dependencies from requirements.txt...")
    subprocess.check_call(
        [str(python_exe), "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)]
    )


def _ensure_venv() -> None:
    venv_py = _venv_python()

    if not venv_py.exists():
        print("Creating virtual environment in .venv...")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV_DIR)])
        _install_requirements(venv_py)

    in_project_venv = Path(sys.prefix).resolve() == VENV_DIR.resolve()
    if not in_project_venv and os.environ.get("SERBISYOQ_BOOTSTRAPPED") != "1":
        env = os.environ.copy()
        env["SERBISYOQ_BOOTSTRAPPED"] = "1"
        raise SystemExit(
            subprocess.call([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        )

    if importlib.util.find_spec("uvicorn") is None:
        _install_requirements(Path(sys.executable))


if __name__ == "__main__":
    _ensure_venv()

    import uvicorn

    from app.config import settings

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.reload,
        reload_dirs=["app", "database"] if settings.reload else None,
    )
