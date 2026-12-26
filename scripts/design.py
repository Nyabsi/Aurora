# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import heapq
import re

import icestorm

TABLE = [4, 14, 15, 5, 6, 16, 17, 7, 3, 13, 12, 2, 1, 11, 10, 0]
TABLE_AT = 36  # column of a cell's 20 bits
TABLE_ROW = 10  # of them in each row
ENTRIES = 16
INPUTS = 4
CELLS = 8  # in a logic tile
ROWS = 16  # of a tile
WIRING = ('buffer', 'routing')
TILE = r'\.(?:logic|io|ramb|ramt)_tile (\d+) (\d+)'
LOGIC_TILE = r'\.logic_tile (\d+) (\d+)'
CELL_OUT = r'lutff_(\d)/out'
SWITCH_BIT = r'(!?)B(\d+)\[(\d+)\]'
NOT_WIRES = ('lutff_', 'glb', 'ram/', 'io_', 'carry')
FAR = 1 << 30

# what undo() takes back
BIT = 'bit'
SIGNAL = 'signal'
PIECE = 'piece'
NEW = 'new'


def unpack(image, path):
    """An image as IceStorm's text, path.bin and path.asc."""
    with open(path + '.bin', 'wb') as file:
        file.write(image)

    icestorm.run('iceunpack', path + '.bin', path + '.asc')


def pack(path):
    """The image of path.asc, left in path.bin."""
    icestorm.run('icepack', path + '.asc', path + '.bin')
    with open(path + '.bin', 'rb') as file:
        return file.read()


def matters(table, k):
    """True if input k changes the output of a cell with this table."""
    return any(table[i] != table[i ^ 1 << k] for i in range(ENTRIES))


def in_wire(cell, k):
    """The piece of wire at a cell's input k."""
    x, y, n = cell
    return x, y, f'lutff_{n}/in_{k}'


def out_wire(cell):
    """The piece of wire at a cell's output."""
    x, y, n = cell
    return x, y, f'lutff_{n}/out'


class Design:
    def __init__(self, path):
        """Read a design from IceStorm's text."""
        with open(path) as file:
            self.text = file.read().split('\n')

        self.ice = icestorm.icebox().iceconfig()
        self.ice.read_file(path)
        self._options = {}
        self.journal = None
        self.reach = 0  # most switches a new wire may pass, 0 for any
        self._nets = {}
        self.signal = {}  # by piece of wire
        self.pieces = []  # by signal
        for group in self.ice.group_segments():
            for piece in group:
                self.signal[piece] = len(self.pieces)

            self.pieces.append(set(group))

    def write(self, path):
        """Write the design as IceStorm's text."""
        out = self.text[:]
        for i, line in enumerate(self.text):
            m = re.match(TILE, line)
            if not m:
                continue

            tile = self.ice.tile(int(m[1]), int(m[2]))
            out[i + 1 : i + 1 + ROWS] = [''.join(row) for row in tile]

        with open(path, 'w') as file:
            file.write('\n'.join(out))

    def logic_tiles(self):
        """The logic tiles as (column, row), in the order of the text."""
        tiles = []
        for line in self.text:
            m = re.match(LOGIC_TILE, line)
            if m:
                tiles.append((int(m[1]), int(m[2])))

        return tiles

    def _bit(self, cell, entry):
        """Where a table entry is: the tile, its row and its column."""
        x, y, n = cell
        bit = TABLE[entry]
        row = 2 * n + bit // TABLE_ROW
        return self.ice.tile(x, y), row, TABLE_AT + bit % TABLE_ROW

    def table(self, cell):
        """The cell's truth table."""
        table = []
        for entry in range(ENTRIES):
            tile, row, col = self._bit(cell, entry)
            table.append(int(tile[row][col]))

        return table

    def unused(self, cell):
        """True if nothing of the cell is in use: no logic, no flip-flop, no
        wire on its inputs or output."""
        x, y, n = cell
        tile = self.ice.tile(x, y)
        for row in (2 * n, 2 * n + 1):
            if tile[row][TABLE_AT : TABLE_AT + TABLE_ROW] != '0' * TABLE_ROW:
                return False

        wires = [f'lutff_{n}/out', f'lutff_{n}/lout', f'lutff_{n}/cout']
        wires += [f'lutff_{n}/in_{k}' for k in range(INPUTS)]
        return not any((x, y, wire) in self.signal for wire in wires)

    def _note(self, *entry):
        """Note a change for undo(), if changes are being noted."""
        if self.journal is not None:
            self.journal.append(entry)

    def _set_bit(self, tile, row, col, value):
        """Set one bit of a tile."""
        self._note(BIT, tile, row, tile[row])
        tile[row] = tile[row][:col] + value + tile[row][col + 1 :]

    def set_table(self, cell, table):
        """Give the cell this truth table."""
        for entry, value in enumerate(table):
            tile, row, col = self._bit(cell, entry)
            self._set_bit(tile, row, col, str(value))

    def driver(self, piece, out=CELL_OUT):
        """The cell whose output a piece of wire carries, or None if it is
        not a cell's."""
        number = self.signal.get(piece)
        if number is None:
            return None

        for x, y, wire in self.pieces[number]:
            m = re.fullmatch(out, wire)
            if m:
                return x, y, int(m[1])

        return None

    def source(self, cell, k):
        """The cell that input k comes from, or None if it is not a cell."""
        return self.driver(in_wire(cell, k))

    def _switches(self, x, y):
        """A tile's switches, by the wire each takes its signal from."""
        if (x, y) in self._options:
            return self._options[x, y]

        found = self._options[x, y] = {}
        for switch in self.ice.tile_db(x, y):
            if switch[1] not in WIRING:
                continue

            if all(self.ice.tile_has_net(x, y, w) for w in switch[2:4]):
                found.setdefault(switch[2], []).append(switch)

        return found

    def _set(self, x, y, pattern, on):
        """Switch a switch on or off, by the bits that make it."""
        tile = self.ice.tile(x, y)
        for bit in pattern:
            off, row, col = re.fullmatch(SWITCH_BIT, bit).groups()
            value = '1' if on and not off else '0'
            self._set_bit(tile, int(row), int(col), value)

    def begin(self):
        """Start noting changes, so that undo() can take them back."""
        self.journal = []

    def keep(self):
        """Stop noting changes and keep them. Returns the notes."""
        notes = self.journal
        self.journal = None
        return notes

    def undo(self, notes=None):
        """Take back the changes noted since begin(), or those of the notes
        given, and stop noting."""
        if notes is None:
            notes = self.journal

        for entry in reversed(notes):
            self._take_back(entry)

        self.journal = None

    def _take_back(self, entry):
        """Take back one noted change."""
        if entry[0] == BIT:
            _, tile, row, was = entry
            tile[row] = was
        elif entry[0] == SIGNAL:
            _, piece, was = entry
            if was is None:
                self.signal.pop(piece, None)
            else:
                self.signal[piece] = was
        elif entry[0] == PIECE:
            _, number, piece, there = entry
            if there:
                self.pieces[number].add(piece)
            else:
                self.pieces[number].discard(piece)
        elif entry[0] == NEW:
            self.pieces.pop()

    def _beyond(self, to, goal):
        """The pieces of wire a switch leads to, or None if they are not
        free."""
        if to == goal:
            return [goal]

        if to[2].startswith(NOT_WIRES):
            return None

        net = self._nets.get(to)
        if net is None:
            net = self._nets[to] = sorted(self.ice.expand_net(to))

        if any(piece in self.signal for piece in net):
            return None

        return net

    def _search(self, number, goal):
        """Look for the goal from a signal's wires, nearest first. Returns how
        each piece was come to, or None if the goal was not."""
        came = {}
        cost = {}
        queue = []
        for piece in sorted(self.pieces[number]):
            cost[piece] = 0
            queue.append((0, piece))

        while queue:
            so_far, piece = heapq.heappop(queue)
            if piece == goal:
                return came

            if so_far > cost[piece]:
                continue

            x, y, wire = piece
            if wire.startswith('lutff_') and not wire.endswith('/out'):
                continue

            for switch in self._switches(x, y).get(wire, ()):
                reached = self._beyond((x, y, switch[3]), goal)
                if reached is None:
                    continue

                if self.reach and so_far + 1 > self.reach:
                    continue

                for beyond in reached:
                    if so_far + 1 < cost.get(beyond, FAR):
                        cost[beyond] = so_far + 1
                        came[beyond] = (piece, switch)
                        heapq.heappush(queue, (so_far + 1, beyond))

        return None

    def _path(self, number, goal):
        """The shortest way to bring a signal to a cell's input over wires
        nothing uses: the switches to set, last first, or None."""
        came = self._search(number, goal)
        if came is None:
            return None

        steps = []
        piece = goal
        while piece in came:
            before, switch = came[piece]
            steps.append((before[0], before[1], switch))
            piece = before

        return steps

    def _signal_of(self, cell):
        """The signal a cell's output is, made if the cell is put to use by
        this build. None if the cell has no logic."""
        out = out_wire(cell)
        number = self.signal.get(out)
        if number is not None:
            return number

        if not any(self.table(cell)):
            return None

        number = len(self.pieces)
        self.pieces.append({out})
        self.signal[out] = number
        self._note(NEW)
        self._note(SIGNAL, out, None)
        return number

    def _free(self, goal):
        """Take a cell's input off whatever it is wired to."""
        x, y, wire = goal
        now = icestorm.icebox().tileconfig(self.ice.tile(x, y))
        for switch in self.ice.tile_db(x, y):
            if switch[1] not in WIRING or switch[3] != wire:
                continue

            if now.match(switch[0]):
                self._set(x, y, switch[0], False)

        if goal not in self.signal:
            return

        self._note(PIECE, self.signal[goal], goal, True)
        self.pieces[self.signal[goal]].discard(goal)

    def _lay(self, number, goal, steps):
        """Set the switches of a path and give its wires to the signal."""
        for x, y, switch in steps:
            self._set(x, y, switch[0], True)
            to = (x, y, switch[3])
            pieces = [goal] if to == goal else self.ice.expand_net(to)
            for piece in pieces:
                self._note(SIGNAL, piece, self.signal.get(piece))
                self._note(PIECE, number, piece, piece in self.pieces[number])
                self.signal[piece] = number
                self.pieces[number].add(piece)

    def connect(self, cell, k, source):
        """Take cell's input k from the output of the cell `source` instead.
        True if it could be wired."""
        goal = in_wire(cell, k)
        number = self._signal_of(source)
        if number is None:
            return False

        steps = self._path(number, goal)
        if steps is None:
            return False

        self._free(goal)
        self._lay(number, goal, steps)
        return True
