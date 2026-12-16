"""安裝 skill。用法：python3 install.py claude｜codex｜both

做四件事，不碰其他檔案：
  1. 把 skill 複製到 ~/.claude/skills/（Claude Code）或 ~/.agents/skills/（Codex）。
  2. 在 ~/.etoro-demo/venv 建一個獨立的 Python 環境。
  3. 在裡面裝 pandas、numpy、requests、matplotlib。
  4. 建 ~/.etoro-demo/.env 讓你填金鑰。已經有就不動它。
"""
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

NAME = "etoro-demo-portfolio"
SRC = Path(__file__).resolve().parent / "skills" / NAME
TARGETS = {"claude": Path.home() / ".claude" / "skills", "codex": Path.home() / ".agents" / "skills"}
HOME = Path.home() / ".etoro-demo"


def main():
    which = sys.argv[1] if len(sys.argv) == 2 else ""
    if which not in ("claude", "codex", "both"):
        sys.exit("用法：python3 install.py claude 或 codex 或 both")
    if sys.version_info < (3, 9):
        sys.exit("需要 Python 3.9 以上。")
    for k in TARGETS if which == "both" else [which]:
        dest = TARGETS[k] / NAME
        shutil.copytree(SRC, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".env"))
        print(f"skill 已放到 {dest}")
    HOME.mkdir(exist_ok=True)
    if not (HOME / "venv").exists():
        print("建立 Python 環境，大約一分鐘……")
        venv.create(HOME / "venv", with_pip=True)
    py = HOME / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([str(py), "-m", "pip", "install", "-q", "-r", str(SRC / "requirements.txt")], check=True)
    env = HOME / ".env"
    if not env.exists():
        shutil.copyfile(SRC / ".env.example", env)
        env.chmod(0o600)
    print(f"\n完成。下一步：用文字編輯器打開 {env}，填兩把金鑰。")


if __name__ == "__main__":
    main()
