#!/usr/bin/env python3
"""Says which program was stopped because of memory, and why: describe.py UNIT [TITLE FROM GNOME]

Prints the title on the first line and the text below it. Prints nothing if the log does not know the unit.
Called by message.c. It also works for older cases that are still in the log.
"""
import html
import json
import os
import re
import subprocess
import sys
import time

SHELLS = r"(ba|z|da|k|fi|c|tc)?sh"
RUNNERS = re.compile(rf"({SHELLS}|python[\d.]*|node|perl|ruby|env)$")


def journal(*arguments):
    result = subprocess.run(["journalctl", "--no-pager", *arguments], capture_output=True, text=True, errors="replace", timeout=2)
    return result.stdout.splitlines()


def program(command):
    """The name people know: "fill.py" for "/usr/bin/python3 -u /home/me/fill.py 100"."""
    words = command.split()
    name = os.path.basename(words[0])
    if RUNNERS.match(name):
        for word in words[1:]:
            if not word.startswith("-") and "=" not in word:
                return os.path.basename(word)
    return name


def size(number):
    return f"{number / 2**30:.1f} GB" if number >= 2**30 else f"{number / 2**20:.0f} MB"


def has_app(unit):
    """GNOME finds the name of a normal app by itself. This follows its own way of reading the unit name."""
    name = unit.split("@")[0] if unit.endswith(".service") else unit.rpartition("-")[0]
    name = re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m[1], 16)), name.rpartition("-")[2])
    folders = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    folders += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return bool(name) and any(os.path.exists(f"{folder}/applications/{name}.desktop") for folder in folders)


def describe(unit, entries, kernel, gnome_title="", guard_log=()):
    """entries: what systemd logged about the unit, newest first. kernel, guard_log: messages of the kernel and of systemd-oomd from
    the same time."""
    command = memory = swap = None
    guard = False
    for entry in entries:
        message = entry.get("MESSAGE") or ""
        if entry.get("JOB_TYPE") == "start":
            started = re.match(r"Started \S+ - (.*)\.$", message)
            command = started and started[1].removeprefix("[systemd-run] ")
            break
        memory = memory or int(entry.get("MEMORY_PEAK") or 0)
        swap = swap or int(entry.get("MEMORY_SWAP_PEAK") or 0)
        guard = guard or "systemd-oomd killed" in message

    process = group = None
    for line in kernel:
        killed = re.search(r"constraint=(\w+),.*?(?:oom_memcg=(\S+?),)?task_memcg=(\S+?),task=(.*),pid=(\d+)", line)
        if killed and killed[3].rpartition("/")[2] == unit:
            process, pid = killed[4], killed[5]
            group = (killed[2] or "").rpartition("/")[2]
            for other in kernel:
                used = re.search(rf"Killed process {pid} .*anon-rss:(\d+)kB", other)
                if used:
                    memory = memory or int(used[1]) * 1024

    short = None                # the group that was short of memory, according to systemd-oomd
    for line in guard_log:
        reason = re.match(r"Killed (\S+) due to memory (?:pressure for (\S+) being|used)", line)
        if reason and reason[1].rpartition("/")[2] == unit:
            short = (reason[2] or "").rpartition("/")[2] or "-.slice"

    # A command starts with a path. Anything else is a description such as "Application launched by gnome-shell".
    is_command = bool(command) and command.startswith("/")
    terminal = re.match(r"(vte|ptyxis)-spawn-", unit)
    if has_app(unit) and gnome_title:
        title = gnome_title
    elif is_command and not re.fullmatch(SHELLS, program(command)):
        title = f"{program(command)} Stopped"
    elif terminal:
        title = "Terminal Tab Stopped"
    else:
        title = f"{process or unit.rpartition('.')[0]} Stopped"

    text = []
    if memory:
        text.append(f"Used up to {size(memory)} of memory" + (f" and {size(swap)} of swap." if swap and swap >= 2**20 else "."))
    if guard and short is None:
        text.append("The memory guard (systemd-oomd) stopped it.")
    elif guard and re.fullmatch(r"-\.slice|user(-\d+)?\.slice|user@\d+\.service", short):     # everything, or the whole session
        text.append("The computer was running out of memory.")
    elif guard:
        text.append(f"Its group ({short}) was running out of memory.")
    elif group == unit:
        text.append("It reached its own memory limit.")
    elif group:
        text.append(f"It reached the memory limit of its group ({group}).")
    elif process:
        text.append("The computer ran out of memory.")
    lines = [" ".join(text)] if text else []
    if process and process not in title:
        lines.append(f"Process: {process}.")        # GNOME shows all lines as one paragraph
    if is_command:
        command = re.sub(r"(?i)((?:key|token|password|passwd|secret)\w*[=\s]+)\S+", r"\1***", command)
        lines.append("Command: " + (command if len(command) <= 200 else command[:200] + "…"))
    return title, "\n".join(html.escape(line, quote=False) for line in lines)


def main():
    unit = sys.argv[1]
    for _ in range(8):          # systemd writes the memory use to the log at about the same time as the message comes
        entries = [json.loads(line) for line in journal("-r", "-n", "300", "-o", "json", f"USER_UNIT={unit}")]
        stopped = next((e for e in entries if e.get("UNIT_RESULT") == "oom-kill"), None)
        if stopped and any(e.get("MEMORY_PEAK") for e in entries[:entries.index(stopped) + 1]):
            break
        time.sleep(0.1)
    if stopped is None:
        return
    second = int(stopped["__REALTIME_TIMESTAMP"]) // 10**6
    # Reading these two needs the group "adm" or "systemd-journal". Without it, they are just empty.
    then = ("-o", "cat", "--since", f"@{second - 30}", "--until", f"@{second + 5}")
    kernel, guard_log = journal("-k", *then), journal("-u", "systemd-oomd", *then)
    title, text = describe(unit, entries, kernel, " ".join(sys.argv[2:]), guard_log)
    print(title, text, sep="\n", end="")


if __name__ == "__main__":
    main()
