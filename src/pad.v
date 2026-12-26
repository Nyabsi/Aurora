// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// Authors:
//	Nyabsi <nyabsi@sovellus.cc>

module pad (
	input enable,  // sensor on (registers 0x20, 0x21)
	input select,  // E on pin A (registers 0x2B, 0x2C)
	input one,
	input other,
	output out
);
	// which of the two is E depends on the pad
	assign out = enable & (select & one | ~select & other);
endmodule
