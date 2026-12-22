#!/usr/bin/env bash
# Shows with the real systemd-oomd that the protection works. Two small programs share a group that may only use 300 MB, so the rest
# of the computer has enough memory all the time. The bigger one stands for the desktop. Needs: systemd-oomd, python3, some free swap.
here=$(cd "$(dirname "$0")" && pwd); name=oomprotecttest; unit="${XDG_RUNTIME_DIR:?}/systemd/user/$name.slice"
systemctl is-active -q systemd-oomd || { echo "systemd-oomd is not running"; exit 1; }
end() { systemctl --user stop $name-desktop $name-program $name.slice 2>/dev/null; rm -f "${unit:?}"; systemctl --user daemon-reload; }
trap end EXIT
mkdir -p "$(dirname "$unit")"
cat > "$unit" <<U
[Slice]
MemoryHigh=300M
MemorySwapMax=1G
ManagedOOMMemoryPressure=kill
ManagedOOMMemoryPressureLimit=5%
ManagedOOMMemoryPressureDurationSec=2s
U
systemctl --user daemon-reload

round() {       # protection of the "desktop"; prints what systemd-oomd ended
    local since part gone=""
    since=$(date '+%Y-%m-%d %H:%M:%S')
    for part in "desktop 400 $1" "program 200 none"; do
        # shellcheck disable=SC2086
        set -- $part
        systemd-run --user --quiet --collect --unit="$name-$1" --slice=$name.slice -p "ManagedOOMPreference=$3" -p RuntimeMaxSec=25 python3 "$here/fill.py" "$2" 25
    done
    for _ in $(seq 40); do
        sleep .5
        for part in desktop program; do systemctl --user is-active -q $name-$part || gone="$gone$part "; done
        [ -z "$gone" ] || break
    done
    systemctl --user stop $name-desktop $name-program 2>/dev/null
    journalctl --user --since "$since" --no-pager -o cat 2>/dev/null | grep -E "$name-.*oom-kill" | grep -oE "desktop|program" | sort -u | tr '\n' ' '
}
failed=0
first=$(round none);  echo "without protection, ended: ${first:-nothing}"
sleep 3
second=$(round omit); echo "with protection, ended:    ${second:-nothing}"
case $first in desktop*) echo "PASS the unprotected desktop is ended" ;; *) echo "FAIL the test did not reproduce the problem"; failed=1 ;; esac
if [ "$second" = "program " ]; then echo "PASS the protected desktop stays, the other program is ended"; else echo "FAIL"; failed=1; fi
exit $failed
