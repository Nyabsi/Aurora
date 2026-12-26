// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// Authors:
//	Nyabsi <nyabsi@sovellus.cc>

module e_hold (
	input pulse,    // a pulse is driving E
	input asleep,   // sensor is to sleep
	input resting,  // D's level
	output drive
);
	assign drive = pulse | asleep & resting;
endmodule
