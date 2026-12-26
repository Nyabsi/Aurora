# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import os
import re

MODULE = re.compile(
    r'\s*module\s+(\w+)\s*\(([^)]*)\)\s*;'
    r'\s*assign\s+(\w+)\s*=([^;]+);\s*endmodule\s*'
)
COMMENT = r'//[^\n]*'
PORT = r'\b(input|output)\s+(\w+)'
LOGIC = r'[\w\s&|^~()]+'
LINE = '%-9s %-12s %-18s %-18s %-18s %-18s %s'
ENTRIES = 16  # in a cell's table
INPUTS = 4  # of a cell


class Module:
    def __init__(self, path):
        """Read a module from its .v file."""
        with open(path) as file:
            text = re.sub(COMMENT, '', file.read())

        m = MODULE.fullmatch(text)
        if not m:
            raise SystemExit(f'{path}: not a module of one assign')

        self.name, ports, out, self.logic = m.groups()
        ports = re.findall(PORT, ports)
        self.inputs = [name for way, name in ports if way == 'input']
        outputs = [name for way, name in ports if way == 'output']
        if len(self.inputs) > INPUTS or outputs != [out]:
            raise SystemExit(
                f'{path}: a cell has up to four inputs and one output'
            )

        if not re.fullmatch(LOGIC, self.logic):
            raise SystemExit(
                f'{path}: only & | ^ ~ and brackets in a cell\'s logic'
            )

    def table(self, pins):
        """The cell's truth table, with these inputs on its pins 0 to 3."""
        table = []
        for entry in range(ENTRIES):
            values = {}
            for k, name in enumerate(pins):
                if name:
                    values[name] = entry >> k & 1

            out = eval('(' + self.logic + ')', {'__builtins__': {}}, values)
            table.append(out & 1)

        return table


class Cell:
    def __init__(self, text, modules):
        """Read a cell from its line of the list."""
        words = text.split()
        if len(words) != 9 or words[3] not in modules:
            raise SystemExit(f'{text.strip()}: not a cell')

        self.where = tuple(int(w) for w in words[:3])
        self.module = modules[words[3]]
        self.pins = []
        self.moved = {}
        for k, word in enumerate(words[4:8]):
            name, _, origin = word.partition(':')
            self.pins.append(None if name == '-' else name)
            if origin:
                self.moved[k] = tuple(int(n) for n in origin.split('.'))

        named = sorted(p for p in self.pins if p)
        if named != sorted(self.module.inputs):
            raise SystemExit(
                f'{text.strip()}: not the inputs of {self.module.name}'
            )

        self.was = unhex(words[8])

    def table(self):
        """The table the cell is to hold."""
        return self.module.table(self.pins)


def unhex(text):
    """A table from its four hex digits."""
    return [int(text, 16) >> i & 1 for i in range(ENTRIES)]


def hexed(table):
    """A table as four hex digits."""
    return '%04x' % sum(bit << i for i, bit in enumerate(table))


def dotted(cell):
    """A cell as column.row.number."""
    return '%d.%d.%d' % cell


def line(cell, module, pins, table):
    """A line of a list, its table already in hex."""
    where = '%d %d %d' % cell
    return LINE % (where, module, *[pin or '-' for pin in pins], table)


def read(folder, cells):
    """The cells of a list, with their modules from the folder."""
    modules = {}
    for name in sorted(os.listdir(folder)):
        if name.endswith('.v'):
            module = Module(os.path.join(folder, name))
            modules[module.name] = module

    found = []
    with open(cells) as file:
        for text in file:
            text = text.split('#')[0]
            if text.strip():
                found.append(Cell(text, modules))

    return found
