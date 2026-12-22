"""Tests message.so with the real gsd-housekeeping, on a private message bus: dbus-run-session -- python3 test/message.py [MESSAGE.SO [UNIT]]

Plays both systemd ("this program was stopped") and the desktop that receives the messages. Nothing appears on your screen.
UNIT is a stopped program that is still in the log; its message is shown as well. describe.py must be next to MESSAGE.SO.
"""
import os
import subprocess
import sys

from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
loop = GLib.MainLoop()
messages = []

SYSTEMD = """<node><interface name="org.freedesktop.systemd1.Manager"><method name="Subscribe"/></interface></node>"""
DESKTOP = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/>
<arg type="s" direction="out"/></method>
<method name="GetCapabilities"><arg type="as" direction="out"/></method></interface></node>"""


def stopped(unit):
    """What systemd sends when the memory guard stops a program: the same result more than once."""
    for _ in range(3):
        bus.emit_signal(None, "/org/freedesktop/systemd1/unit/" + unit, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                        GLib.Variant("(sa{sv}as)", ("org.freedesktop.systemd1.Service",
                                                    {"Result": GLib.Variant("s", "oom-kill")}, [])))


def called(connection, sender, path, interface, method, parameters, invocation):
    if method == "Subscribe":       # gsd-housekeeping is ready
        invocation.return_value(None)
        GLib.timeout_add(1000, lambda: stopped("first_2eservice"))
        GLib.timeout_add(3000, lambda: stopped("vte_2dspawn_2dtest_2eservice"))     # another text: must be shown
        if len(sys.argv) > 2:
            GLib.timeout_add(5000, lambda: stopped("".join(c if c.isalnum() and c.isascii() else f"_{ord(c):02x}" for c in sys.argv[2])))
        GLib.timeout_add(7000, loop.quit)
    elif method == "Notify":
        hints = parameters[6]
        messages.append((parameters[3], parameters[4], "not kept" if hints.get("transient") else "kept", ("low", "normal", "critical")[hints.get("urgency", 1)]))
        invocation.return_value(GLib.Variant("(u)", (len(messages),)))
    elif method == "GetCapabilities":
        invocation.return_value(GLib.Variant("(as)", (["body", "actions", "persistence"],)))
    else:
        invocation.return_value(GLib.Variant("(ssss)", ("test", "test", "1", "1.2")))


for name, path, xml in (("org.freedesktop.systemd1", "/org/freedesktop/systemd1", SYSTEMD),
                        ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", DESKTOP)):
    bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], called, None, None)
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)

environment = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"} | {"GSETTINGS_BACKEND": "memory"}
library = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None
if library:
    environment["LD_PRELOAD"] = library
for program in ("/usr/libexec/gsd-housekeeping", "/usr/lib/gsd-housekeeping"):
    if os.path.exists(program):
        break
housekeeping = subprocess.Popen([program], env=environment)
GLib.timeout_add(20000, loop.quit)
loop.run()
housekeeping.kill()
housekeeping.wait()

print("with" if library else "without", "message.so:")
for message in messages:
    print("  ", *message, sep=" | ")
if library:
    expected = ["Application Stopped", "Virtual Terminal Stopped"]      # not in the log: GNOME's own text
    good = [m[0] for m in messages[:2]] == expected and len(messages) == len(sys.argv) and all(m[2:] == ("kept", "normal") for m in messages)
    print("PASS each message once, and it stays in the list" if good else "FAIL")
    sys.exit(not good)
