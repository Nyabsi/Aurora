#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # for python3 -I

import design
import netlist
import source

CHANNELS = 32
ENTRIES = 16
INPUTS = 4
MODULES = ('e_hold', 'e_gate', 'pad')
SHORT = (10, 40)  # switches a wire may pass, cells to try
LONG = (18, 200)  # for a channel SHORT could not do

LICENCE = [
    '# This Source Code Form is subject to the terms of the Mozilla Public',
    '# License, v. 2.0. If a copy of the MPL was not distributed with this',
    '# file, You can obtain one at https://mozilla.org/MPL/2.0/.',
    '#',
    '# Authors:',
    '#\tNyabsi <nyabsi@sovellus.cc>',
]
MADE = (
    '# Made by scripts/lists.py from %s for channels %s, '
    'in the order their wires were laid.'
)
ABOUT = [
    '#',
    '# The cells that change, each with its module. '
    'An input is a name (it keeps its wire),',
    '# name:column.row.number (it now comes from that cell) or - (not used). '
    'A cell whose table',
    '# is 0000 was not in use.',
    '',
]
COLUMNS = ('# cell', 'module', 'input 0', 'input 1', 'input 2', 'input 3')
CHANNEL = '\n# FPGA channel %d: pads %s (A) and %s (B)'
PULSE = '\n# the pulse that puts sensors to sleep ends low\n'
NOT_IN_USE = '0000'


def read_balls(path):
    """The FPGA ball of each sensor line, from LINES.txt."""
    balls = {}
    with open(path) as file:
        for line in file:
            if line.strip() and not line.startswith('#'):
                words = line.split()
                balls[words[0]] = words[1]

    return balls


def heading(asc, channels):
    """The lines a list starts with."""
    listed = ','.join(str(ch) for ch in channels)
    columns = source.LINE % (*COLUMNS, 'table before')
    made = MADE % (os.path.basename(asc), listed)
    return LICENCE + ['', made] + ABOUT + [columns]


class Layout:
    def __init__(self, asc, package, lines):
        """Read the design and find its sensor logic."""
        self.net = netlist.Net(asc, package)
        self.info, by = self.net.channels()
        self.asleep = netlist.asleep_cells(self.net, by)
        self.balls = read_balls(lines)
        self.placed = design.Design(asc)
        self.modules = {}
        for name in MODULES:
            path = os.path.join(HERE, '..', 'src', name + '.v')
            self.modules[name] = source.Module(path)

        self.tiles = self.placed.logic_tiles()
        self.taken = set()
        self.blocks = {}  # by channel, in the order laid

    def free_near(self, cells, limit):
        """Cells not in use, those nearest the middle of `cells` first, no
        more than `limit` of them."""
        cx = sum(cell[0] for cell in cells) / len(cells)
        cy = sum(cell[1] for cell in cells) / len(cells)
        near = []
        for x, y in self.tiles:
            for n in range(design.CELLS):
                near.append((abs(x - cx) + abs(y - cy), (x, y, n)))

        near.sort()
        free = []
        for _, cell in near:
            if cell in self.taken or not self.placed.unused(cell):
                continue

            free.append(cell)
            if len(free) >= limit:
                break

        return free

    def feed(self, cell, users):
        """Wire the cell's output to the inputs that will read it. True if
        every wire could be laid."""
        for user, k in users:
            if not self.placed.connect(user, k, cell):
                return False

        return True

    def take(self, cell, wanted, order):
        """Wire the cell's inputs, in this order of pins. True if every wire
        could be laid."""
        for name, k in zip(wanted, order):
            if not self.placed.connect(cell, k, wanted[name]):
                return False

        return True

    def reaches(self, cell, users):
        """True if the cell's output can reach its users at all. Cheaper to
        find out before its inputs are tried."""
        self.placed.begin()
        self.placed.set_table(cell, [1] * ENTRIES)
        reached = self.feed(cell, users)
        self.placed.undo()
        return reached

    def try_order(self, cell, module, wanted, users, order):
        """Give the cell the module with its inputs on these pins. Returns
        the names on its pins and the notes that take it back, or None."""
        pins = [None] * INPUTS
        for name, k in zip(wanted, order):
            pins[k] = name

        self.placed.begin()
        self.placed.set_table(cell, self.modules[module].table(pins))
        if self.take(cell, wanted, order) and self.feed(cell, users):
            return pins, self.placed.keep()

        self.placed.undo()
        return None

    def try_cell(self, cell, module, wanted, users):
        """Give the cell the module, trying every order of its pins. Returns as
        try_order() does."""
        if not self.reaches(cell, users):
            return None

        for order in itertools.permutations(range(INPUTS), len(wanted)):
            got = self.try_order(cell, module, wanted, users, order)
            if got:
                return got

        return None

    def place(self, module, wanted, users, limit):
        """Put the module in a free cell near its wires. Returns the cell,
        its inputs as the list names them and the notes, or None."""
        around = [user for user, _ in users] + list(wanted.values())
        for cell in self.free_near(around, limit):
            got = self.try_cell(cell, module, wanted, users)
            if not got:
                continue

            pins, notes = got
            self.taken.add(cell)
            inputs = []
            for pin in pins:
                if pin:
                    origin = source.dotted(wanted[pin])
                    inputs.append('%s:%s' % (pin, origin))
                else:
                    inputs.append(None)

            return cell, inputs, notes

        return None

    def signals(self, ch, a, b):
        """The cells a channel's pulse, its level, its resting level and its
        asleep come from."""
        src = self.net.src
        pulse = src[a['drive']][a['drive_hi']]
        level = src[a['level']][a['level_hi']]
        resting = src[a['level']][a['level_lo']]
        asleep = self.asleep[a['enabled']]
        assert pulse == src[b['drive']][b['drive_lo']], ch
        assert level == src[b['level']][b['level_lo']], ch
        assert resting == src[b['level']][b['level_hi']], ch
        return pulse, level, resting, asleep

    def pad_line(self, ch, pad, kind, e_is, side, new):
        """A pad cell's line, the input that is E when the select is on this
        side now coming from the new cell."""
        cell = pad[kind]
        names = [None] * INPUTS
        names[pad[kind + '_en']] = 'enable'
        names[pad[kind + '_sel']] = 'select'
        names[pad[kind + '_hi']] = 'one'
        names[pad[kind + '_lo']] = 'other'
        was = self.net.table(cell)
        assert self.modules['pad'].table(names) == was, (ch, kind)
        names[pad[kind + side]] = '%s:%s' % (e_is, source.dotted(new))
        return source.line(cell, 'pad', names, source.hexed(was))

    def channel(self, ch, limit):
        """Place a channel's two cells and wire them. Returns its lines for
        the list, or None if no place was found."""
        ball_a = self.balls['A%d' % (ch + 1)]
        ball_b = self.balls['B%d' % (ch + 1)]
        a, b = self.info[ball_a], self.info[ball_b]
        pulse, level, resting, asleep = self.signals(ch, a, b)

        wanted = {'pulse': pulse, 'asleep': asleep, 'resting': resting}
        users = [(a['drive'], a['drive_hi']), (b['drive'], b['drive_lo'])]
        hold = self.place('e_hold', wanted, users, limit)
        if not hold:
            print('channel %2d: no place found' % ch, flush=True)
            return None

        wanted = {'pulse': pulse, 'level': level}
        users = [(a['level'], a['level_hi']), (b['level'], b['level_lo'])]
        gate = self.place('e_gate', wanted, users, limit)
        if not gate:
            print('channel %2d: no place found' % ch, flush=True)
            self.placed.undo(hold[2])
            self.taken.discard(hold[0])
            return None

        cells = (source.dotted(hold[0]), source.dotted(gate[0]))
        print('channel %2d: cells %s and %s' % (ch, *cells), flush=True)

        lines = [CHANNEL % (ch, ball_a, ball_b)]
        lines.append(source.line(hold[0], 'e_hold', hold[1], NOT_IN_USE))
        lines.append(source.line(gate[0], 'e_gate', gate[1], NOT_IN_USE))
        for pad, e_is, side in ((a, 'one', '_hi'), (b, 'other', '_lo')):
            for kind, new in (('drive', hold[0]), ('level', gate[0])):
                lines.append(self.pad_line(ch, pad, kind, e_is, side, new))

        return lines

    def write(self, path, head):
        """Write the list as far as it is done."""
        lines = list(head)
        for block in self.blocks.values():
            lines += block

        with open(path, 'w') as file:
            file.write('\n'.join(lines) + '\n')

    def run(self, channels, effort, path, head):
        """Do these channels, writing the list after each. Returns those no
        place was found for."""
        reach, limit = effort
        failed = []
        for ch in channels:
            self.placed.reach = reach
            block = self.channel(ch, limit)
            if block:
                self.blocks[ch] = block
            else:
                failed.append(ch)

            self.write(path, head)

        return failed


def main(asc, package, lines, out, channels=None):
    """Make the list for these channels of the design."""
    if channels is None:
        want = list(range(CHANNELS))
    else:
        want = [int(ch) for ch in channels.split(',')]

    layout = Layout(asc, package, lines)
    head = heading(asc, want)
    failed = layout.run(want, SHORT, out, head)
    failed = layout.run(failed, LONG, out, head)
    done = len(layout.blocks)
    print('channels done: %d of %d; failed: %s' % (done, len(want), failed))
    with open(out, 'a') as file:
        file.write(PULSE + netlist.sleep_pulse(layout.net) + '\n')


if __name__ == '__main__':
    if not 5 <= len(sys.argv) <= 6:
        sys.exit('usage: lists.py DESIGN.asc PACKAGE LINES.txt OUT [CHANNELS]')

    main(*sys.argv[1:])
