/* Font.cpp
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

#include "Font.h"

#include "Alignment.h"
#include "../Color.h"
#include "DisplayText.h"
#include "../GameData.h"
#include "../Point.h"
#include "../Preferences.h"
#include "../Screen.h"
#include "TextureAtlas.h"
#include "Truncate.h"
#include "Utf8.h"

#include FT_BITMAP_H
#include FT_OUTLINE_H

#include <algorithm>
#include <cmath>
#include <cstdlib>

using namespace std;

namespace {
	bool showUnderlines = false;
	const float UNDERLINE_OFFSET = 2.f;

	FT_Library ftLibrary = nullptr;

	void InitFreeType()
	{
		if(!ftLibrary)
			FT_Init_FreeType(&ftLibrary);
	}

	/// Shared VAO and VBO for batched glyph rendering.
	GLuint vao = 0;
	GLuint vbo = 0;

	GLint colorI = 0;
	GLint scaleI = 0;
	GLint vertI = 0;
	GLint texCoordI = 0;
}



void Font::Load(const vector<filesystem::path> &fontPaths, int size)
{
	InitFreeType();

	int renderSize = size * renderScale;

	for(const auto &path : fontPaths)
	{
		FT_Face face = nullptr;
		if(FT_New_Face(ftLibrary, path.string().c_str(), 0, &face))
			continue;
		FT_Set_Pixel_Sizes(face, 0, renderSize);
		faces.push_back(face);
	}

	if(faces.empty())
		return;

	// Extract metrics from the primary font.
	FT_Face primary = faces[0];
	height = (primary->size->metrics.height >> 6) / renderScale;
	ascender = primary->size->metrics.ascender / (64.f * renderScale);

	// Measure space width.
	FT_UInt spaceIndex = FT_Get_Char_Index(primary, ' ');
	if(spaceIndex && !FT_Load_Glyph(primary, spaceIndex, FT_LOAD_DEFAULT))
		space = primary->glyph->advance.x / (64.f * renderScale);

	widthEllipses = WidthRawString("...");
	SetUpShader();
}



GlyphCache &Font::GetGlyphMetrics(char32_t codepoint) const
{
	auto [it, inserted] = cache.try_emplace(codepoint);
	GlyphCache &glyph = it->second;
	if(!inserted)
		return glyph;

	// Keep the same hinting and face fallback as rasterization, but do not
	// produce a bitmap. Missing glyphs keep their previous zero advance.
	for(FT_Face face : faces)
	{
		FT_UInt index = FT_Get_Char_Index(face, codepoint);
		if(!index || FT_Load_Glyph(face, index, FT_LOAD_DEFAULT))
			continue;

		FT_GlyphSlot slot = face->glyph;
		glyph.face = face;
		glyph.index = index;
		// Keep fractional logical pixels from the oversampled raster. Rounding
		// each glyph here compresses words and causes cumulative layout error.
		glyph.advance = slot->advance.x / (64.f * renderScale);
		if(slot->format == FT_GLYPH_FORMAT_BITMAP)
			glyph.isWhitespace = !slot->bitmap.width || !slot->bitmap.rows;
		else if(slot->format == FT_GLYPH_FORMAT_OUTLINE)
		{
			// The normal renderer rounds the hinted outline bounds out to
			// whole pixels. Preserve the legacy behavior for empty bitmaps.
			FT_BBox box;
			FT_Outline_Get_CBox(&slot->outline, &box);
			glyph.isWhitespace = (box.xMin >> 6) == ((box.xMax + 63) >> 6)
				|| (box.yMin >> 6) == ((box.yMax + 63) >> 6);
		}
		break;
	}

	return glyph;
}



TextureAtlas *Font::AllocateGlyph(int width, int height, int &x, int &y) const
{
	if(!maxAtlasSize)
		glGetIntegerv(GL_MAX_TEXTURE_SIZE, &maxAtlasSize);
	if(width > maxAtlasSize - 2 || height > maxAtlasSize - 2)
		return nullptr;

	for(auto it = atlasPages.rbegin(); it != atlasPages.rend(); ++it)
		if((*it)->Allocate(width, height, &x, &y))
			return it->get();

	const int pageSize = min(ATLAS_PAGE_SIZE, maxAtlasSize);
	auto page = make_unique<TextureAtlas>(max(pageSize, width + 2), max(pageSize, height + 2));
	if(!page->Allocate(width, height, &x, &y))
		return nullptr;

	atlasPages.push_back(std::move(page));
	return atlasPages.back().get();
}



bool Font::LoadGlyphBitmap(GlyphCache &glyph) const
{
	if(glyph.texture)
		return true;
	if(!glyph.face || glyph.isWhitespace || FT_Load_Glyph(glyph.face, glyph.index, FT_LOAD_RENDER))
		return false;

	FT_GlyphSlot slot = glyph.face->glyph;
	const FT_Bitmap &bitmap = slot->bitmap;
	if(!bitmap.width || !bitmap.rows || !bitmap.buffer)
		return false;

	// The bundled fonts produce tightly packed gray bitmaps. Normalize
	// other bitmap formats or row strides from a plugin font before upload.
	struct ConvertedBitmap {
		FT_Bitmap bitmap{};
		~ConvertedBitmap()
		{
			if(bitmap.buffer)
				FT_Bitmap_Done(ftLibrary, &bitmap);
		}
	} converted;
	const unsigned char *pixels = bitmap.buffer;
	if(bitmap.pixel_mode != FT_PIXEL_MODE_GRAY || bitmap.pitch != static_cast<int>(bitmap.width)
		|| bitmap.num_grays != 256)
	{
		if(FT_Bitmap_Convert(ftLibrary, &bitmap, &converted.bitmap, 1))
			return false;
		if(converted.bitmap.num_grays > 1 && converted.bitmap.num_grays < 256)
			for(size_t i = 0, size = static_cast<size_t>(bitmap.width) * bitmap.rows; i < size; ++i)
				converted.bitmap.buffer[i] = converted.bitmap.buffer[i] * 255 / (converted.bitmap.num_grays - 1);
		pixels = converted.bitmap.buffer;
	}

	int x = 0, y = 0;
	TextureAtlas *page = AllocateGlyph(bitmap.width, bitmap.rows, x, y);
	if(!page)
		return false;

	page->Upload(x, y, bitmap.width, bitmap.rows, pixels);
	glyph.texture = page->Texture();
	// bitmap_left and bitmap_top are integer raster pixels, not logical pixels.
	// Retain their fractional bearing so every glyph uses the same baseline.
	glyph.bearingX = static_cast<float>(slot->bitmap_left) / renderScale;
	glyph.bearingY = static_cast<float>(slot->bitmap_top) / renderScale;
	glyph.bitmapW = bitmap.width;
	glyph.bitmapH = bitmap.rows;
	glyph.uvRect[0] = static_cast<float>(x) / page->Width();
	glyph.uvRect[1] = static_cast<float>(y) / page->Height();
	glyph.uvRect[2] = static_cast<float>(x + glyph.bitmapW) / page->Width();
	glyph.uvRect[3] = static_cast<float>(y + glyph.bitmapH) / page->Height();
	return true;
}



void Font::SetUpShader()
{
	shader = GameData::Shaders().Get("font");

	if(!vbo)
	{
		vertI = shader->Attrib("vert");
		texCoordI = shader->Attrib("texCoordIn");

		glUseProgram(shader->Object());
		glUniform1i(shader->Uniform("tex"), 0);
		glUseProgram(0);

		if(OpenGL::HasVaoSupport())
		{
			glGenVertexArrays(1, &vao);
			glBindVertexArray(vao);
		}

		glGenBuffers(1, &vbo);
		glBindBuffer(GL_ARRAY_BUFFER, vbo);

		if(OpenGL::HasVaoSupport())
		{
			constexpr auto stride = 4 * sizeof(GLfloat);
			glEnableVertexAttribArray(vertI);
			glVertexAttribPointer(vertI, 2, GL_FLOAT, GL_FALSE, stride, nullptr);
			glEnableVertexAttribArray(texCoordI);
			glVertexAttribPointer(texCoordI, 2, GL_FLOAT, GL_FALSE,
				stride, reinterpret_cast<const GLvoid *>(2 * sizeof(GLfloat)));
		}

		glBindBuffer(GL_ARRAY_BUFFER, 0);
		if(OpenGL::HasVaoSupport())
			glBindVertexArray(0);

		colorI = shader->Uniform("color");
		scaleI = shader->Uniform("scale");
	}

	screenWidth = 0;
	screenHeight = 0;
}



Font::Batch::Batch(const Font &font, const Color &color) noexcept
	: font(font)
{
	copy_n(color.Get(), this->color.size(), this->color.begin());
}



void Font::Batch::Add(string_view text, const Point &point)
{
	AddAliased(text, point.X(), round(point.Y()));
}



void Font::Batch::Add(const DisplayText &text, const Point &point)
{
	AddAliased(text, point.X(), round(point.Y()));
}



void Font::Batch::AddAliased(const DisplayText &text, double x, double y)
{
	float width = -1.f;
	const string truncText = font.TruncateText(text, width);
	const auto &layout = text.GetLayout();
	if(width >= 0)
	{
		if(layout.align == Alignment::CENTER)
			x += trunc((layout.width - width) / 2.f);
		else if(layout.align == Alignment::RIGHT)
			x += layout.width - width;
	}
	AddAliased(truncText, x, y);
}



void Font::Batch::AddAliased(string_view str, double x, double y)
{
	if(!font.shader || font.faces.empty())
		return;

	float textX = static_cast<float>(x - 1.);
	float textY = static_cast<float>(y);
	bool underlineChar = false;
	bool doubleUnderlineChar = false;

	size_t pos = 0;
	while(pos < str.length())
	{
		char32_t c = Utf8::DecodeCodePoint(str, pos);

		if(c == '_')
		{
			if(underlineChar)
				doubleUnderlineChar = true;
			underlineChar = showUnderlines;
			continue;
		}

		if(c == '\r' || c == '\n')
			continue;

		GlyphCache &glyph = font.GetGlyphMetrics(c);
		if(glyph.isWhitespace)
		{
			textX += font.space;
			continue;
		}

		if(font.LoadGlyphBitmap(glyph))
			AppendGlyph(glyph, textX, textY);

		if(underlineChar)
		{
			GlyphCache &usGlyph = font.GetGlyphMetrics('_');
			if(font.LoadGlyphBitmap(usGlyph))
			{
				AppendGlyph(usGlyph, textX, textY);
				if(doubleUnderlineChar)
				{
					AppendGlyph(usGlyph, textX, textY, UNDERLINE_OFFSET);
					doubleUnderlineChar = false;
				}
			}
			underlineChar = false;
		}

		textX += glyph.advance;
	}
}



void Font::Batch::AppendGlyph(const GlyphCache &glyph, float x, float y, float yOffset)
{
	if(texture != glyph.texture)
	{
		Flush();
		texture = glyph.texture;
	}

	const float gx = x + glyph.bearingX;
	const float gy = (y + font.ascender - glyph.bearingY) + yOffset;
	const float gw = static_cast<float>(glyph.bitmapW) / font.renderScale;
	const float gh = static_cast<float>(glyph.bitmapH) / font.renderScale;
	const auto &[u0, v0, u1, v1] = glyph.uvRect;
	vertices.insert(vertices.end(), {
		gx, gy, u0, v0,
		gx, gy + gh, u0, v1,
		gx + gw, gy, u1, v0,
		gx + gw, gy, u1, v0,
		gx, gy + gh, u0, v1,
		gx + gw, gy + gh, u1, v1
	});
}



void Font::Batch::Flush()
{
	if(vertices.empty())
		return;
	font.DrawBatch(texture, color.data(), vertices);
	vertices.clear();
}



void Font::Draw(const DisplayText &text, const Point &point, const Color &color) const
{
	DrawAliased(text, round(point.X()), round(point.Y()), color);
}



void Font::DrawAliased(const DisplayText &text, double x, double y, const Color &color) const
{
	Batch batch(*this, color);
	batch.AddAliased(text, x, y);
	batch.Flush();
}



void Font::Draw(const string &str, const Point &point, const Color &color) const
{
	DrawAliased(str, round(point.X()), round(point.Y()), color);
}



void Font::DrawAliased(const string &str, double x, double y, const Color &color) const
{
	Batch batch(*this, color);
	batch.AddAliased(str, x, y);
	batch.Flush();
}



void Font::DrawBatch(GLuint texture, const GLfloat *color, const vector<GLfloat> &vertices) const
{
	glUseProgram(shader->Object());
	glBindTexture(GL_TEXTURE_2D, texture);
	const bool useVao = OpenGL::HasVaoSupport();
	if(useVao)
		glBindVertexArray(vao);
	glUniform4fv(colorI, 1, color);

	if(Screen::Width() != screenWidth || Screen::Height() != screenHeight)
	{
		screenWidth = Screen::Width();
		screenHeight = Screen::Height();
		scale[0] = 2.f / screenWidth;
		scale[1] = -2.f / screenHeight;
	}
	glUniform2fv(scaleI, 1, scale);

	glBindBuffer(GL_ARRAY_BUFFER, vbo);
	glBufferData(GL_ARRAY_BUFFER, vertices.size() * sizeof(GLfloat), vertices.data(), GL_STREAM_DRAW);
	if(!useVao)
	{
		constexpr auto stride = 4 * sizeof(GLfloat);
		glEnableVertexAttribArray(vertI);
		glVertexAttribPointer(vertI, 2, GL_FLOAT, GL_FALSE, stride, nullptr);
		glEnableVertexAttribArray(texCoordI);
		glVertexAttribPointer(texCoordI, 2, GL_FLOAT, GL_FALSE, stride,
			reinterpret_cast<const GLvoid *>(2 * sizeof(GLfloat)));
	}

	glDrawArrays(GL_TRIANGLES, 0, vertices.size() / 4);

	if(useVao)
		glBindVertexArray(0);
	else
	{
		glDisableVertexAttribArray(vertI);
		glDisableVertexAttribArray(texCoordI);
		glBindBuffer(GL_ARRAY_BUFFER, 0);
	}
	glUseProgram(0);
}



int Font::Width(const string &str, char after) const
{
	return static_cast<int>(ceil(WidthRawString(str, after)));
}



int Font::Width(const char *str, size_t length, char after) const
{
	return static_cast<int>(ceil(WidthRawString(string_view(str, length), after)));
}



int Font::FormattedWidth(const DisplayText &text, char after) const
{
	float width = -1.f;
	const string truncText = TruncateText(text, width);
	return static_cast<int>(ceil(width < 0.f ? WidthRawString(truncText.c_str(), after) : width));
}



int Font::Height() const noexcept
{
	return height;
}



int Font::Space() const noexcept
{
	return static_cast<int>(ceil(space));
}



void Font::ShowUnderlines(bool show) noexcept
{
	showUnderlines = show || Preferences::Has(Preferences::UNDERLINE_SHORTCUTS);
}



float Font::WidthRawString(string_view str, char after) const
{
	float width = 0.f;
	size_t pos = 0;
	// Preserve the old C-string width behavior for embedded NULs.
	const string_view sv = str.substr(0, str.find('\0'));

	while(pos < sv.length())
	{
		char32_t c = Utf8::DecodeCodePoint(sv, pos);
		if(c == '_')
			continue;

		if(c == '\r' || c == '\n')
			continue;

		const GlyphCache &glyph = GetGlyphMetrics(c);
		if(glyph.isWhitespace)
			width += space;
		else
			width += glyph.advance;
	}

	// Add advance for the 'after' character if provided.
	if(after && after != ' ')
	{
		char32_t afterC = static_cast<unsigned char>(after);
		const GlyphCache &afterGlyph = GetGlyphMetrics(afterC);
		if(!afterGlyph.isWhitespace)
			width += afterGlyph.advance;
	}

	return width;
}



string Font::TruncateText(const DisplayText &text, float &width) const
{
	width = -1;
	const auto &layout = text.GetLayout();
	const string &str = text.GetText();
	if(layout.width < 0 || (layout.align == Alignment::LEFT && layout.truncate == Truncate::NONE))
		return str;
	width = layout.width;
	switch(layout.truncate)
	{
		case Truncate::NONE:
			width = WidthRawString(str.c_str());
			return str;
		case Truncate::FRONT:
			return TruncateFront(str, width);
		case Truncate::MIDDLE:
			return TruncateMiddle(str, width);
		case Truncate::BACK:
		default:
			return TruncateBack(str, width);
	}
}



string Font::TruncateBack(const string &str, float &width) const
{
	return TruncateEndsOrMiddle(str, width,
		[](const string &str, const vector<size_t> &offsets, int charCount)
		{
			return str.substr(0, offsets[charCount]) + "...";
		});
}



string Font::TruncateFront(const string &str, float &width) const
{
	return TruncateEndsOrMiddle(str, width,
		[](const string &str, const vector<size_t> &offsets, int charCount)
		{
			return "..." + str.substr(offsets[offsets.size() - 1 - charCount]);
		});
}



string Font::TruncateMiddle(const string &str, float &width) const
{
	return TruncateEndsOrMiddle(str, width,
		[](const string &str, const vector<size_t> &offsets, int charCount)
		{
			int frontCount = (charCount + 1) / 2;
			int backCount = charCount / 2;
			size_t frontEnd = offsets[frontCount];
			size_t backStart = offsets[offsets.size() - 1 - backCount];
			return str.substr(0, frontEnd) + "..." + str.substr(backStart);
		});
}



string Font::TruncateEndsOrMiddle(const string &str, float &width,
	function<string(const string &, const vector<size_t> &, int)> getResultString) const
{
	const float firstWidth = WidthRawString(str.c_str());
	if(firstWidth <= width)
	{
		width = firstWidth;
		return str;
	}

	// Pre-compute UTF-8 character boundary offsets.
	vector<size_t> offsets;
	size_t pos = 0;
	while(pos < str.length())
	{
		offsets.push_back(pos);
		Utf8::DecodeCodePoint(str, pos);
	}
	offsets.push_back(str.length());

	int workingChars = 0;
	float workingWidth = widthEllipses;

	int low = 0, high = offsets.size() - 2;
	while(low <= high)
	{
		int nextChars = (low + high) / 2;
		const float nextWidth = WidthRawString(getResultString(str, offsets, nextChars).c_str());
		if(nextWidth <= width)
		{
			if(nextChars > workingChars)
			{
				workingChars = nextChars;
				workingWidth = nextWidth;
			}
			low = nextChars + (nextChars == low);
		}
		else
			high = nextChars - 1;
	}
	width = workingWidth;
	return getResultString(str, offsets, workingChars);
}