#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)  # for python3 -I

import design
import fw
import source


def apply(placed, cells):
    """Give the cells their new wires and logic."""
    for cell in cells:
        at = '%s at %d %d %d' % (cell.module.name, *cell.where)
        held = placed.table(cell.where)
        if held != cell.was:
            sys.exit(
                f'{at}: holds {source.hexed(held)}, not what the list says'
            )

        for k, origin in cell.moved.items():
            if not placed.connect(cell.where, k, origin):
                sys.exit(f'{at}: no free wires from {origin} to input {k}')

        placed.set_table(cell.where, cell.table())


def main(stock, out, cells_file, version):
    """Make OUT.fw from the unpacked stock design."""
    after = os.path.splitext(out)[0]
    with open(stock + '.bin', 'rb') as file:
        image = file.read()

    cells = source.read(os.path.join(ROOT, 'src'), cells_file)
    placed = design.Design(stock + '.asc')
    apply(placed, cells)
    placed.write(after + '.asc')
    made = design.pack(after)

    changed = sum(a != b for a, b in zip(image, made))
    moved = sum(len(cell.moved) for cell in cells)
    print(
        f'{len(cells)} cells changed, {moved} wires moved: '
        f'{changed} of {len(made)} bytes differ'
    )

    size = fw.write(out, made, int(version))
    print(f'{out}: version {version}, {size} bytes')


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit('usage: build.py STOCK OUT.fw LIST VERSION')

    main(*sys.argv[1:])
