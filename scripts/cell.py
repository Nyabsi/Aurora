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
import source

ENTRIES = 16
INPUTS = 4
NOT_USED = '-'


def covers(cube):
    """The table entries an AND is true for. The AND is what each input must
    be, None for an input it leaves out."""
    entries = set()
    for entry in range(ENTRIES):
        fits = True
        for k, value in enumerate(cube):
            if value is not None and entry >> k & 1 != value:
                fits = False

        if fits:
            entries.add(entry)

    return entries


def best(cubes, left):
    """The AND that is true for most of the entries left, of such the one
    with the fewest inputs."""
    found = None
    most = (-1, -1)
    for cube in cubes:
        score = (len(covers(cube) & left), cube.count(None))
        if score > most:
            found, most = cube, score

    return found


def term(cube, names):
    """An AND as Verilog."""
    parts = []
    for k, value in enumerate(cube):
        if value is None:
            continue

        if value:
            parts.append(names[k])
        else:
            parts.append('~' + names[k])

    return ' & '.join(parts)


def written(table, names):
    """The table as ANDs joined by ORs, each AND as short as it can be."""
    on = {entry for entry in range(ENTRIES) if table[entry]}
    if not on:
        return '0'

    if len(on) == ENTRIES:
        return '1'

    cubes = []
    for cube in itertools.product((None, 0, 1), repeat=INPUTS):
        if covers(cube) <= on:
            cubes.append(cube)

    terms = []
    left = set(on)
    while left:
        cube = best(cubes, left)
        left -= covers(cube)
        terms.append(term(cube, names))

    return ' | '.join(terms)


def main(path, *where):
    """Print the cell at `where` as a module and as a line of a list."""
    where = tuple(int(n) for n in where)
    placed = design.Design(path)
    table = placed.table(where)
    names = []
    for k in range(INPUTS):
        if design.matters(table, k):
            names.append(f'in{k}')
        else:
            names.append(NOT_USED)

    print('module name (')
    for k, name in enumerate(names):
        if name == NOT_USED:
            continue

        origin = placed.source(where, k)
        if origin:
            note = 'from cell ' + source.dotted(origin)
        else:
            note = 'not from a cell'

        print(f'\tinput {name}, // {note}')

    print('\toutput out\n);')
    print(f'\tassign out = {written(table, names)};\nendmodule\n')
    print('# its line')
    print(*where, 'name', *names, source.hexed(table))


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit('usage: cell.py stock.asc COLUMN ROW NUMBER')

    main(*sys.argv[1:])
