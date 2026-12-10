"""Prepare an owner-specific Sites build and configure its private Linux agent."""
import base64
import getpass
import json
import re
import subprocess
import shutil
import shlex
import sys
import tarfile
from pathlib import Path

sites = Path(__file__).resolve().parent
sys.path.insert(0, str(sites.parent / "plugin"))
from site_config import site_origin
from vault import atomic_write


def build(project):
    if not re.fullmatch(r"appgprj_[a-zA-Z0-9]+", project):
        raise ValueError("无效项目 ID")
    manifest = sites / ".openai/hosting.json"
    template = json.loads(manifest.with_name("hosting.template.json").read_bytes())
    manifest.write_text(json.dumps(dict(template, project_id=project), indent=2))
    subprocess.run(["bash", "scripts/build.sh"], cwd=sites, check=True)
    subprocess.run(["node", "scripts/validate-artifact.mjs"], cwd=sites, check=True)
    with tarfile.open(sites / "site.tar.gz", "w:gz") as archive:
        for name in (".openai/hosting.json", "dist/server/index.js"):
            archive.add(sites / name, arcname=name)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--rebuild":
        build(sys.argv[2])
        return
    project = input("Sites 项目 ID (appgprj_…): ").strip()
    if not re.fullmatch(r"appgprj_[a-zA-Z0-9]+", project):
        raise ValueError("无效项目 ID")
    url = site_origin(input("该私有项目的 HTTPS 根地址: ").strip())
    uid = input("授权小号 UID: ").strip()
    if not uid.isdecimal():
        raise ValueError("无效 UID")
    auth = dict(url=url, uid=uid, site=getpass.getpass("Sites 服务访问令牌: ").strip(),
                agent=getpass.getpass("与 Sites 相同的 LINUX_AGENT_TOKEN: ").strip(),
                key=getpass.getpass("与 Sites 相同的 SECONDARY_CLIENT_KEY (Base64): ").strip())
    if not auth["site"] or not auth["agent"] or len(base64.b64decode(auth["key"], validate=True)) != 32:
        raise ValueError("缺少凭据或 AES-256 密钥长度不正确")
    build(project)
    config = Path.home() / ".config/bili-study" / (project + ".json")
    config.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    atomic_write(config, json.dumps(auth).encode())
    print("Sites 发布包:", sites / "site.tar.gz")
    if shutil.which("systemctl") and subprocess.run(
            ["systemctl", "--user", "show-environment"], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run([sys.executable, str(sites / "scripts/install-client-service.py"), str(config)], check=True)
        print("已启用当前用户的 systemd 服务。")
        return
    print("Linux 客户端启动命令:", shlex.join([sys.executable, str(sites.parent / "plugin/site_client.py"), "--config", str(config)]))


if __name__ == "__main__":
    main()
