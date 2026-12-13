"""실시간 시연을 준비하고 시작한다. 처음 한 번은 필요한 패키지를 이 폴더의 .venv에만 설치한다(인터넷 필요).

    윈도우: 2_live.bat 더블클릭        맥/리눅스: python3 start_live.py
뒤에 붙인 옵션은 live_server.py로 넘긴다 (예: --port 8771).
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
DONE = VENV / "ready.txt"


def main() -> int:
    need = (HERE / "requirements.txt").read_text(encoding="utf-8")
    if not (DONE.exists() and DONE.read_text(encoding="utf-8") == need and PY.exists()):
        if not (3, 10) <= sys.version_info[:2] <= (3, 13):
            print(f"지금 Python은 {sys.version.split()[0]}입니다. 3.10~3.13이 필요합니다.")
            print("https://www.python.org/downloads/ 에서 Python 3.13을 설치한 뒤 다시 실행하세요.")
            return 1
        print("처음 실행이라 필요한 패키지를 설치합니다. 인터넷 속도에 따라 몇 분 걸립니다.", flush=True)
        try:
            subprocess.run([sys.executable, "-m", "venv", "--clear", str(VENV)], check=True)
            subprocess.run([str(PY), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(HERE / "requirements.txt")], check=True)
        except subprocess.CalledProcessError:
            print("설치하지 못했습니다. 인터넷 연결을 확인하고 다시 실행하세요.")
            return 1
        DONE.write_text(need, encoding="utf-8")
    print("실시간 시연을 시작합니다. 이 창을 닫으면 끝납니다.", flush=True)
    try:
        return subprocess.run([str(PY), "-W", "ignore", str(HERE / "src" / "live_server.py"), *sys.argv[1:]]).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
