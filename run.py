"""One-command setup and start:  python run.py   (add --setup-only to just install)."""
import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def main() -> None:
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 or newer is required.")
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Node.js (with npm) is required. Install the LTS version from nodejs.org.")

    if not PYTHON.exists():
        print("Creating virtual environment...")
        venv.create(VENV, with_pip=True)
    subprocess.check_call([PYTHON, "-m", "pip", "install", "-q", "-r", BACKEND / "requirements.txt"])
    if not (FRONTEND / "node_modules").exists():
        subprocess.check_call([npm, "install"], cwd=FRONTEND)
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
    if "--setup-only" in sys.argv:
        print("Setup complete.")
        return

    processes = [
        subprocess.Popen([PYTHON, "-m", "uvicorn", "app.main:app", "--port", "8000"], cwd=BACKEND),
        subprocess.Popen([npm, "run", "dev"], cwd=FRONTEND),
    ]
    print("\n  Open http://localhost:5173   (Ctrl+C to stop)\n")
    try:
        while all(p.poll() is None for p in processes):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                if sys.platform == "win32":  # also stop npm's child processes
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                                   capture_output=True)
                else:
                    process.terminate()


if __name__ == "__main__":
    main()
