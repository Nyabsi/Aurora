# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#	Nyabsi <nyabsi@sovellus.cc>

# make               build/aurora.fw
# make BOARD_TYPE=x  the same for another board, into build-x/; the board is
#                    board/x.mk and src/cells.x
# make check         run it in a simulator next to stock
# make verilog       stock and Aurora as Verilog, to read
# make cell CELL="11 25 1"
# make clean
# make format
# make check-format

BOARD_TYPE ?= tl448k6d

OUT ?= build$(if $(filter tl448k6d,$(BOARD_TYPE)),,-$(BOARD_TYPE))

include board/$(BOARD_TYPE).mk

ICESTORM     ?=
YOSYS        ?= yosys
BLACK        ?= black
CLANG_FORMAT ?= clang-format

SIM_CELLS ?= $(shell $(YOSYS)-config --datdir)/ice40/cells_sim.v
CXXRTL    ?= $(firstword $(wildcard \
	$(shell $(YOSYS)-config --datdir)/include/backends/cxxrtl/runtime \
	/usr/include/yosys/backends/cxxrtl/runtime))

export ICESTORM

LIST    := src/cells.$(BOARD_TYPE)
SCRIPTS := $(wildcard scripts/*.py)


# ---- Design ----

all: $(OUT)/aurora.fw

$(OUT)/stock.asc: $(STOCK) $(SCRIPTS)
	python3 -I scripts/unpack.py $(STOCK) $(OUT)/stock

$(OUT)/aurora.fw: $(OUT)/stock.asc $(LIST) $(wildcard src/*.v) board/$(BOARD_TYPE).mk
	python3 -I scripts/build.py $(OUT)/stock $@ $(LIST) $(VERSION)

cell: $(OUT)/stock.asc
	@python3 -I scripts/cell.py $< $(CELL)


# ---- Simulation ----

verilog: $(OUT)/stock.v $(OUT)/aurora.v

$(OUT)/aurora.asc: $(OUT)/aurora.fw

$(OUT)/%.v: $(OUT)/%.asc
	$(if $(ICESTORM),$(ICESTORM)/)icebox_vlog -s -l -d $(PACKAGE) $< > $@

$(OUT)/sim-%.so: $(OUT)/%.v sim/convert.py sim/world.cc
	python3 -I sim/convert.py $< $(OUT)/sim-$*.v $(OUT)/sim-$*.h
	$(YOSYS) -q -p "read_verilog -DNO_ICE40_DEFAULT_ASSIGNMENTS $(SIM_CELLS); read_verilog $(OUT)/sim-$*.v; hierarchy -top chip; proc; flatten; opt -full; memory -nomap; opt_clean -purge; write_cxxrtl -O6 $(OUT)/sim-$*.cc"
	$(CXX) -std=c++17 -O1 -fPIC -shared -I$(CXXRTL) -I$(OUT) -DDESIGN='"sim-$*.cc"' -DPINS='"sim-$*.h"' -DCLOCK='"$(CLOCK)"' sim/world.cc -o $@

check: $(OUT)/sim-stock.so $(OUT)/sim-aurora.so
	@set -e; for board in $(CHECKS); do \
		BOARD=$$board python3 -I sim/check.py $^; \
	done

.SECONDARY:


# ---- Housekeeping ----

format:
	$(BLACK) -q -l 80 -S scripts sim
	$(CLANG_FORMAT) -i sim/world.cc

check-format:
	$(BLACK) -q -l 80 -S --check scripts sim
	$(CLANG_FORMAT) --dry-run -Werror sim/world.cc
	@echo "check-format: all fine"

clean:
	rm -rf $(OUT)

.PHONY: all cell verilog check format check-format clean
