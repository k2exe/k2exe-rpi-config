"""Menu installer for SSH sessions: whiptail, with a numbered-prompt fallback."""
import shutil
import subprocess

from . import engine
from .elevate import install_command


def choose_whiptail(rows):
    args = []
    for row in rows:
        label = f"{row['name'][:22]:22} {row['latest']:9} {row['status']}"
        args += [row["id"], label, "ON" if row["status"] == "update available" else "OFF"]
    result = subprocess.run(
        ["whiptail", "--title", "K2EXE Ham Radio Installer", "--separate-output", "--checklist",
         "Space selects, Enter continues. Updates are preselected.", "22", "76", "14", *args],
        stderr=subprocess.PIPE, text=True)
    return result.stderr.split() if result.returncode == 0 else []


def choose_plain(rows):
    for number, row in enumerate(rows, 1):
        print(f"{number:3}. {row['name']:24} {row['latest']:10} {row['status']}")
    answer = input("Numbers to install (space separated, empty to quit): ")
    return [rows[int(n) - 1]["id"] for n in answer.split() if n.isdigit() and 0 < int(n) <= len(rows)]


def main():
    lines, warnings = engine.system_report()
    print("\n".join(lines + ["Warning: " + w for w in warnings]))
    print("Checking for the latest releases...")
    rows = [r for r in engine.all_status() if r["supported"] and r["latest"]]
    if not rows:
        print("Could not reach any release server. Check the network connection.")
        return 1
    whiptail = shutil.which("whiptail")
    ids = (choose_whiptail if whiptail else choose_plain)(rows)
    if not ids:
        print("Nothing selected.")
        return 0
    plan = engine.plan(ids, engine.load_state())
    print("Will install: " + ", ".join(plan))
    if input("Continue? [y/N] ").strip().lower() != "y":
        return 0
    cmd, env = install_command(ids)
    return subprocess.run(cmd, env=env).returncode
