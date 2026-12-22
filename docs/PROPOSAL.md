# Review and update proposal (December 2026)

The playbooks were last changed in May 2023. Since then Raspberry Pi OS has moved through
bookworm to trixie, and several download pages have changed.

## What is broken

Checked by running the old commands against today's sites and Debian arm64 package lists.

| Area | Problem |
|---|---|
| `install.sh` | `sudo pip install ansible` is refused on bookworm and later (PEP 668). |
| fldigi, flrig, flmsg, flamp, flwrap | The SourceForge scrape returns `2.0.13a` (flrig's version) for all five, so four of them would request a file that does not exist. |
| WSJT-X | The version scrape returns nothing; releases moved to GitHub (`WSJTX/wsjtx`). |
| JS8Call | files.js8call.com has an expired certificate and the scrape returns nothing. `libgfortran-10-dev` is gone. The install check compares a version with a whole result object, so it always reinstalls. |
| piardop | The version scrape returns nothing, and it downloads a 32-bit binary. |
| TQSL | `libwxgtk3.0-gtk3-dev` is gone. |
| Xastir | `libpcre3-dev` is gone in trixie. `xset` fails without a display. |
| Updates in general | Dire Wolf, Xastir and RTL-SDR pull new source, but `creates:` guards then skip the rebuild, so "update" does nothing. |
| RTL-SDR | Uses `git://`, which failed from the test network, and lacks RTL-SDR Blog V4 support. |
| rtc-ds1307 | `/boot/config.txt` is now `/boot/firmware/config.txt`. |
| gps | `dst:` should be `dest:`; a shell pipeline is run with `command`. |
| `tasks/main.yml`, `openwebrx/requirements.yml` | Malformed YAML structure. |
| openwebrx | Pins a 32-bit ARM image. |

## Proposal

1. **Replace the Ansible layer for the main apps with a small stdlib Python installer.**
   Ansible has to be installed before anything works, and the GUI needs version checks of its
   own anyway. *(Done on this branch.)*
2. **One catalog, three front ends:** Tkinter wizard, whiptail menu, command line. *(Done.)*
3. **Use upstream release files** where they exist (Pat, WSJT-X, JS8Call, ardopcf) and build
   the rest from release tarballs, not development branches. *(Done.)*
   The upstream WSJT-X and JS8Call builds need trixie; on bookworm they are marked unavailable.
4. **Record installed versions** in `/var/lib/k2exe/state.json` so updates are detected. *(Done.)*
5. **Replace piardop with ardopcf**, and JS8Call with the maintained JS8Call-improved. *(Done.)*
6. **Retire the old playbooks** once you are happy with the installer. *(Not done: nothing was deleted.)*
7. **Port the optional extras if you still use them:** LinBPQ, OpenWebRX, GPS time, DS1307 clock,
   goestools, JNOS, ampr-ripd, Node-RED, Docker. *(Not done.)*

## Possible additions

QLog (logging), SDR++ (SDR receiver) and Graywolf (APRS) all publish current releases.
Uninstall support is not implemented.
