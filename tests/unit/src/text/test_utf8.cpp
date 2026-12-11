/* test_utf8.cpp
Copyright (c) 2026 by the Endless Sky contributors

Endless Sky is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later version.

Endless Sky is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program. If not, see <https://www.gnu.org/licenses/>.
*/

#include "es-test.hpp"

#include "../../../../source/text/Utf8.h"

#include <string_view>



TEST_CASE("Decode UTF-8 inside the caller's byte range", "[text][utf8]")
{
	constexpr std::string_view mixed = "A\xe4\xb8\xad\xf0\x9f\x8c\xa0";
	size_t pos = 0;
	CHECK(Utf8::DecodeCodePoint(mixed, pos) == U'A');
	CHECK(Utf8::DecodeCodePoint(mixed, pos) == U'\u4e2d');
	CHECK(Utf8::DecodeCodePoint(mixed, pos) == U'\U0001f320');
	CHECK(pos == mixed.size());

	// The view ends inside a code point even though its backing string continues.
	const auto clipped = mixed.substr(0, 3);
	pos = 1;
	CHECK(Utf8::DecodeCodePoint(clipped, pos) == static_cast<char32_t>(-1));
	CHECK(pos == 2);
	CHECK(Utf8::DecodeCodePoint(clipped, pos) == static_cast<char32_t>(-1));
	CHECK(pos == clipped.size());
	CHECK(Utf8::DecodeCodePoint(clipped, pos) == 0);
	CHECK(pos == std::string_view::npos);
}
