# Unattended: recovery and the logbook

Nobody watches the box day to day; it gets a checkup every 2 to 4 weeks. So
it repairs itself where it can and writes down what happened.

## Who repairs what

| Fault | Repair |
|---|---|
| a service crashes or hangs | `caretaker` restarts it after 3 failed checks, 30 s apart |
| 3 restarts didn't help | it reboots the box, if nothing plays and the slot has boot tries left |
| still failing, no tries left | the box stays up; a restart every hour; "Needs attention" on the screen and `/status` |
| the caretaker ends | init starts it again (`/etc/inittab`) |
| a task stuck in the kernel, a lockup | the kernel panics after 60-120 s and restarts the box |
| the whole system hangs | the hardware watchdog |
| a bad update, a slot that doesn't boot | the other slot, then recovery (`ab-update-spec.md`) |

U-Boot takes one try from a slot at every boot. `audioone-mark-good` gives
them back once the audio system works, and after a caretaker reboot only once
the service it was for works too (`/data/rauc/pending`). So a lasting fault
costs that slot's tries and then the box stays up on it. The next power-on
starts the other slot; if the fault is there too, its tries go the same way,
and the power-on after that ends in recovery, as for any two dead slots.

Not worth a reboot: Spotify's program, avahi, sshd. A player that says it
plays while the output stands still counts as hung.

## The logbook: /data/log/caretaker, 50 MB at most

- `events.jsonl`: boots and their cause, restarts, reboots, tracks that were
  not bit-perfect, starts slower than 3 s, kernel errors, unusual values.
- `totals.json`: running totals and highest values since the last checkup,
  updated in place.
- `incidents/`: processes, kernel stacks, memory and the last log lines when
  something went wrong, and the kernel's last words before a crash. These
  survive a restart in RAM (`ramoops`), not a power cut.

It is written on events, else once an hour, which also dates a power cut.
Songs are named only if they had a fault. No keys, no phone or login data.

A stuck kernel task is noticed after 20 s and the log saved before the panic;
best effort, as the SD card may be what is stuck.

## Checkup

`tools/checkup.sh` prints the report, copies the logbook to
`~/AudioOne-checkups/` and starts new totals (`--keep`: only look).

While working on the box: `caretaker hold 60` (minutes) stops the repairs.

## Testing it

`sudo caretaker selftest` kills, then freezes each service and waits for it
to come back; `sudo caretaker selftest panic` crashes the kernel, after which
the report must say "kernel crash" and have its last words.
`selftest reboot` breaks a service until the next reboot, `selftest lasting`
one until `selftest lasting-end`: the box must reboot once and be well, or
reboot while the slot has tries and then stay up asking for attention.
