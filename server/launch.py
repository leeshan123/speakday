"""Start one loopback instance from Finder or the terminal."""

import socket
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener

import uvicorn


def launch():
    headless = "--no-open" in sys.argv
    probe = build_opener(ProxyHandler({}))
    for port in range(8765, 8775):
        url = f"http://127.0.0.1:{port}"
        try:
            with probe.open(url + "/api/health", timeout=0.7) as r:
                if r.read(100) == b'{"app":"speakday"}':
                    print("이미 실행 중인 Speakday를 엽니다.", url, flush=True)
                    if not headless:
                        subprocess.run(["/usr/bin/open", url])
                    return
        except OSError:
            pass
        with socket.socket() as test:
            try:
                test.bind(("127.0.0.1", port))
            except OSError:
                continue
        break
    else:
        raise SystemExit("8765~8774 포트가 모두 사용 중입니다.")

    def show():
        for _ in range(100):
            try:
                with probe.open(url + "/api/health", timeout=0.4) as r:
                    if r.read(100) == b'{"app":"speakday"}':
                        if not headless:
                            subprocess.run(["/usr/bin/open", url])
                        return
            except OSError:
                pass
            time.sleep(0.15)

    print(
        f"\nSpeakday   {url}\n학습하는 동안 이 창을 열어 두세요. 종료하려면 Control + C를 누르세요.\n",
        flush=True,
    )
    threading.Thread(target=show, daemon=True).start()
    uvicorn.run(
        "server.main:app",
        host="127.0.0.1",
        port=port,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    launch()
