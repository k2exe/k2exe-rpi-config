## K2EXE RPI config

Installer for amateur radio software that is missing or out of date in the Raspberry Pi OS
repositories. Supports bookworm and trixie (arm64 tested; armhf untested). WSJT-X and JS8Call need trixie on a 64-bit OS.

```bash
curl -fsSL https://raw.githubusercontent.com/k2exe/k2exe-rpi-config/master/install.sh | bash
```

Then start **K2EXE Ham Radio Installer** from the menu, or:

```bash
~/k2exe-rpi-config/k2exe-installer              # GUI, or text menu over SSH
~/k2exe-rpi-config/k2exe-installer list         # installed, latest and apt versions
sudo ~/k2exe-rpi-config/k2exe-installer install fldigi pat
sudo ~/k2exe-rpi-config/k2exe-installer install --updates
```

Logs go to `/var/log/k2exe-installer.log`. Source builds install to `/usr/local`.
Run the tests with `python3 -m unittest`.

## Legacy Ansible playbooks

The playbooks below are kept for reference and are partly broken; see
[docs/PROPOSAL.md](docs/PROPOSAL.md). They need Ansible installed by hand.

I created these to improve upon some of the other raspberry pi installer scripts for ham radio.  By using ansible we can create and describe desired states.  The following tools are installed in a base installation.

- Direwolf
- Flamp
- Flarq
- Fldigi
- Flmsg
- Flrig
- Flwrap
- Hamlib
- JS8call
- Pat(winlink)
- Piardop
- RTL-SDR
- TQSL
- WSJT-X
- Xastir

The following have ansible playbooks but are not included in the default playbook.yml

- Ampr-ripd
- Docker
- GPS time sync (ublox support) plugin in dongle during install
- Goestools
- JNOS
- Openwebrx (docker container)
- Nodered
- Pardop
- Pilinbpq
- RTC-ds-1307 (real time clock module)
- ~~Tinc (Onondaga County AMPRnet config)~~

Once installed cd into the directory where k2exe-rpi-config was installed/home/pi/k2exe-rpi-config if you used the installer script.

You may then issue the following command to install the default setup:

```bash
ansible-playbook playbook.yml
```

If you want to install or update only 1 specific package you can use ansible tags to limit the scope of the run.  Disclaimer a full run will take several hours to compile all of the software  available.

```bash
ansible-playbook playbook.yml --tags fldigi
```

If you want to install an optional playbook run the following and select the appropriate folder.
```bash
ansible-playbook rtc-ds-1307/main.yml
```
