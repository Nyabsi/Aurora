# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import ctypes
import os

US = 48
MS = 48000

READ = 0x80

R_TIME = 0x08
R_SLEEP = 0x1B
R_ENABLE_HIGH = 0x20
R_ENABLE_LOW = 0x21
R_CONTROL = 0x22
R_SENSORS = 0x23
R_PULSE = 0x24
R_BWD = 0x2A
R_E_ON_A_HIGH = 0x2B
R_E_ON_A_LOW = 0x2C
R_SYNC_PINS_HIGH = 0x30
R_SYNC_PINS_LOW = 0x31
R_SYNC_EDGES = 0x32

TRACKING = 0x100  # in R_CONTROL

# as the firmware sets them for a TS4631
CONTROL_CLEAR = 0x10F
CONTROL_SET = 0x00F
SENSORS_CLEAR = 0xFB08
SENSORS_TS4631 = 0x2800
BWD = 0x499


def words(data):
    """Bytes off the bus as 16-bit words, high byte first."""
    return [data[k] << 8 | data[k + 1] for k in range(0, len(data), 2)]


class Simulator:
    def __init__(self, library, pins):
        """Load a simulator. pins names the balls of "reset", "sync",
        "ready" and "bus" (clock, data out, select, data in)."""
        self.lib = ctypes.CDLL(os.path.abspath(library))
        self.lib.now.restype = ctypes.c_uint64
        self.lib.pin_changes.restype = ctypes.c_uint64
        self.lib.pin_changes_hash.restype = ctypes.c_uint64
        self.lib.run.argtypes = [ctypes.c_uint64]
        self.lib.light.argtypes = [
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_uint64,
        ]
        self.reset_pin = self.pin(pins['reset'])
        self.sync = self.pin(pins['sync'])
        self.ready = self.pin(pins['ready'])
        self.bus = [self.pin(ball) for ball in pins['bus']]

    def pin(self, ball):
        """The simulator's number for a ball, -1 if it knows none."""
        return self.lib.pin(ball.encode())

    def set(self, pin, level):
        self.lib.set(pin, level)

    def level(self, pin):
        return self.lib.level(pin)

    def driven(self, pin):
        return self.lib.driven(pin)

    def run(self, clocks):
        self.lib.run(max(0, int(clocks)))

    @property
    def now(self):
        return self.lib.now()

    def until(self, time):
        self.run(time - self.now)

    def idle(self):
        """Leave the design unselected and out of reset."""
        self.set(self.bus[2], 1)
        self.set(self.reset_pin, 1)

    def reset(self):
        self.run(100)
        self.set(self.reset_pin, 0)
        self.run(200)
        self.set(self.reset_pin, 1)
        self.run(500)

    def transfer(self, data):
        """Send these bytes over SPI and give the bytes that came back."""
        out = bytes(data)
        got = ctypes.create_string_buffer(len(out))
        self.lib.spi(*self.bus, out, got, len(out))
        return got.raw

    def read(self, reg, n=1):
        """n registers from this one on, a word each."""
        answer = self.transfer([reg | READ, 0] + [0xFF] * (2 * n))
        return words(answer[2:])

    def write(self, reg, *values):
        """Write this register and those after it, a word each."""
        data = [reg, 0]
        for value in values:
            data += [value >> 8 & 0xFF, value & 0xFF]

        self.transfer(data)

    def change(self, reg, clear, set_):
        self.write(reg, self.read(reg)[0] & ~clear | set_)

    def enable(self, channels):
        self.write(R_ENABLE_LOW, channels & 0xFFFF)
        self.write(R_ENABLE_HIGH, channels >> 16)

    def tracking(self, on):
        self.change(R_CONTROL, TRACKING, TRACKING if on else 0)

    def configure(self, channels, e_on_a):
        """The registers as the firmware sets them for a TS4631, with these
        channels switched on and E on pin A for those in e_on_a."""
        self.change(R_CONTROL, CONTROL_CLEAR, CONTROL_SET)
        self.change(R_SENSORS, SENSORS_CLEAR, SENSORS_TS4631)
        self.write(R_PULSE, 0)
        self.enable(channels)
        self.write(R_E_ON_A_LOW, e_on_a & 0xFFFF)
        self.write(R_E_ON_A_HIGH, e_on_a >> 16)
        self.write(R_BWD, BWD)
        self.write(R_SYNC_PINS_HIGH, 0)
        self.write(R_SYNC_PINS_LOW, 0)
        self.write(R_SYNC_EDGES, 0)
        self.tracking(True)
