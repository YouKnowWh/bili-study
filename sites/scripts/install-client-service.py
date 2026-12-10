"""Install a per-project Linux user service from an existing private config."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


def unit_argument(value):
    # Escape systemd specifiers, environment expansion and argument quoting.
    value = str(value)
    if any(ord(c) < 32 for c in value):
        raise ValueError("Unsupported control character in path")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    config = args.config.expanduser().resolve(strict=True)
    if not re.fullmatch(r'appgprj_[a-zA-Z0-9]+\.json', config.name):
        parser.error("Expected project config created by sites/setup.py")
    if config.stat().st_uid != os.getuid() or config.stat().st_mode & 0o077:
        parser.error("Config must be private to the current user (chmod 600)")
    root = Path(__file__).resolve().parents[2]
    unit_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    service = unit_dir / ("bili-study-" + config.stem + ".service")
    command = " ".join(map(unit_argument, [sys.executable, root / "plugin/site_client.py", "--config", config]))
    service.write_text("[Unit]\nDescription=Bili Study private Sites client\n\n[Service]\n"
                       f"ExecStart={command}\nRestart=always\nRestartSec=3\nUMask=0077\n"
                       "\n[Install]\nWantedBy=default.target\n")
    for action in (["daemon-reload"], ["enable", service.name], ["restart", service.name]):
        subprocess.run(["systemctl", "--user", *action], check=True)


if __name__ == "__main__":
    main()
