# gnome-shell-oom-protect

Keeps Ubuntu's memory guard, `systemd-oomd`, from closing your **GNOME desktop** when another program fills the memory.

The guard stays on and can still end the programs that cause the problem. It just may not choose the desktop any more.

It also repairs GNOME's **"Application Stopped – Device memory is nearly full"** message: it **names the program**, appears once instead of several times, and moves to the notification list by itself instead of staying on top of your windows until you close it.

There is no `sudo`, no extra background program and no change to system files. Everything is in your home folder.

## Do you have this problem?

When memory runs out, one of these happens:

- **Wayland:** the screen goes black for a moment and you are back at the login screen. All your programs and unsaved work are gone.
- **X11 (older systems):** the "Oh no! Something has gone wrong" screen covers everything. The desktop has often already restarted behind it, and your programs still run.

Look for it in the log:

```bash
journalctl -u systemd-oomd | grep "Killed.*org.gnome.Shell"
```

If this prints a line, `systemd-oomd` ended your desktop, and this is for you. If not, something else was the cause.

## What goes wrong

`systemd-oomd` watches how much time programs lose waiting for memory. On Ubuntu it acts when your session loses more than 50 % for 20 seconds. It then ends the part of the session where the kernel searches hardest for memory to free, which is not always the part that uses the most.

GNOME Shell is active all the time, so it can be chosen although it is innocent. In the case that led to this project, one Python process used about 55 GB of 60 GB. The guard ended GNOME Shell, which used 3.2 GB, four times in six minutes. The Python process kept running until the kernel ended it.

GNOME does lower the risk for the *kernel's* own memory killer (`OOMScoreAdjust=-1000`), but `systemd-oomd` is a separate program and does not use that value.

## Install

```bash
./install.sh
```

The protection takes effect immediately, the message fix after the next login. Both survive restarts and updates. After the next login, `./install.sh check` should look like this:

```
OK   protected: org.gnome.Shell@ubuntu.service
OK   protected: gnome-session-manager@ubuntu.service
OK   protected: dbus.service
OK   the "Application Stopped" message names the program, comes once and stays in the list
OK   systemd-oomd is running: it can still end other programs before the computer hangs
```

| Command | |
|---|---|
| `./install.sh check` | Only checks, changes nothing |
| `./install.sh remove` | Removes everything |

The message fix needs a compiler (`sudo apt install gcc libc6-dev`). Without one, only the protection is installed.

If you do not want to log in again for the message fix, restart the small GNOME service that sends the message. systemd starts it again by itself:

```bash
systemctl --user kill --signal=KILL org.gnome.SettingsDaemon.Housekeeping.service
```

You also need Python 3 and a GNOME session that is started by systemd, which is normal on current distributions.

## What it does

It puts [`oom-protect.conf`](oom-protect.conf) in `~/.config/systemd/user/` for three services. The session ends if any of them is killed:

| Service | Why |
|---|---|
| `org.gnome.Shell@.service` | The desktop itself. On Wayland, all windows depend on it. |
| `gnome-session-manager@.service` | Manages the session |
| `dbus.service` | Connects all parts of the desktop. Some programs, such as Files, can run inside this service, so it can grow large. |

The setting is `ManagedOOMPreference=omit`, see [systemd.resource-control](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html#ManagedOOMPreference=none%7Cavoid%7Comit).

**The limit of this:** programs inside `dbus.service` are protected too. If one of them is what fills the memory, `systemd-oomd` cannot stop it, and the kernel has to.

## The "Application Stopped" message

The message comes from `gsd-housekeeping`, a part of GNOME Settings Daemon. Its code ([`gsd-systemd-notify.c`](https://gitlab.gnome.org/GNOME/gnome-settings-daemon/-/blob/50.0/plugins/housekeeping/gsd-systemd-notify.c)) makes the message annoying, easy to lose, and not very helpful:

| In GNOME | Effect | With this fix |
|---|---|---|
| Only knows programs started from an app icon | Everything else is "An application" | Names the program, its memory use, the reason and the command |
| Sent on every status change of the stopped program | The same message comes two or three times | One message per program (repeats within 10 seconds are skipped) |
| Marked as "critical" | Stays on top of your windows until you close it. It is in the notification list only until then, because closing deletes it. | Shown for a few seconds, then stays in the list |
| Marked as "transient" | Deleted as soon as it leaves the screen, so it could not move to the list by itself | Not marked |

For example, instead of "An application was using a lot of memory and was forced to stop":

> **launch.sh Stopped**
> Used up to 56.6 GB of memory and 22.4 GB of swap. The computer was running out of memory.
> Command: /home/me/launch.sh --lan

The reason tells you what to do next: "The computer was running out of memory", "It reached its own memory limit" (from `MemoryMax`), or the group it belongs to reached its limit or was running out of memory. In that case the message names the group, and the rest of the computer may have had enough memory.

[`message.c`](message.c) is a small library that is loaded into `gsd-housekeeping` only. [`describe.py`](describe.py) writes the text from the system log. You can also ask it about an earlier case that is still in the log:

```bash
journalctl --user | grep oom-kill          # shows the names of the units
python3 describe.py NAME-OF-THE-UNIT
```

Good to know:

- In a terminal tab, `systemd-oomd` ends everything in the tab, and the log does not say which program used the memory. If you started a plain shell, the message can then only say "Terminal Tab Stopped".
- The details are in English. If the log has no information, you see GNOME's own text.
- Values after words like `key`, `token` and `password` in the command are hidden, but other private parts of a command can be visible.
- The exact reason comes from the logs of the kernel and of `systemd-oomd`, which your user must be allowed to read (group `adm` or `systemd-journal`).

 The low disk space warning comes from the same program and is marked in the same way, so it changes too. In full screen, both go straight to the list without appearing on top.

As with every GNOME notification, closing the message with the X also removes it from the list.

## Recommended memory settings

- **Leave `systemd-oomd` on.** Without it, a computer that runs out of memory can hang for minutes before the kernel acts.
- **Keep swap on.** It gives the guard time to react. Swap does not replace memory, though: a program that constantly uses more than fits will still make everything slow. More swap does not fix that.
- **Give heavy programs a limit.** This is the best protection, because the problem never reaches the desktop. For example, on a computer with 64 GB:

  ```bash
  systemd-run --user --scope -p MemoryMax=40G -p MemorySwapMax=8G your-program
  ```

  If the program needs more, only that program is ended.

## Do not restart GNOME Shell on Wayland

On X11 you could restart GNOME Shell with `Alt+F2`, `r`, or with a shortcut that runs `killall -HUP gnome-shell`. On Wayland **this closes the whole session**. If you have such a shortcut from an older system, remove it in Settings → Keyboard → View and Customize Shortcuts → Custom Shortcuts. `./install.sh check` warns about it.

## Tested with

| | Version |
|---|---|
| System | Ubuntu 26.04.1 LTS, x86_64 |
| Kernel | 7.0.0-48-generic |
| **systemd and systemd-oomd** | **259.9** (`259.9-0ubuntu0.1`) |
| GNOME Shell | 50.1 (`50.1-0ubuntu1.5`), Wayland |
| GNOME Settings Daemon | 50.0 (`50.0-1ubuntu1`) |
| Memory | 60 GB usable, 64 GB swap file |

The original problem happened on Ubuntu 24.04 with GNOME 46 on X11. The protection itself has only been tested on the system in the table. The setting exists since systemd 248.

## Test it yourself

```bash
test/run.sh
```

This takes about half a minute and uses the real `systemd-oomd`. Two small programs compete for memory in a group that may only use 300 MB, so the rest of your computer is not affected. The bigger one stands for the desktop:

```
without protection, ended: desktop
with protection, ended:    program
PASS the unprotected desktop is ended
PASS the protected desktop stays, the other program is ended
```

GNOME will show two messages, "fill.py Stopped". Those are the two test programs.

It does not test a computer that is really out of memory, because that would put your open work at risk.

The message fix has its own tests. The second one uses the real `gsd-housekeeping` on a private message bus, so nothing appears on your screen (needs `python3-gi`):

```bash
python3 test/test_describe.py
dbus-run-session -- python3 test/message.py ~/.local/lib/gnome-shell-oom-protect/message.so
```

## License

[MIT](LICENSE). Not affiliated with the GNOME or systemd projects.
