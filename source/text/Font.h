/* Font.h
Copyright (c) 2014-2020 by Michael Zahniser

Endless Sky is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later version.

Endless Sky is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program. If not, see <https://www.gnu.org/licenses/>.
*/

#pragma once

#include "../shader/Shader.h"
#include "../opengl.h"
#include "GlyphCache.h"
#include "TextureAtlas.h"

#include <ft2build.h>
#include FT_FREETYPE_H

#include <array>
#include <filesystem>
#include <functional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

class Color;
class DisplayText;
class Point;



// Class for drawing text in OpenGL. Supports FreeType font rendering with
// font stack fallback for CJK characters.
class Font {
public:
	// A batch for one font and color on the current render target. Runs keep
	// their layout positions (including fractional x offsets) and order; a texture page change submits the
	// preceding glyphs before the next page is used.
	class Batch {
	public:
		Batch(const Font &font, const Color &color) noexcept;
		Batch(const Batch &) = delete;
		Batch &operator=(const Batch &) = delete;

		void Add(std::string_view text, const Point &point);
		void Add(const DisplayText &text, const Point &point);
		void Flush();

	private:
		void AddAliased(std::string_view text, double x, double y);
		void AddAliased(const DisplayText &text, double x, double y);
		void AppendGlyph(const GlyphCache &glyph, float x, float y, float yOffset = 0.f);

		const Font &font;
		std::array<GLfloat, 4> color;
		std::vector<GLfloat> vertices;
		GLuint texture = 0;

		friend class Font;
	};

	Font() noexcept = default;

	void Load(const std::vector<std::filesystem::path> &fontPaths, int size);

	// Draw a text string, subject to the given layout and truncation strategy.
	void Draw(const DisplayText &text, const Point &point, const Color &color) const;
	void DrawAliased(const DisplayText &text, double x, double y, const Color &color) const;
	// Draw the given text string, e.g. post-formatting (or without regard to formatting).
	void Draw(const std::string &str, const Point &point, const Color &color) const;
	void DrawAliased(const std::string &str, double x, double y, const Color &color) const;

	// Determine the string's width, without considering formatting.
	int Width(const std::string &str, char after = ' ') const;
	// Determine the width of a substring.
	int Width(const char *str, size_t length, char after = ' ') const;
	// Get the width of the text while accounting for the desired layout and truncation strategy.
	int FormattedWidth(const DisplayText &text, char after = ' ') const;

	int Height() const noexcept;

	int Space() const noexcept;

	static void ShowUnderlines(bool show) noexcept;


private:
	GlyphCache &GetGlyphMetrics(char32_t codepoint) const;
	bool LoadGlyphBitmap(GlyphCache &glyph) const;
	TextureAtlas *AllocateGlyph(int width, int height, int &x, int &y) const;
	void DrawBatch(GLuint texture, const GLfloat *color, const std::vector<GLfloat> &vertices) const;
	void SetUpShader();

	// Exact logical advance for wrapping, formatting and truncation. Public
	// integer width queries round up the *whole* run, not individual glyphs.
	float WidthRawString(std::string_view str, char after = ' ') const;

	std::string TruncateText(const DisplayText &text, float &width) const;
	std::string TruncateBack(const std::string &str, float &width) const;
	std::string TruncateFront(const std::string &str, float &width) const;
	std::string TruncateMiddle(const std::string &str, float &width) const;

	std::string TruncateEndsOrMiddle(const std::string &str, float &width,
		std::function<std::string(const std::string &, const std::vector<size_t> &, int)> getResultString) const;

private:
	const Shader *shader = nullptr;

	std::vector<FT_Face> faces;
	mutable std::vector<std::unique_ptr<TextureAtlas>> atlasPages;
	mutable GLint maxAtlasSize = 0;
	mutable std::unordered_map<char32_t, GlyphCache> cache;

	int height = 0;
	float ascender = 0.f;
	float space = 0.f;
	int renderScale = 2;
	mutable int screenWidth = 0;
	mutable int screenHeight = 0;
	mutable GLfloat scale[2]{0.f, 0.f};

	float widthEllipses = 0.f;

	static constexpr int ATLAS_PAGE_SIZE = 1024;

	friend class WrappedText;
};