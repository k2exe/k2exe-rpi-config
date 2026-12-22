"""Status checks, planning and installation. Stdlib only; used by the GUI, the menu and the CLI."""
import argparse
import hashlib
import json
import os
import pwd
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .catalog import APPS, BY_ID, USER_AGENT, fetch

STATE_FILE = Path("/var/lib/k2exe/state.json")
LOG_FILE = Path("/var/log/k2exe-installer.log")
OPT_DIR = Path("/opt/k2exe")
MARK = "@@"  # prefix of progress lines the GUI parses


# ---------------------------------------------------------------- system facts

def capture(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=False).stdout.strip()
    except FileNotFoundError:
        return ""


def arch():
    return capture("dpkg", "--print-architecture")


def os_release():
    info = {}
    for line in Path("/etc/os-release").read_text().splitlines():
        key, _, value = line.partition("=")
        info[key] = value.strip('"')
    return info


def memory_gb():
    meminfo = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    kb = lambda key: int(meminfo[key].split()[0])
    return kb("MemTotal") / 1048576, kb("SwapTotal") / 1048576


def build_jobs():
    ram, swap = memory_gb()
    return max(1, min(os.cpu_count() or 1, int((ram + swap) / 0.75)))


def system_report():
    release = os_release()
    ram, swap = memory_gb()
    free = shutil.disk_usage("/").free / 1e9
    lines = [f"OS: {release.get('PRETTY_NAME', '?')}   Architecture: {arch()}",
             f"Memory: {ram:.1f} GB RAM, {swap:.1f} GB swap   Free disk: {free:.0f} GB"]
    warnings = []
    if release.get("VERSION_CODENAME") not in ("bookworm", "trixie"):
        warnings.append("Only Debian/Raspberry Pi OS bookworm and trixie are supported.")
    if ram + swap < 1.8:
        warnings.append("Low memory: add swap before building from source.")
    if free < 3:
        warnings.append("Less than 3 GB of disk free; builds may fail.")
    return lines, warnings


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2) + "\n")
    temp.chmod(0o644)
    temp.replace(STATE_FILE)


def apt_versions(package):
    """(installed, candidate) for a Debian package, '' where there is none."""
    found = {}
    for line in capture("apt-cache", "policy", package).splitlines():
        key, _, value = line.strip().partition(": ")
        if key in ("Installed", "Candidate") and value != "(none)":
            found[key] = value
    return found.get("Installed", ""), found.get("Candidate", "")


def present(app, state):
    return app.id in state or shutil.which(app.binary) is not None


def codename():
    return os_release().get("VERSION_CODENAME", "")


def unavailable(app, cpu, release):
    """Why the app cannot be installed on this system, or ''."""
    if cpu not in app.arches:
        return "not available for " + cpu
    if release not in app.releases:
        return "needs " + " or ".join(app.releases)
    return ""


def status_of(app, state, latest, cpu, release):
    installed = state.get(app.id, {}).get("version", "")
    apt_installed, apt_candidate = apt_versions(app.apt_name) if app.apt_name else ("", "")
    blocked = unavailable(app, cpu, release)
    if blocked:
        status = blocked
    elif installed:
        status = "up to date" if installed == latest else ("update available" if latest else "installed")
    elif apt_installed:
        status = "apt version installed"
    elif shutil.which(app.binary):
        status = "installed outside this tool"
    else:
        status = "not installed"
    return {"id": app.id, "name": app.name, "category": app.category, "summary": app.summary,
            "installed": installed or apt_installed, "latest": latest, "apt": apt_candidate,
            "status": status, "supported": not blocked}


def all_status():
    state, cpu, release = load_state(), arch(), codename()

    def one(app):
        try:
            latest, error = app.latest(), ""
        except Exception as exc:  # a dead upstream must not take the whole list down
            latest, error = "", str(exc)
        row = status_of(app, state, latest, cpu, release)
        row["error"] = error
        return row

    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(one, APPS))


def plan(ids, state):
    """Selected apps plus missing requirements, requirements first."""
    order = []

    def add(app_id):
        if app_id in order:
            return
        for need in BY_ID[app_id].requires:
            if need in ids or not present(BY_ID[need], state):
                add(need)
        order.append(app_id)

    for app_id in ids:
        add(app_id)
    return order


# ---------------------------------------------------------------- installation

class Cancelled(Exception):
    pass


class Runner:
    """Runs commands, streams their output, and drops privileges for download and build."""

    def __init__(self, dry_run=False):
        self.dry_run = dry_run
        self.user = None
        name = os.environ.get("SUDO_USER")
        if not name and os.environ.get("PKEXEC_UID"):
            name = pwd.getpwuid(int(os.environ["PKEXEC_UID"])).pw_name
        if name and name != "root" and os.geteuid() == 0:
            self.user = pwd.getpwnam(name)
        home = Path(self.user.pw_dir) if self.user else Path.home()
        self.home = home
        self.work = home / ".cache" / "k2exe" / "build"
        self.log = None
        self.child = None
        self.protected = False
        self.cancelled = False

    def say(self, text):
        print(text, flush=True)
        if self.log:
            self.log.write(text + "\n")
            self.log.flush()

    def cancel(self, *_):
        self.cancelled = True
        # Killing apt or dpkg half way leaves the package database broken.
        if self.child and not self.protected:
            try:
                os.killpg(self.child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def run(self, *cmd, cwd=None, root=False, env=None, protected=False):
        if self.cancelled:
            raise Cancelled
        cmd = [str(c) for c in cmd]
        self.say("$ " + " ".join(cmd))
        if self.dry_run:
            return
        kwargs = {}
        full_env = dict(os.environ, **(env or {}))
        if not root and self.user:
            kwargs = {"user": self.user.pw_uid, "group": self.user.pw_gid,
                      "extra_groups": os.getgrouplist(self.user.pw_name, self.user.pw_gid)}
            full_env.update(HOME=self.user.pw_dir, USER=self.user.pw_name, LOGNAME=self.user.pw_name)
        self.protected = protected
        self.child = subprocess.Popen(
            cmd, cwd=cwd, env=full_env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True, **kwargs)
        for line in self.child.stdout:
            self.say(line.rstrip("\n"))
        code = self.child.wait()
        self.child = None
        if self.cancelled:
            raise Cancelled
        if code:
            raise RuntimeError(f"command failed with exit code {code}: {' '.join(cmd)}")

    def apt_install(self, packages):
        self.run("apt-get", "-o", "DPkg::Lock::Timeout=300", "install", "-y", "--no-install-recommends",
                 *packages, root=True, protected=True, env={"DEBIAN_FRONTEND": "noninteractive"})


def resolve_deps(deps):
    chosen = []
    for dep in deps:
        options = dep.split("|")
        chosen.append(next((o for o in options if apt_versions(o)[1]), options[0]))
    return chosen


def published_digest(app, url):
    """GitHub's sha256 for a release asset, or '' if it publishes none."""
    if not app.github_repo or "/releases/download/" not in url:
        return ""
    tag, name = url.split("/releases/download/")[1].split("/", 1)
    try:
        _, body = fetch(f"https://api.github.com/repos/{app.github_repo}/releases/tags/{tag}")
        for asset in json.loads(body)["assets"]:
            if asset["name"] == name:
                return (asset.get("digest") or "").removeprefix("sha256:")
    except Exception:
        pass
    return ""


def download(run, app, url, folder):
    target = folder / url.rsplit("/", 1)[1]
    run.run("curl", "-fL", "--retry", "3", "--proto", "=https", "--proto-redir", "=https",
            "-A", USER_AGENT, "-sS", "-o", target, url)
    if run.dry_run:
        return target
    expected = published_digest(app, url)
    if not expected:
        run.say("No published checksum for this download; relying on HTTPS.")
        return target
    with open(target, "rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"checksum mismatch for {target.name}")
    run.say("Checksum verified.")
    return target


def write_root_file(run, path, content, mode=0o644):
    run.say(f"write {path}")
    if not run.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(mode)


def build(run, app, archive, folder, jobs):
    source = folder / "src"
    run.run("mkdir", "-p", source)
    run.run("tar", "-xf", archive, "-C", source, "--strip-components=1")
    if app.kind == "autotools":
        if not run.dry_run and not (source / "configure").exists():
            run.run("sh", "./bootstrap.sh", cwd=source)
        run.run("./configure", *app.configure, cwd=source)
        run.run("make", f"-j{jobs}", cwd=source)
        run.run("make", "install", cwd=source, root=True)
    else:
        run.run("cmake", "-S", ".", "-B", "build", "-DCMAKE_BUILD_TYPE=Release", *app.configure, cwd=source)
        run.run("cmake", "--build", "build", "--parallel", jobs, cwd=source)
        run.run("cmake", "--install", "build", cwd=source, root=True)
    run.run("ldconfig", root=True)


def install_appimage(run, app, image):
    dest = OPT_DIR / app.id / f"{app.id}.AppImage"
    wrapper = Path("/usr/local/bin") / app.binary
    entry = Path(f"/usr/local/share/applications/k2exe-{app.id}.desktop")
    run.run("install", "-D", "-m", "755", image, dest, root=True)
    # Without /dev/fuse (containers, some chroots) the AppImage has to unpack itself instead.
    write_root_file(run, wrapper,
                    f'#!/bin/sh\n[ -e /dev/fuse ] || export APPIMAGE_EXTRACT_AND_RUN=1\nexec {dest} "$@"\n',
                    0o755)
    write_root_file(run, entry,
                    f"[Desktop Entry]\nType=Application\nName={app.name}\nExec={app.binary}\n"
                    "Icon=applications-other\nCategories=Network;HamRadio;\nTerminal=false\n")
    try:
        run.run(app.binary, "--version", env={"QT_QPA_PLATFORM": "offscreen"})
    except RuntimeError:
        # Do not leave a menu entry for a program that cannot start.
        if not run.dry_run:
            for path in (wrapper, entry, dest):
                path.unlink(missing_ok=True)
        raise


def direwolf_conf(run, folder):
    if not (run.home / "direwolf.conf").exists():
        run.run("cmake", "--build", "build", "--target", "install-conf", cwd=folder / "src")


def rtl_blacklist(run, folder):
    write_root_file(run, Path("/etc/modprobe.d/k2exe-rtl-sdr.conf"),
                    "blacklist dvb_usb_rtl28xxu\nblacklist rtl2832\nblacklist rtl2830\n")
    run.say("Reboot (or unplug the dongle and unload dvb_usb_rtl28xxu) before using the SDR.")


POST_STEPS = {"direwolf_conf": direwolf_conf, "rtl_blacklist": rtl_blacklist}


def install_one(run, app, version, cpu, jobs):
    folder = run.work / app.id
    run.run("rm", "-rf", folder)
    run.run("mkdir", "-p", folder)
    if app.deps:
        run.apt_install(resolve_deps(app.deps))
    url = app.url(version, cpu)
    archive = download(run, app, url, folder)
    if app.kind in ("autotools", "cmake"):
        build(run, app, archive, folder, jobs)
    elif app.kind == "deb":
        run.apt_install([archive])
    elif app.kind == "binary":
        run.run("install", "-m", "755", archive, Path("/usr/local/bin") / app.binary, root=True)
    elif app.kind == "appimage":
        install_appimage(run, app, archive)
    for step in app.post:
        POST_STEPS[step](run, folder)
    run.run("rm", "-rf", folder)


def install(ids, reinstall=False, dry_run=False):
    if os.geteuid() != 0 and not dry_run:
        sys.exit("Installing needs root: run with sudo.")
    run = Runner(dry_run)
    signal.signal(signal.SIGTERM, run.cancel)
    signal.signal(signal.SIGINT, run.cancel)
    if not dry_run:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        run.log = open(LOG_FILE, "a")
        run.say(f"---- {time.strftime('%F %T')} install {' '.join(ids)}")
    state, cpu, jobs = load_state(), arch(), build_jobs()
    order = plan(ids, state)
    results = {}
    try:
        run.run("apt-get", "-o", "DPkg::Lock::Timeout=300", "update", root=True, protected=True)
        run.apt_install(["curl", "ca-certificates"])
        for number, app_id in enumerate(order, 1):
            app = BY_ID[app_id]
            run.say(f"{MARK} start {app_id} {number} {len(order)}")
            try:
                reason = unavailable(app, cpu, codename())
                if reason:
                    raise RuntimeError(reason)
                blocked = [n for n in app.requires if results.get(n) == "failed"]
                if blocked:
                    raise RuntimeError(f"requirement failed: {', '.join(blocked)}")
                version = app.latest()
                if state.get(app_id, {}).get("version") == version and not reinstall:
                    results[app_id] = "current"
                else:
                    install_one(run, app, version, cpu, jobs)
                    results[app_id] = "ok"
                    if not dry_run:
                        state[app_id] = {"version": version, "installed_at": time.strftime("%F")}
                        save_state(state)
            except Cancelled:
                raise
            except Exception as exc:
                results[app_id] = "failed"
                run.say(f"ERROR: {app.name}: {exc}")
            run.say(f"{MARK} done {app_id} {results[app_id]}")
    except Cancelled:
        run.say("Cancelled.")
        return 130
    except Exception as exc:
        run.say(f"ERROR: {exc}")
        return 1
    failed = [a for a, r in results.items() if r == "failed"]
    run.say("Failed: " + ", ".join(failed) if failed else "All selected apps are installed.")
    return 1 if failed else 0


def print_table(rows):
    fmt = "{:10} {:14} {:14} {:22} {}"
    print(fmt.format("ID", "INSTALLED", "LATEST", "APT REPO", "STATUS"))
    for row in rows:
        print(fmt.format(row["id"], row["installed"] or "-", row["latest"] or "?",
                         row["apt"] or "-", row["status"]))
        if row["error"]:
            print(f"           version check failed: {row['error']}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="k2exe-installer")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show installed, latest and apt versions")
    add = sub.add_parser("install", help="install or update apps")
    add.add_argument("apps", nargs="*", metavar="APP", help="ids from 'list'")
    add.add_argument("--updates", action="store_true", help="everything installed that has an update")
    add.add_argument("--reinstall", action="store_true")
    add.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "list":
        print_table(all_status())
        return 0
    ids = list(args.apps)
    if args.updates:
        ids += [r["id"] for r in all_status() if r["status"] == "update available"]
    unknown = [i for i in ids if i not in BY_ID]
    if unknown:
        parser.error(f"unknown app: {', '.join(unknown)} (known: {', '.join(BY_ID)})")
    if not ids:
        if args.updates:
            print("Nothing to update.")
            return 0
        parser.error("name at least one app, or use --updates")
    return install(ids, args.reinstall, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
