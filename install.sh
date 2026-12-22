#!/usr/bin/env bash
# Keeps systemd-oomd from ending the GNOME desktop when memory runs out. For the current user, needs no sudo.
#   ./install.sh           set up, then check
#   ./install.sh check     only check
#   ./install.sh remove    undo
here=$(cd "$(dirname "$0")" && pwd)
config="${HOME:?}/.config/systemd/user"
# If one of these is killed, the session ends. "@" units are templates: this covers @ubuntu, @gnome, @wayland and @x11.
units="org.gnome.Shell@.service gnome-session-manager@.service dbus.service"
file=oom-protect.conf
lib="$HOME/.local/lib/gnome-shell-oom-protect"; sender=org.gnome.SettingsDaemon.Housekeeping.service      # sends the "Application Stopped" message

die() { echo "$*" >&2; exit 1; }
running() {     # the running units that belong to the names above
    local u
    for u in $units; do systemctl --user list-units --plain --no-legend --state=active "${u/@./@*.}" | awk '{print $1}'; done
}
marked() {      # systemd-oomd reads this mark from the control group of the unit
    local group
    group=$(systemctl --user show "$1" -p ControlGroup --value)
    python3 -c 'import os, sys; sys.exit(os.getxattr(sys.argv[1], "user.oomd_omit") != b"1")' "/sys/fs/cgroup$group" 2>/dev/null
}

check() {
    local u ok=1 path schema=org.gnome.settings-daemon.plugins.media-keys command
    for u in $(running); do
        if marked "$u"; then echo "OK   protected: $u"; else echo "NO   not protected: $u"; ok=0; fi
    done
    running | grep -q '^org.gnome.Shell@' || { echo "NO   GNOME Shell does not run as a systemd service here"; ok=0; }
    if [ -e "$config/$sender.d/message.conf" ]; then
        if grep -qs "$lib/message.so" "/proc/$(systemctl --user show $sender -p MainPID --value)/maps"; then
            echo "OK   the \"Application Stopped\" message names the program, comes once and stays in the list"
        else
            echo "NOTE the message fix is installed and starts working after the next login"
        fi
    else
        echo "NOTE the message fix is not installed"
    fi
    if systemctl is-active -q systemd-oomd; then
        echo "OK   systemd-oomd is running: it can still end other programs before the computer hangs"
    else
        echo "NOTE systemd-oomd is not running: nothing to protect against, but also no early help when memory runs out"
    fi
    [ -n "$(swapon --show --noheadings)" ] || echo "NOTE no swap: memory problems then come much more suddenly"
    if [ "$XDG_SESSION_TYPE" = wayland ]; then
        for path in $(gsettings get $schema custom-keybindings 2>/dev/null | grep -o "/[^']*"); do
            command=$(gsettings get "$schema.custom-keybinding:$path" command)
            case $command in *kill*gnome-shell*)
                echo "WARN the shortcut $(gsettings get "$schema.custom-keybinding:$path" binding) runs $command: on Wayland this closes the whole session" ;;
            esac
        done
    fi
    [ $ok = 1 ]
}

[ "$(id -u)" != 0 ] || die "Run this as your normal user, not as root."
case "${1:-install}" in
check) check ;;
install)
    for u in $units; do
        mkdir -p "$config/$u.d" && install -m 644 "$here/$file" "$config/$u.d/$file" || exit 1
    done
    # Built in a new file first: the old one may be in use.
    if command -v gcc >/dev/null && mkdir -p "$lib" "$config/$sender.d" &&
        gcc -O2 -Wall -shared -fPIC "$here/message.c" -o "$lib/message.so.new" -ldl && mv "$lib/message.so.new" "$lib/message.so" && install -m 644 "$here/describe.py" "$lib/describe.py"; then
        printf '# gnome-shell-oom-protect: see message.c\n[Service]\nEnvironment=LD_PRELOAD=%s\n' "$lib/message.so" > "$config/$sender.d/message.conf"
    else
        echo "NOTE gcc is missing or failed: installing without the message fix (Ubuntu/Debian: sudo apt install gcc libc6-dev)"
    fi
    systemctl --user daemon-reload || exit 1
    # Normally active at once; if not, set it for the running session as well.
    for u in $(running); do marked "$u" || systemctl --user set-property --runtime "$u" ManagedOOMPreference=omit; done
    echo "Installed."
    check ;;
remove)
    for u in $units; do
        if grep -qs gnome-shell-oom-protect "$config/$u.d/$file"; then rm "${config:?}/${u:?}.d/${file:?}"; fi
        rmdir "$config/$u.d" 2>/dev/null
    done
    rm -f "${config:?}/$sender.d/message.conf" "${lib:?}/message.so" "${lib:?}/message.so.new" "${lib:?}/describe.py"
    rmdir "$config/$sender.d" "$lib" 2>/dev/null
    systemctl --user daemon-reload
    echo "Removed: systemd-oomd may choose the desktop again." ;;
*) sed -n 2,5p "$0"; exit 2 ;;
esac
