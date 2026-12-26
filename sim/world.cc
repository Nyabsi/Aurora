// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// Authors:
//	Nyabsi <nyabsi@sovellus.cc>

// The FPGA and what is around it, the light sensors and the processor's SPI.
#include DESIGN
#include <cstring>
#include <vector>

#ifndef CLOCK
#define CLOCK "G14" // 48 MHz
#endif

#define WAKE_CLOCKS 2400 // 50 us

#define BEAM_BITS 8192
#define BEAM_BIT_CLOCKS 8
#define BEAM_TAPS 0x1D258
#define BEAM_MASK 0x1FFFF

#define SPI_HALF_TENTHS 24 // half a bit at 10 MHz
#define SPI_SELECT_CLOCKS 12
#define SPI_IDLE_CLOCKS 24

#define HASH_START 1469598103934665603u
#define HASH_PRIME 1099511628211u

static cxxrtl_design::p_chip chip;
#include PINS

#define PINS_COUNT ((int)(sizeof pin_names / sizeof *pin_names))

struct Sensor {
	int e, d;
	bool asleep, was_low;
	bool e_now, d_now;
	uint64_t woke;
};

struct Light {
	uint64_t from, to;
	int sensor;
};

static uint64_t time_now;
static std::vector<Sensor> sensors;
static std::vector<Light> lights;

static uint64_t changes, changes_hash = HASH_START;
static std::vector<uint8_t> before; // 0 not driven, 1 low, 2 high

static cxxrtl::debug_items signals;
static std::vector<std::string> signal_names;

static int pin_find(const char *name)
{
	for (int i = 0; i < PINS_COUNT; i++)
		if (!strcmp(pin_names[i], name))
			return i;

	return -1;
}

static std::vector<bool> beam_wave()
{
	std::vector<bool> wave;
	uint32_t s = 1;
	bool level = false;

	for (int i = 0; i < BEAM_BITS; i++) {
		bool bit = s & 1;

		s = (s << 1 | __builtin_parity(s & BEAM_TAPS)) & BEAM_MASK;
		// a bit starts with a change, a 1 changes again halfway
		level = !level;
		for (int k = 0; k < BEAM_BIT_CLOCKS; k++) {
			if (k == BEAM_BIT_CLOCKS / 2 && bit)
				level = !level;

			wave.push_back(level);
		}
	}

	return wave;
}

static bool beam(uint64_t t)
{
	static const std::vector<bool> wave = beam_wave();

	return wave[t % wave.size()];
}

static bool in_light(int sensor)
{
	for (const Light &l : lights)
		if (l.sensor == sensor && time_now >= l.from && time_now < l.to)
			return true;

	return false;
}

static void sensor_step(Sensor &s, bool lit)
{
	bool low = pin_driven(s.e) && !pin_level(s.e);
	bool high = pin_driven(s.e) && pin_level(s.e);

	// asleep from when E is driven low until it is driven high
	if (low && !s.was_low)
		s.asleep = true;

	if (high && s.asleep) {
		s.asleep = false;
		s.woke = time_now;
	}

	s.was_low = low;

	// asleep it keeps E low; awake, E is low while it sees light
	lit = lit && !s.asleep && (!s.woke || time_now - s.woke >= WAKE_CLOCKS);
	bool e = pin_driven(s.e) ? pin_level(s.e) : !s.asleep && !lit;
	bool d = pin_driven(s.d) ? pin_level(s.d) : lit && beam(time_now);

	if (e != s.e_now) {
		s.e_now = e;
		pin_set(s.e, e);
	}

	if (d != s.d_now) {
		s.d_now = d;
		pin_set(s.d, d);
	}
}

static void hash_add(uint64_t v)
{
	changes_hash = (changes_hash ^ v) * HASH_PRIME;
}

static void line_note(size_t line, int pin)
{
	uint8_t v = pin_driven(pin) ? 1 + pin_level(pin) : 0;

	if (v == before[line])
		return;

	before[line] = v;
	changes++;
	hash_add(time_now);
	hash_add(line);
	hash_add(v);
}

static void clock_once()
{
	static const int clock = pin_find(CLOCK);

	pin_set(clock, false);
	chip.step();
	pin_set(clock, true);
	chip.step();
	time_now++;

	before.resize(sensors.size() * 2, 0);
	for (size_t i = 0; i < sensors.size(); i++) {
		Sensor &s = sensors[i];

		sensor_step(s, in_light((int)i));
		line_note(2 * i, s.e);
		line_note(2 * i + 1, s.d);
	}
}

static void clocks(uint64_t n)
{
	while (n--)
		clock_once();
}

static void spi_half()
{
	static int tenths;

	tenths += SPI_HALF_TENTHS;
	clocks(tenths / 10);
	tenths %= 10;
}

static uint8_t spi_byte(int clock, int out, int in, uint8_t send)
{
	uint8_t got = 0;

	for (int b = 7; b >= 0; b--) {
		pin_set(out, send >> b & 1);
		pin_set(clock, true);
		spi_half();
		got = got << 1 | pin_level(in);
		pin_set(clock, false);
		spi_half();
	}

	return got;
}

static void signals_list()
{
	if (!signal_names.empty())
		return;

	chip.debug_info(&signals, nullptr, "");
	for (auto &it : signals.table)
		if (it.second[0].width == 1)
			signal_names.push_back(it.first);
}

extern "C" {
int pin(const char *name)
{
	return pin_find(name);
}

void set(int pin, int v)
{
	pin_set(pin, v);
}

int level(int pin)
{
	return pin_level(pin);
}

int driven(int pin)
{
	return pin_driven(pin);
}

uint64_t now()
{
	return time_now;
}

void run(uint64_t n)
{
	clocks(n);
}

void sensor(int e, int d)
{
	Sensor s = {};

	s.e = e;
	s.d = d;
	sensors.push_back(s);
}

int asleep(int i)
{
	return sensors[i].asleep;
}

void light(int sensor, uint64_t from, uint64_t to)
{
	Light l = {};

	l.from = from;
	l.to = to;
	l.sensor = sensor;
	lights.push_back(l);
}

void pin_changes_forget()
{
	changes = 0;
	changes_hash = HASH_START;
}

uint64_t pin_changes()
{
	return changes;
}

uint64_t pin_changes_hash()
{
	return changes_hash;
}

const char *signal_name(int i)
{
	signals_list();
	return i < (int)signal_names.size() ? signal_names[i].c_str() : "";
}

int signal_value(int i)
{
	signals_list();
	return signals.table.at(signal_names[i])[0].curr[0] & 1;
}

void spi(int clock, int out, int select, int in, const uint8_t *send,
         uint8_t *got, int n)
{
	pin_set(select, false);
	clocks(SPI_SELECT_CLOCKS);
	for (int k = 0; k < n; k++)
		got[k] = spi_byte(clock, out, in, send[k]);

	clocks(SPI_SELECT_CLOCKS);
	pin_set(select, true);
	clocks(SPI_IDLE_CLOCKS);
}
}
