# Aurora

Aurora is the FPGA counterpart for [Borealis](https://github.com/Nyabsi/Borealis). 

It fixes a bug in the stock FPGA code on version 2.26 where the light sensors can not go to sleep.

The original files are not provided. You can bring your own if you ever need to build these patches, *I doubt it though*.

## Building

You need Python 3 and [IceStorm](https://github.com/YosysHQ/icestorm).

Put the stock file of your device in `firmwares/`: Tundra's `ice40cm_hdk_20181219v2_26.fw` for `tl448k6d` and `vive_tracker_ver3`, SteamVR's `indexcontroller_fpga_2_26.fw` for `index_controller`.

```sh
make BOARD_TYPE=<board>
```

Allowed board types are `tl448k6d`, `vive_tracker_ver3` and `index_controller`. By default, `make` builds for `tl448k6d`.

You can find the build at `build/aurora.fw` for `tl448k6d` and `build-<board>/aurora.fw` for the other boards.

To install it, refer to [Installing](https://github.com/Nyabsi/Borealis/wiki/Installing).

## Adding a device

For a device whose stock design is 2.26. You also need Yosys and a C++ compiler.

1. Put its stock file in `firmwares/` and describe the board in `board/<board>.mk`, as the other three are.

2. Name its reset, sync, ready and SPI balls in `sim/boards/<board>.json`, as the files there do, and find its sensor lines:

   ```sh
   make BOARD_TYPE=<board> build-<board>/sim-stock.so
   python3 -I sim/lines.py build-<board>/sim-stock.so build-<board>/stock.asc <package> sim/boards/<board>.json sim/sensors-<board>.txt
   ```

3. Make its list of cells:

   ```sh
   python3 -I scripts/lists.py build-<board>/stock.asc <package> sim/sensors-<board>.txt src/cells.<board>
   ```

4. Build it and run it in a simulator next to stock:

   ```sh
   make BOARD_TYPE=<board> check
   ```

## License

This software is licensed under the Mozilla Public License 2.0 (MPL-2.0), see [LICENSE](LICENSE) for more details.

## Disclaimer

Aurora is an independent project and is not affiliated with, endorsed by or sponsored by Valve Corporation, HTC Corporation, Tundra Labs or any other company referenced in this document. It does not include the stock designs. All product names, trademarks and registered trademarks are the property of their respective owners and are used for identification purposes only.
