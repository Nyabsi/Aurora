# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import collections
import itertools
import re

import design
import source

ENTRIES = 16
INPUTS = 4
CHANNELS = 32
IO_TILE = r'\.io_tile (\d+) (\d+)'
CELL_OUT = r'lutff_(\d)/l?out'
STEPS = 3  # from an asleep flip-flop to its channel's cells

# cells by their logic, as canon() gives it
PAD = 0x88A0
ASLEEP = (0x00AC, 0x000B)
PULSE = 0xAACC
ROLE = {0x000A: 'idle', 0x07B8: 'edges', 0x0AAA: 'start'}
ROLES = ['edges', 'idle', 'start']

TWO_SETS = 'two sets of cells look like the asleep flip-flops'


def moved(entry, order):
    """A table entry's number with input k taken as input order[k]."""
    to = 0
    for k in range(INPUTS):
        to |= (entry >> k & 1) << order[k]

    return to


def canon(table):
    """A table as a number that is the same whatever the order of the
    inputs: the least over every order."""
    best = None
    for order in itertools.permutations(range(INPUTS)):
        value = 0
        for entry in range(ENTRIES):
            value |= table[moved(entry, order)] << entry

        if best is None or value < best:
            best = value

    return best


class Net:
    def __init__(self, path, package):
        """Read a design and find where each cell's inputs come from."""
        self.placed = design.Design(path)
        self.pin = {}
        for pin, x, y, n in self.placed.ice.pinloc_db(package):
            self.pin[x, y, n] = pin

        self.cells = []
        for x, y in self.placed.logic_tiles():
            for n in range(design.CELLS):
                if any(self.table((x, y, n))):
                    self.cells.append((x, y, n))

        self.src = {}
        for cell in self.cells:
            self.src[cell] = [self._source(cell, k) for k in range(INPUTS)]

        self.users = collections.defaultdict(set)
        for cell, sources in self.src.items():
            for origin in sources:
                if origin:
                    self.users[origin].add(cell)

    def _source(self, cell, k):
        """The cell an input comes from, over wires or straight from the
        cell before it in the tile."""
        return self.placed.driver(design.in_wire(cell, k), CELL_OUT)

    def table(self, cell):
        """The cell's truth table."""
        return self.placed.table(cell)

    def driver(self, piece):
        """The cell whose output a piece of wire carries."""
        return self.placed.driver(piece)

    def matters(self, cell, k):
        """True if input k changes the cell's output."""
        return design.matters(self.table(cell), k)

    def needs_high(self, cell, k):
        """True if the cell's output is low whenever input k is."""
        table = self.table(cell)
        for entry in range(ENTRIES):
            if table[entry] and not entry >> k & 1:
                return False

        return True

    def _pad(self, x, y, n):
        """A pad's two cells, or None if they are not of the sensor pads'
        kind."""
        level = self.driver((x, y, 'io_%d/D_OUT_0' % n))
        drive = self.driver((x, y, 'io_%d/OUT_ENB' % n))
        if not level or not drive:
            return None

        if canon(self.table(level)) != PAD:
            return None

        if canon(self.table(drive)) != PAD:
            return None

        return {'io': (x, y, n), 'drive': drive, 'level': level}

    def pads(self):
        """Every pad whose level and output-enable both come straight from
        cells of the sensor pads' kind, by its ball."""
        found = {}
        for line in self.placed.text:
            m = re.match(IO_TILE, line)
            if not m:
                continue

            x, y = int(m[1]), int(m[2])
            for n in (0, 1):
                pad = self._pad(x, y, n)
                if pad:
                    ball = self.pin.get((x, y, n), '%d.%d.%d' % (x, y, n))
                    found[ball] = pad

        return found

    def _passes(self, cell, j, k, value, enables):
        """True if input j changes the output while input k is at this
        value and these inputs are high."""
        table = self.table(cell)
        for entry in range(ENTRIES):
            if (entry >> k & 1) != value:
                continue

            if not all(entry >> e & 1 for e in enables):
                continue

            if table[entry] != table[entry ^ 1 << j]:
                return True

        return False

    def _selects(self, cell, k, used, enables):
        """True if input k is the select: with it low the output ignores one
        of the two others, with it high the other one."""
        others = [j for j in used if j != k and j not in enables]
        if len(others) != 2:
            return False

        one, other = others
        low = (
            self._passes(cell, one, k, 0, enables),
            self._passes(cell, other, k, 0, enables),
        )
        high = (
            self._passes(cell, one, k, 1, enables),
            self._passes(cell, other, k, 1, enables),
        )
        return {low, high} == {(True, False), (False, True)}

    def roles(self, cell):
        """A pad cell's inputs: those that enable it, those that select, and
        the others."""
        used = []
        for k in range(INPUTS):
            if self.src[cell][k] is not None or self.matters(cell, k):
                used.append(k)

        enables = [k for k in used if self.needs_high(cell, k)]
        selects = []
        for k in used:
            if k not in enables and self._selects(cell, k, used, enables):
                selects.append(k)

        rest = [k for k in used if k not in enables and k not in selects]
        return enables, selects, rest

    def _passed(self, cell, sel, rest, value):
        """Which other input the cell passes with its select at this value."""
        passed = [j for j in rest if self._passes(cell, j, sel, value, ())]
        return passed[0]

    def _sensor_pad(self, pad):
        """A pad with what the inputs of its two cells are, or None if it is
        not a sensor's."""
        drive, level = pad['drive'], pad['level']
        d_en, d_sel, d_rest = self.roles(drive)
        l_en, l_sel, l_rest = self.roles(level)
        if [len(d_en), len(d_sel), len(l_en), len(l_sel)] != [1, 1, 1, 1]:
            return None

        d_en, d_sel, l_en, l_sel = d_en[0], d_sel[0], l_en[0], l_sel[0]
        enabled = self.src[drive][d_en]
        e_on_a = self.src[drive][d_sel]
        if enabled != self.src[level][l_en]:
            return None

        if e_on_a != self.src[level][l_sel]:
            return None

        pad['enabled'] = enabled
        pad['e_on_a'] = e_on_a
        pad['drive_en'] = d_en
        pad['drive_sel'] = d_sel
        pad['level_en'] = l_en
        pad['level_sel'] = l_sel
        pad['drive_hi'] = self._passed(drive, d_sel, d_rest, 1)
        pad['drive_lo'] = self._passed(drive, d_sel, d_rest, 0)
        pad['level_hi'] = self._passed(level, l_sel, l_rest, 1)
        pad['level_lo'] = self._passed(level, l_sel, l_rest, 0)
        return pad

    def channels(self):
        """Each pad's cells and inputs by its ball, None if not a sensor's, and
        the balls of each channel."""
        info = {}
        for ball, pad in self.pads().items():
            info[ball] = self._sensor_pad(pad)

        by = collections.defaultdict(list)
        for ball, pad in info.items():
            if pad:
                by[pad['enabled']].append(ball)

        return info, by


def shared_sources(net):
    """How many cells take inputs from each pair of cells."""
    pairs = collections.Counter()
    for cell in net.cells:
        sources = sorted({origin for origin in net.src[cell] if origin})
        for pair in itertools.combinations(sources, 2):
            pairs[pair] += 1

    return pairs


def enabled_near(net, by, cell):
    """The channels' enabled cells that feed a cell this one leads to, the
    nearest such cells only."""
    seen = {cell}
    front = {cell}
    hits = set()
    for _ in range(STEPS):
        reached = set()
        for at in front:
            for user in net.users[at]:
                if user in seen:
                    continue

                seen.add(user)
                reached.add(user)
                hits |= {origin for origin in net.src[user] if origin in by}

        if hits:
            break

        front = reached

    return hits


def asleep_set(net, by, pair):
    """The cells sharing this pair of sources, by the channel each is near.
    None if they are not asleep flip-flops."""
    one, other = pair
    cells = []
    for cell in net.cells:
        if one in net.src[cell] and other in net.src[cell]:
            cells.append(cell)

    for cell in cells:
        if canon(net.table(cell)) not in ASLEEP:
            return None

    link = {}
    for cell in cells:
        near = enabled_near(net, by, cell)
        if len(near) == 1:
            link[near.pop()] = cell

    return link


def asleep_cells(net, by):
    """Each channel's asleep flip-flop, by the channel's enabled."""
    found = None
    for pair, count in shared_sources(net).items():
        if count != len(by):
            continue

        link = asleep_set(net, by, pair)
        if link is None or len(link) != len(by):
            continue

        assert found is None, TWO_SETS
        found = link

    return found


def input_roles(net, cell):
    """What each input of the sleep pulse's cell is, None where it is not
    known."""
    roles = []
    for origin in net.src[cell]:
        if origin:
            roles.append(ROLE.get(canon(net.table(origin))))
        else:
            roles.append(None)

    return roles


def sleep_pulse_cell(net):
    """The cell that shapes the pulse that puts sensors to sleep, and what
    its inputs are."""
    found = []
    for cell in net.cells:
        if canon(net.table(cell)) != PULSE:
            continue

        if len(net.users[cell]) != CHANNELS:
            continue

        if sum(1 for origin in net.src[cell] if origin) != 3:
            continue

        roles = input_roles(net, cell)
        if sorted(role for role in roles if role) == ROLES:
            found.append((cell, roles))

    assert len(found) == 1, found
    return found[0]


def sleep_pulse(net):
    """The patch line for the cell that shapes the sleep pulse."""
    cell, roles = sleep_pulse_cell(net)
    table = source.hexed(net.table(cell))
    return source.line(cell, 'sleep_pulse', roles, table)
