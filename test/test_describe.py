"""Tests the text of the message with log lines from real cases: python3 test/test_describe.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from describe import describe  # noqa: E402


def log(unit, command, memory=None, swap=None, guard=False):
    entries = [{"MESSAGE": f"Started {unit} - {command}.", "JOB_TYPE": "start"}]
    if guard:
        entries.append({"MESSAGE": f"{unit}: systemd-oomd killed 6 process(es) in this unit."})
    entries.append({"MESSAGE": f"{unit}: Failed with result 'oom-kill'.", "UNIT_RESULT": "oom-kill"})
    if memory:
        entries.append({"MESSAGE": f"{unit}: Consumed ...", "MEMORY_PEAK": str(memory), "MEMORY_SWAP_PEAK": str(swap or 0)})
    return entries[::-1]


def kernel(unit, task="python3", group=None):
    limit = f"constraint=CONSTRAINT_MEMCG,nodemask=(null),oom_memcg=/user.slice/{group}," if group else "constraint=CONSTRAINT_NONE,global_oom,"
    return [f"oom-kill:{limit}task_memcg=/user.slice/app.slice/{unit},task={task},pid=77,uid=1000",
            f"Killed process 77 ({task}) total-vm:123852kB, anon-rss:30720kB, file-rss:6888kB"]


def oomd(unit, group):
    return (f"Killed /user.slice/app.slice/{unit} due to memory pressure for /user.slice/{group} being 63.83% > 50.00% for > 20s "
            "with reclaim activity")


class Describe(unittest.TestCase):
    def test_terminal_tab_with_a_script_and_the_guard(self):
        unit = "ptyxis-spawn-38f50bab.scope"
        title, text = describe(unit, log(unit, "[systemd-run] /home/me/launch.sh --lan", 60815052800, 24003588096, True), [], guard_log=[oomd(unit, "user@1000.service")])
        self.assertEqual(title, "launch.sh Stopped")
        self.assertEqual(text, "Used up to 56.6 GB of memory and 22.4 GB of swap. The computer was running out of memory.\n"
                               "Command: /home/me/launch.sh --lan")

    def test_group_that_the_guard_found_short(self):
        def reason(*guard_log):
            return describe("a.service", log("a.service", "/opt/a", 2**30, guard=True), [], guard_log=guard_log)[1]
        self.assertIn("Its group (work.slice) was running out of memory.", reason(oomd("b.service", "x.slice"), oomd("a.service", "work.slice")))
        self.assertIn("The computer was running out", reason(
            "Killed /user.slice/a.service due to memory used (1) / total (2) and swap used (3) / total (4) being more than 90.00%"))
        self.assertIn("The memory guard (systemd-oomd) stopped it.", reason(oomd("b.service", "work.slice")))

    def test_terminal_tab_with_only_a_shell(self):
        unit = "ptyxis-spawn-1.scope"
        title, text = describe(unit, log(unit, "[systemd-run] /usr/bin/bash"), kernel(unit))
        self.assertEqual(title, "Terminal Tab Stopped")
        self.assertIn("Used up to 30 MB of memory. The computer ran out of memory.\nProcess: python3.\nCommand:", text)

    def test_own_limit_and_limit_of_the_group(self):
        unit = "run-p1-i2.service"
        entries = log(unit, "[systemd-run] /usr/bin/python3 -u /x/fill.py 100 5")
        self.assertEqual(describe(unit, entries, kernel(unit, group=unit))[0], "fill.py Stopped")
        self.assertIn("It reached its own memory limit.", describe(unit, entries, kernel(unit, group=unit))[1])
        self.assertIn("limit of its group (work.slice).", describe(unit, entries, kernel(unit, group="work.slice"))[1])

    def test_only_the_last_run_of_a_name_counts(self):
        unit = "job.service"
        title, text = describe(unit, log(unit, "/opt/new") + log(unit, "/opt/old", 2**33), [])
        self.assertEqual((title, text), ("new Stopped", "Command: /opt/new"))

    def test_other_programs_in_the_kernel_log_do_not_count(self):
        self.assertNotIn("Process", describe("a.service", log("a.service", "/opt/a"), kernel("b.service"))[1])

    def test_description_that_is_not_a_command(self):
        unit = "app-gnome-unknown-12.scope"
        title, text = describe(unit, log(unit, "Application launched by gnome-shell"), kernel(unit, "unknown"))
        self.assertEqual(title, "unknown Stopped")
        self.assertNotIn("Command", text)

    def test_secrets_and_special_characters(self):
        text = describe("a.service", log("a.service", "/opt/a --api-key=abc123 --token xyz <b> & c"), [])[1]
        self.assertEqual(text, "Command: /opt/a --api-key=*** --token *** &lt;b&gt; &amp; c")

    def test_unknown_unit_keeps_working(self):
        self.assertEqual(describe("a.service", [], []), ("a Stopped", ""))


unittest.main()
