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
sys.path.insert(0, HERE)  # for python3 -I

import design
import fw

NOT_SAFE = 'IceStorm does not give the design back unchanged: not safe to go on'


def main(stock, out):
    """Unpack the stock .fw and see that IceStorm packs it back the same."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    image = fw.read(stock)
    design.unpack(image, out)
    if design.pack(out) != image:
        sys.exit(NOT_SAFE)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage: unpack.py STOCK.fw OUT')

    main(*sys.argv[1:])
