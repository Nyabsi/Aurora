#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import netlist
from simulator import Simulator

CHANNELS = 32

WATCH_STEP = 4  # clocks
WATCH_IDLE = 4000
WATCH_CHANNEL = 60000
TRACKING_OFF = 2000


def watch(sim, pads, clocks):
    """How often each pad was seen driven low and driven high, for the pads
    that were driven at all."""
    seen = {ball: [0, 0] for ball in pads}
    for _ in range(clocks // WATCH_STEP):
        sim.run(WATCH_STEP)
        for ball, pin in pads.items():
            if pin >= 0 and sim.driven(pin):
                seen[ball][sim.level(pin)] += 1

    driven = {}
    for ball, counts in seen.items():
        if counts[0] or counts[1]:
            driven[ball] = tuple(counts)

    return driven


def partners(by):
    """For each pad, the other pad of its enable register."""
    pair = {}
    for pads in by.values():
        for pad in pads:
            pair[pad] = [other for other in pads if other != pad][0]

    return pair


def find(sim, pads, pair):
    """Switch each channel on alone and give the balls of its two lines."""
    lines = {}
    for ch in range(CHANNELS):
        sim.enable(1 << ch)
        sim.tracking(False)  # off and on sets the sensor up anew
        sim.run(TRACKING_OFF)
        sim.tracking(True)
        seen = watch(sim, pads, WATCH_CHANNEL)
        if len(seen) != 1:
            found = (ch, len(seen), sorted(seen))
            sys.exit('channel %d: %d pads driven, not one: %s' % found)

        b = next(iter(seen))
        lines['B%d' % (ch + 1)] = b
        lines['A%d' % (ch + 1)] = pair[b]
        print('channel %2d: A %s, B %s' % (ch, pair[b], b), flush=True)

    return lines


def save(path, lines):
    with open(path, 'w') as f:
        f.write(
            '# the FPGA balls of sensor lines A1-A32 and B1-B32, '
            'found by running the design (sim/lines.py)\n'
        )
        for port in 'AB':
            for k in range(1, CHANNELS + 1):
                f.write('%s%d %s\n' % (port, k, lines['%s%d' % (port, k)]))


def main():
    if len(sys.argv) != 6:
        sys.exit('usage: lines.py SIM.so DESIGN.asc PACKAGE PINS.json OUT.txt')

    library, asc, package, pins, out = sys.argv[1:]
    with open(pins) as f:
        sim = Simulator(library, json.load(f))

    assert min([sim.reset_pin, sim.sync, sim.ready] + sim.bus) >= 0
    sim.idle()
    sim.reset()
    print(
        'registers 0 and 1 read over SPI: %04x %04x '
        '(6588 5a22 in design 2.26)' % tuple(sim.read(0, 2))
    )

    n = netlist.Net(asc, package)
    info, by = n.channels()
    pads = {ball: sim.pin(ball) for ball in info}
    known = sum(1 for pin in pads.values() if pin >= 0)
    print(
        'sensor pads: %d, of them with a ball the simulator knows: %d'
        % (len(pads), known)
    )

    sim.configure(0, 0)
    print('no channel on: pads driven', watch(sim, pads, WATCH_IDLE))
    lines = find(sim, pads, partners(by))
    if len(set(lines.values())) != 2 * CHANNELS:
        sys.exit('a pad was found for two lines')

    save(out, lines)


if __name__ == '__main__':
    main()
