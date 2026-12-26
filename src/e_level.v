// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// Authors:
//	Nyabsi <nyabsi@sovellus.cc>

module e_level (
	input enable,  // sensor on (registers 0x20, 0x21)
	input pulse,   // a pulse is driving E
	input level,   // the pulse's level
	output high
);
	// low keeps a TS4631 asleep
	assign high = enable & pulse & level;
endmodule
