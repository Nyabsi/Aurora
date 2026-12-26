# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#	Nyabsi <nyabsi@sovellus.cc>

# Index Controller, left or right

STOCK   ?= firmwares/indexcontroller_fpga_2_26.fw
VERSION := 2
PACKAGE := bg121
CLOCK   := E10
CHECKS  := index-right index-left
