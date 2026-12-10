"""Register this checkout in the current user's Codex MCP configuration."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", default="codex")
    config = parser.parse_args()
    codex = shutil.which(config.codex)
    if not codex and os.name == "nt":
        directory = Path(os.environ["LOCALAPPDATA"]) / "OpenAI/Codex/bin"
        codex = max(directory.glob("*/codex.exe"), key=lambda p: p.stat().st_mtime, default=None)
    if not codex:
        parser.error("Install Codex first.")
    server = Path(__file__).resolve().parent / "plugin/server.py"
    subprocess.run([sys.executable, str(server), "--help"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([str(codex), "mcp", "add", "bili-study", "--env", "PYTHONUTF8=1", "--",
                    sys.executable, str(server)], check=True)


if __name__ == "__main__":
    main()

