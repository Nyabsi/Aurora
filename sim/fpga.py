# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import json
import os

from simulator import MS
from simulator import R_SLEEP
from simulator import R_TIME
from simulator import Simulator
from simulator import US
from simulator import words

CHANNELS = 32
EVERY = 0xFFFFFFFF

RECORD_WORDS = 5
RECORD_MARK = 0x6000
READ_RECORDS = 20  # at a time
READS_MOST = 8

HERE = os.path.dirname(os.path.abspath(__file__))


def board():
    """The board the design is for, from sim/boards by the name in BOARD:
    its balls, the channels with a sensor and those whose E line is pin A."""
    name = os.environ.get('BOARD', 'tundra') + '.json'
    with open(os.path.join(HERE, 'boards', name)) as f:
        return json.load(f)


TARGET = board()
E_ON_A = int(TARGET['e_on_a'], 16)
SENSORS = int(TARGET['sensors'], 16)


def balls(path):
    """The ball of each sensor line, from a file such as sim/sensors.txt."""
    found = {}
    with open(path) as f:
        for line in f:
            if line[0] == '#':
                continue

            name, ball = line.split()
            found[name] = ball

    return found


class Fpga(Simulator):
    def __init__(self, library):
        super().__init__(library, TARGET)
        ball = balls(os.path.join(HERE, TARGET['lines']))
        for n in range(1, CHANNELS + 1):
            a = self.pin(ball[f'A{n}'])
            b = self.pin(ball[f'B{n}'])
            if E_ON_A >> (n - 1) & 1:
                self.lib.sensor(a, b)
            else:
                self.lib.sensor(b, a)

        self.idle()

    def set_up(self):
        """Reset, and the registers as the firmware sets them."""
        self.reset()
        self.configure(EVERY, E_ON_A)

    def time(self):
        """The FPGA's own clock, and when that was."""
        at = self.now
        self.set(self.sync, 1)
        self.run(200)
        self.set(self.sync, 0)
        high, low = self.read(R_TIME, 2)
        return high << 16 | low, at

    def sleep(self, time, asleep):
        """Order these sensors asleep, and the rest awake, at that time."""
        self.write(R_SLEEP, time >> 8 & 0xFFFF, asleep >> 16, asleep & 0xFFFF)

    def light(self, start, clocks, sensors=EVERY):
        """Light on these sensors, each three clocks after the one before."""
        for s in range(CHANNELS):
            if sensors >> s & 1:
                self.lib.light(s, start + 3 * s, start + 3 * s + clocks)

    def records(self):
        """The light the FPGA has to report, five words each."""
        found = []
        for _ in range(READS_MOST):
            if not self.level(self.ready):
                break

            got = words(self.transfer([0xFF] * READ_RECORDS * RECORD_WORDS * 2))
            for k in range(0, len(got), RECORD_WORDS):
                if got[k] & RECORD_MARK == RECORD_MARK:
                    found.append(tuple(got[k : k + RECORD_WORDS]))

            self.run(3 * US)

        return found

    def asleep(self):
        """The sensors that are asleep, a bit each."""
        return sum(self.lib.asleep(s) << s for s in range(CHANNELS))

    def changes_forget(self):
        self.lib.pin_changes_forget()

    def changes(self):
        """How often the sensor lines changed, and a hash of when and how."""
        return self.lib.pin_changes(), self.lib.pin_changes_hash()
