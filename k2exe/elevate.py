"""Build the command that runs the engine as root."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "k2exe-installer"


def install_command(ids, reinstall=False, graphical=False):
    cmd = [sys.executable, "-u", str(LAUNCHER), "install", *ids]
    if reinstall:
        cmd.append("--reinstall")
    env = dict(os.environ)
    if os.geteuid() == 0:
        return cmd, env
    passwordless = subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
    if graphical and not passwordless:
        env["SUDO_ASKPASS"] = str(ROOT / "k2exe-askpass")
        return ["sudo", "-A", *cmd], env
    return ["sudo", *cmd], env
