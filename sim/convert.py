# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import collections
import re
import sys

TWO_WAY = re.compile(r"assign (pin_\w+) = (\w+|\S+) \? (\w+|\S+) : 1'bz;")
HEAD = re.compile(r'module chip \((.*?)\);', re.S)
BLOCK = re.compile(r'\) ram40_(\d+)_(\d+) \(')
UNWIRED = re.compile(r"[{}\s,]|1'b0")
ADDRESSES = ('RADDR', 'WADDR')

Pin = collections.namedtuple('Pin', 'name takes level driven')


def split_two_way(src):
    """Give what a two-way pin drives, and whether it drives, outputs of
    their own. Returns the text and those pins' names."""
    found = TWO_WAY.findall(src)
    for pin, drive, level in found:
        src = src.replace(
            f"assign {pin} = {drive} ? {level} : 1'bz;",
            f'assign {pin}_oe = {drive};\nassign {pin}_o = {level};',
        )

    return src, {pin for pin, _, _ in found}


def declare(src, two_way):
    """Rewrite the chip's ports for the split pins. Returns the text and each
    pin's name, direction and outputs."""
    head = HEAD.search(src)
    ports = []
    pins = []
    for port in head[1].split(','):
        way, pin = port.split()
        if pin in two_way:
            ports += [f'input {pin}', f'output {pin}_o', f'output {pin}_oe']
            pins.append(Pin(pin, True, f'{pin}_o', f'{pin}_oe'))
            continue

        ports.append(f'{way} {pin}')
        level = pin if way == 'output' else ''
        pins.append(Pin(pin, way == 'input', level, ''))

    src = src.replace(head[0], 'module chip (' + ', '.join(ports) + ');')
    return src, pins


def address(src, block, port):
    """Where in the text a memory block's address lines are named."""
    start = src.index(f') ram40_{block[0]}_{block[1]} (')
    found = re.compile(r'\.%s\((\{.*?\})\)' % port, re.S).search(src, start)
    return found.span(1)


def unwired(src, block, port):
    start, end = address(src, block, port)
    return not UNWIRED.sub('', src[start:end])


def row(block):
    return block[1]


def wired_above(src, blocks, block, port):
    """The nearest block above this one in its column that has addresses."""
    above = []
    for other in blocks:
        if other[0] != block[0] or other[1] <= block[1]:
            continue

        if not unwired(src, other, port):
            above.append(other)

    return min(above, key=row) if above else None


def share_addresses(src):
    """A memory block whose addresses IceStorm leaves out shares those of
    the block above it in its column: name them for it too."""
    blocks = sorted((int(x), int(y)) for x, y in BLOCK.findall(src))
    for port in ADDRESSES:
        for block in sorted(blocks, key=row, reverse=True):
            if not unwired(src, block, port):
                continue

            source = wired_above(src, blocks, block, port)
            if source is None:
                continue

            start, end = address(src, source, port)
            value = src[start:end]
            start, end = address(src, block, port)
            src = src[:start] + value + src[end:]

    return src


def member(name):
    """A signal's name as the simulator's C++ has it."""
    return 'p_' + name.replace('_', '__')


def getter(f, what, pins, otherwise):
    """Write the C++ that reads one output of each pin that has it."""
    f.write(f'static bool pin_{what}(int pin)\n{{\n\tswitch (pin) {{\n')
    for i, pin in enumerate(pins):
        signal = getattr(pin, what)
        if signal:
            f.write(f'\tcase {i}: return chip.{member(signal)}.get<bool>();\n')

    f.write('\t}\n\treturn %s;\n}\n' % otherwise)


def write_pins(path, pins):
    """Write the C++ that names the pins, sets them and reads them."""
    names = ', '.join('"%s"' % pin.name[4:] for pin in pins)
    with open(path, 'w') as f:
        f.write('static const char *const pin_names[] = { %s };\n' % names)
        f.write('static void pin_set(int pin, bool v)\n{\n\tswitch (pin) {\n')
        for i, pin in enumerate(pins):
            if pin.takes:
                setter = f'chip.{member(pin.name)}.set<bool>(v)'
                f.write(f'\tcase {i}: {setter}; break;\n')

        f.write('\t}\n}\n')
        getter(f, 'level', pins, 'false')
        getter(f, 'driven', pins, 'true')


def main(verilog, out, header):
    with open(verilog) as f:
        src = f.read()

    src, two_way = split_two_way(src)
    src, pins = declare(src, two_way)
    src = share_addresses(src)
    with open(out, 'w') as f:
        f.write(src)

    write_pins(header, pins)


if __name__ == '__main__':
    main(*sys.argv[1:4])
