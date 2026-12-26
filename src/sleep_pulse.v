// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// Authors:
//	Nyabsi <nyabsi@sovellus.cc>

module sleep_pulse (
	input idle,    // no pulse under way
	input edges,   // before steps 2, 7 and 8 of the pulse's ten
	input start,   // a pulse begins
	output high
);
	// ends low; Tundra's goes high again
	assign high = start & (edges | idle);
endmodule
