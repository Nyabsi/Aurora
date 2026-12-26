# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import struct
import time
import zlib

MAGIC = 0xC0DEA1DE
TAG = b'BRLS'  # ends the zipped image, before the version
FPGA = 3  # the target
ROOM = 0x14000  # the most the tracker loads
ABOUT = 56  # bytes after the image
CHECKED = 52  # of them under the checksum


def read(path):
    """The image inside, after checking the file is a whole FPGA .fw."""
    with open(path, 'rb') as file:
        data = file.read()

    zipped, about = data[:-ABOUT], data[-ABOUT:]
    magic, target, size, crc = struct.unpack('<4I', about[:16])
    if magic != MAGIC or size != len(zipped) or crc != zlib.crc32(zipped):
        raise SystemExit(f'{path}: not a whole .fw file')

    if target != FPGA:
        raise SystemExit(f'{path}: not an FPGA design (target {target})')

    return zlib.decompressobj().decompress(zipped)


def write(path, image, version):
    """Write the image as a .fw with our mark and version. Returns its size."""
    zipped = zlib.compress(image, 9) + TAG + struct.pack('<2H', version, 0)
    if len(zipped) > ROOM:
        raise SystemExit(
            f'{len(zipped)} bytes zipped: over the {ROOM} the tracker loads'
        )

    about = struct.pack(
        '<5I20s12sI',
        MAGIC,
        FPGA,
        len(zipped),
        zlib.crc32(zipped),
        1,
        time.strftime('%Y-%m-%d %H:%M:%S').encode(),
        b'aurora',
        0,
    )
    about = about[:CHECKED] + struct.pack('<I', zlib.crc32(about))
    with open(path, 'wb') as file:
        file.write(zipped + about)

    return len(zipped) + ABOUT
