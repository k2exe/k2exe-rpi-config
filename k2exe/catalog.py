"""The apps the installer knows about, how to find their latest release, and how to install them."""
import re
import urllib.request
from dataclasses import dataclass, field

USER_AGENT = "k2exe-installer"
ALL_ARCHES = ("arm64", "armhf", "amd64")
ALL_RELEASES = ("bookworm", "trixie")


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.geturl(), resp.read().decode("utf-8", "replace")


def version_key(text):
    return [(int(n), s) for n, s in re.findall(r"(\d+)([a-z]?)", text)]


def newest(versions, where):
    if not versions:
        raise LookupError(f"no release found at {where}")
    return max(versions, key=version_key)


def github(repo, prefix=""):
    """Latest release tag, read from the redirect so the API rate limit is not used."""
    def lookup():
        url, _ = fetch(f"https://github.com/{repo}/releases/latest")
        match = re.search(rf"/releases/tag/{re.escape(prefix)}([0-9][\w.]*)$", url)
        return newest([match.group(1)] if match else [], url)
    return lookup


def parse_w1hkj(name, html):
    return newest(re.findall(rf'href="{name}-(\d+(?:\.\d+)+[a-z]?)\.tar\.gz"', html), name)


def w1hkj(name):
    return lambda: parse_w1hkj(name, fetch(f"https://www.w1hkj.org/files/{name}/")[1])


def parse_tqsl(html):
    return newest(re.findall(r"tqsl-(\d+(?:\.\d+)+)\.tar\.gz", html), "arrl.org")


def tqsl_latest():
    return parse_tqsl(fetch("https://www.arrl.org/tqsl-download")[1])


@dataclass
class App:
    id: str
    name: str
    category: str
    summary: str
    latest: object                 # () -> version string
    kind: str                      # autotools | cmake | deb | appimage | binary
    url: object                    # (version, arch) -> download URL
    binary: str                    # command that shows the app is present
    apt_name: str = ""             # Debian package, for comparison
    deps: tuple = ()               # apt packages; "a|b" means first one available
    requires: tuple = ()           # other catalog ids
    arches: tuple = ALL_ARCHES
    releases: tuple = ALL_RELEASES # Debian codenames the upstream build runs on
    configure: tuple = ()          # extra ./configure or cmake arguments
    github_repo: str = ""          # set to verify downloads against GitHub's asset digest
    post: tuple = field(default=())  # names of extra steps in engine.POST_STEPS


BUILD = ("build-essential", "pkg-config")
CMAKE = BUILD + ("cmake",)
FLTK = BUILD + (
    "libfltk1.3-dev", "libjpeg-dev", "libpng-dev", "libx11-dev", "libxft-dev",
    "libxinerama-dev", "libxcursor-dev", "zlib1g-dev", "libudev-dev",
)


def gh_asset(repo, tag, name):
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def w1hkj_app(name, title, summary, extra_deps=(), requires=(), configure=()):
    return App(
        id=name, name=title, category="Fldigi suite", summary=summary,
        latest=w1hkj(name), kind="autotools",
        url=lambda v, a: f"https://www.w1hkj.org/files/{name}/{name}-{v}.tar.gz",
        binary=name, apt_name=name, deps=FLTK + extra_deps, requires=requires, configure=configure,
    )


APPS = [
    App("hamlib", "Hamlib", "Rig control", "Radio control library and rigctl/rigctld",
        github("Hamlib/Hamlib"), "autotools",
        lambda v, a: gh_asset("Hamlib/Hamlib", v, f"hamlib-{v}.tar.gz"),
        "rigctl", "libhamlib-utils",
        deps=BUILD + ("libusb-1.0-0-dev", "libreadline-dev"),
        github_repo="Hamlib/Hamlib"),

    w1hkj_app("fldigi", "Fldigi", "Sound card digital modes (includes flarq)",
              ("libsamplerate0-dev", "libsndfile1-dev", "portaudio19-dev",
               "libpulse-dev", "libasound2-dev"), ("hamlib",)),
    w1hkj_app("flrig", "Flrig", "Transceiver control GUI"),
    w1hkj_app("flmsg", "Flmsg", "Message forms for NBEMS",
              # 4.0.24 uses pthread_create without including its header
              configure=("CXXFLAGS=-g -O2 -include pthread.h",)),
    w1hkj_app("flamp", "Flamp", "Amateur Multicast Protocol file transfer"),
    w1hkj_app("flwrap", "Flwrap", "File wrapper with checksums"),

    App("wsjtx", "WSJT-X", "Weak signal", "FT8, FT4, JT65, WSPR",
        github("WSJTX/wsjtx", "v"), "deb",
        lambda v, a: gh_asset("WSJTX/wsjtx", f"v{v}",
                              f"wsjtx-{v}-linux-{ {'arm64': 'aarch64', 'amd64': 'x86_64'}[a] }.deb"),
        "wsjtx", "wsjtx", arches=("arm64", "amd64"), releases=("trixie",), github_repo="WSJTX/wsjtx"),
    App("js8call", "JS8Call", "Weak signal", "Keyboard-to-keyboard weak signal mode (JS8Call-improved)",
        github("JS8Call-improved/JS8Call-improved", "v"), "appimage",
        lambda v, a: gh_asset(
            "JS8Call-improved/JS8Call-improved", f"v{v}",
            f"JS8Call-v{v}-{ {'arm64': 'aarch64', 'amd64': 'x86_64'}[a] }.AppImage"),
        "js8call", "js8call", arches=("arm64", "amd64"), releases=("trixie",),
        deps=("libfuse2t64", "libgpg-error0", "libegl1", "libgl1", "libfontconfig1", "libfreetype6",
              "libharfbuzz0b", "libusb-1.0-0"),
        github_repo="JS8Call-improved/JS8Call-improved"),

    App("direwolf", "Dire Wolf", "Packet / APRS", "Software TNC, digipeater and iGate",
        github("wb2osz/direwolf"), "cmake",
        lambda v, a: f"https://github.com/wb2osz/direwolf/archive/refs/tags/{v}.tar.gz",
        "direwolf", "direwolf",
        deps=CMAKE + ("libasound2-dev", "libudev-dev", "libavahi-client-dev", "libgpiod-dev"),
        requires=("hamlib",), post=("direwolf_conf",)),
    App("xastir", "Xastir", "Packet / APRS", "APRS mapping client",
        github("Xastir/Xastir", "Release-"), "autotools",
        lambda v, a: f"https://github.com/Xastir/Xastir/archive/refs/tags/Release-{v}.tar.gz",
        "xastir", "xastir",
        deps=BUILD + (
            "autoconf", "automake", "libmotif-dev", "libx11-dev", "libxt-dev", "libxext-dev",
            "libcurl4-openssl-dev", "libdb-dev", "libgeotiff-dev", "libproj-dev", "libshp-dev",
            "libpcre2-dev", "libwebp-dev", "libgraphicsmagick1-dev", "libax25-dev",
            "shapelib", "xfonts-100dpi", "xfonts-75dpi"),
        configure=("CPPFLAGS=-I/usr/include/geotiff",)),
    App("ardopcf", "ardopcf", "Winlink", "ARDOP modem (replaces piardopc)",
        github("pflarue/ardop"), "binary",
        lambda v, a: gh_asset("pflarue/ardop", v, "ardopcf_" + {
            "arm64": "arm_Linux_64", "armhf": "arm_Linux_32", "amd64": "amd64_Linux_64"}[a]),
        "ardopcf", deps=("libasound2t64|libasound2",), github_repo="pflarue/ardop"),
    App("pat", "Pat", "Winlink", "Winlink email client",
        github("la5nta/pat", "v"), "deb",
        lambda v, a: gh_asset("la5nta/pat", f"v{v}", f"pat_{v}_linux_{a}.deb"),
        "pat", "pat", github_repo="la5nta/pat"),

    App("tqsl", "TQSL", "Logging", "ARRL Logbook of The World signing",
        tqsl_latest, "cmake",
        lambda v, a: f"https://www.arrl.org/tqsl/tqsl-{v}.tar.gz",
        "tqsl", "trustedqsl",
        deps=CMAKE + ("libwxgtk3.2-dev", "libexpat1-dev", "libcurl4-openssl-dev", "libssl-dev",
                      "libdb-dev", "liblmdb-dev", "libsqlite3-dev", "zlib1g-dev")),

    App("rtl-sdr", "RTL-SDR (Blog drivers)", "SDR", "RTL-SDR drivers, including V4 dongle support",
        github("rtlsdrblog/rtl-sdr-blog", "V"), "cmake",
        lambda v, a: f"https://github.com/rtlsdrblog/rtl-sdr-blog/archive/refs/tags/V{v}.tar.gz",
        "rtl_test", "rtl-sdr",
        deps=CMAKE + ("libusb-1.0-0-dev",),
        configure=("-DINSTALL_UDEV_RULES=ON", "-DDETACH_KERNEL_DRIVER=ON"),
        post=("rtl_blacklist",)),
]

BY_ID = {app.id: app for app in APPS}
