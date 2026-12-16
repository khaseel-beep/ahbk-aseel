import base64
import io
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import psutil

try:
    import mss
    from PIL import Image
    HAS_SCREEN = True
except ImportError:
    HAS_SCREEN = False

APP_PIN = os.environ.get("PC_REMOTE_PIN", "2026")
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
UI_FILE = BASE_DIR / "www" / "index.html"

app = FastAPI(title="PC Remote Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def verify_pin(x_pin: str | None):
    if x_pin != APP_PIN:
        raise HTTPException(status_code=401, detail="Invalid PIN")


@app.get("/api/stats")
def get_stats(x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    uptime_seconds = int(time.time() - psutil.boot_time())
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    return {
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "uptime_seconds": uptime_seconds,
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "ram_used_gb": round(mem.used / (1024 ** 3), 1),
        "ram_total_gb": round(mem.total / (1024 ** 3), 1),
        "ram_percent": mem.percent,
        "disk_used_gb": round(disk.used / (1024 ** 3), 1),
        "disk_total_gb": round(disk.total / (1024 ** 3), 1),
        "disk_percent": disk.percent,
    }


@app.get("/api/screen")
def get_screen(x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    if not HAS_SCREEN:
        raise HTTPException(status_code=501, detail="Install mss and pillow for screen capture")
    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        img.thumbnail((960, 540))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=65)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"image": f"data:image/jpeg;base64,{b64}"}


@app.post("/api/power/{action}")
def power_action(action: str, x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    system = platform.system().lower()
    if system == "windows":
        commands = {
            "shutdown": ["shutdown", "/s", "/t", "5"],
            "restart": ["shutdown", "/r", "/t", "5"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
        }
    else:
        commands = {
            "shutdown": ["sudo", "shutdown", "-h", "now"],
            "restart": ["sudo", "reboot"],
            "sleep": ["systemctl", "suspend"],
            "lock": ["loginctl", "lock-session"],
        }

    if action not in commands:
        raise HTTPException(status_code=400, detail="Unsupported action")

    subprocess.Popen(commands[action])
    return {"status": "ok", "action": action}


@app.get("/")
def serve_ui():
    return FileResponse(UI_FILE)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
