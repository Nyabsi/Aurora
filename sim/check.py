# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fpga import EVERY
from fpga import Fpga
from fpga import MS
from fpga import SENSORS
from fpga import TARGET
from fpga import US

LOOKOUTS = [int(v, 16) for v in TARGET['lookouts']]

ORDER_AHEAD = 150 * US
AFTER_FLASH = 200  # us, for the flash's reports


def since(record, time):
    """A report without its time's two words, then the time since `time`."""
    at = record[1] << 16 | record[4]
    return record[0], record[2], record[3], (at - time) & 0xFFFFFF


class Trial:
    def __init__(self, library):
        self.fpga = Fpga(library)
        self.steps = []

    def start(self):
        """Set the design up, with tracking switched off and on once."""
        f = self.fpga
        f.set_up()
        f.changes_forget()  # the sensors had no power until here
        f.run(24 * MS)
        self.restart_tracking()
        count, changes_hash = f.changes()
        self.steps.append(
            dict(
                name='set-up, tracking off and on',
                pins=f'{count} {changes_hash:x}',
                asleep=f.asleep(),
                ordered=0,
            )
        )

    def restart_tracking(self):
        f = self.fpga
        f.tracking(False)
        f.run(2 * MS)
        f.tracking(True)
        f.run(24 * MS)

    def step(self, name, ordered, order=None, flash=80, length=12, wait=0):
        """Order sensors asleep and flash them `flash` us later for `length` us.
        `ordered` is what must then be asleep, None for no check."""
        f = self.fpga
        f.run(wait)
        f.records()
        time, at = f.time()
        when = at + ORDER_AHEAD
        if order is not None:
            f.sleep(time + ORDER_AHEAD, order)

        f.light(when + int(flash * US), int(length * US))
        f.until(when + int((flash + length + AFTER_FLASH) * US))
        records = [since(record, time) for record in f.records()]
        self.steps.append(
            dict(
                name=name,
                asleep=f.asleep(),
                ordered=ordered,
                records=records,
            )
        )


def scenario(library):
    """Put a design through its paces and give what it did, step by step."""
    t = Trial(library)
    t.start()
    t.step('all awake', 0)
    t.step('some asleep', 0xFFFF0001, 0xFFFF0001)
    t.step('still asleep', 0xFFFF0001)
    t.step('still asleep after 3 ms', 0xFFFF0001, wait=3 * MS)
    t.step('woken, a flash 70 us later', 0, 0, flash=70)
    t.step('awake', 0)
    for k in range(6):
        awake = LOOKOUTS[k % 3]
        t.step(f'only {awake:08x} awake', ~awake & EVERY, ~awake & EVERY)

    t.step('all asleep', EVERY, EVERY)
    t.step('woken by the FPGA itself', 0, wait=6 * MS)
    t.step('a long flash', 0, length=400)
    t.step('all asleep again', EVERY, EVERY)
    t.restart_tracking()
    t.step('tracking off and on while asleep', None)
    t.step('asleep after that', EVERY, EVERY)
    t.step('woken after that', 0, 0)
    t.step('awake after that', 0)
    return t.steps


def faults(stock, aurora, sleeps):
    """What is wrong with one step of Aurora against the same step of stock."""
    wrong = []
    if stock.get('pins') != aurora.get('pins'):
        wrong.append(
            f"sensor lines differ ({stock['pins']} / {aurora['pins']})"
        )

    if stock.get('records') != aurora.get('records'):
        counts = f"{len(stock['records'])} / {len(aurora['records'])}"
        wrong.append(f'reports differ ({counts})')

    if not sleeps or aurora['ordered'] is None:
        return wrong

    if (aurora['asleep'] ^ aurora['ordered']) & SENSORS:
        asleep = f"asleep {aurora['asleep']:08x}"
        wrong.append(f"{asleep}, ordered {aurora['ordered']:08x}")

    return wrong


def report(step, wrong):
    """Print one step's verdict."""
    line = step['name']
    if wrong:
        line += ': ' + '; '.join(wrong)

    reports = ''
    if 'records' in step:
        reports = f"({len(step['records'])} reports)"

    print('FAIL' if wrong else 'PASS', line, reports)


def main(stock_so, aurora_so, *flags):
    sleeps = '--no-sleep' not in flags
    jobs = []
    for library in (stock_so, aurora_so):
        command = [sys.executable, '-I', __file__, '--run', library]
        jobs.append(subprocess.Popen(command, stdout=subprocess.PIPE))

    stock = json.loads(jobs[0].communicate()[0])
    patched = json.loads(jobs[1].communicate()[0])
    failed = 0
    for a, b in zip(stock, patched):
        wrong = faults(a, b, sleeps)
        failed += bool(wrong)
        report(b, wrong)

    sys.exit(f'{failed} failed' if failed else 0)


if __name__ == '__main__':
    if sys.argv[1] == '--run':
        print(json.dumps(scenario(sys.argv[2])))
    else:
        main(*sys.argv[1:])
