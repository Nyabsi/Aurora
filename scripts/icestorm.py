# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#     Nyabsi <nyabsi@sovellus.cc>

import functools
import importlib
import os
import shutil
import subprocess
import sys

MISSING = (
    'IceStorm not found: install it, '
    'or set ICESTORM to the folder its programs are in'
)


@functools.cache
def folder():
    """The folder IceStorm's programs and icebox.py are in."""
    path = os.environ.get('ICESTORM')
    if not path:
        path = os.path.dirname(shutil.which('icepack') or '')

    if not os.path.exists(os.path.join(path, 'icebox.py')):
        sys.exit(MISSING)

    return path


@functools.cache
def icebox():
    """IceStorm's module icebox, loaded from its folder."""
    sys.path.insert(0, folder())
    sys.dont_write_bytecode = True
    return importlib.import_module('icebox')


def run(program, *files):
    """Run one of IceStorm's programs on these files."""
    subprocess.run([os.path.join(folder(), program), *files], check=True)
