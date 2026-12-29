import os
import sys
import subprocess
import threading
import time
import webbrowser
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / ".deps"))
HOST = "127.0.0.1"
PORT = int(os.getenv("YANBIAO_PORT","18736"))
URL = f"http://{HOST}:{PORT}/"


def running():
    try:
        with build_opener(ProxyHandler({})).open(URL+"health", timeout=.5) as resp:
            return json.load(resp)["application"] == "yanbiao-local-v1"
    except Exception:
        return False


def display():
    for _ in range(60):
        if running():
            break
        time.sleep(.15)
    else:
        return
    if "--desktop" in sys.argv:
        for env, rel in [("ProgramFiles(x86)", "Microsoft/Edge/Application/msedge.exe"),
                         ("ProgramFiles","Google/Chrome/Application/chrome.exe")]:
            exe=Path(os.getenv(env,"")) / rel
            if exe.is_file():
                subprocess.Popen([str(exe),"--app="+URL])
                return
    webbrowser.open(URL)


if __name__=="__main__":
    import uvicorn
    if "--serve" not in sys.argv:
        if running():
            display()
            sys.exit()
        threading.Thread(target=display,daemon=True).start()
    uvicorn.run("server:app", host=HOST, port=PORT, access_log=False, log_level="warning")
