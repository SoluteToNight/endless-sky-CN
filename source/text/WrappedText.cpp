/* WrappedText.cpp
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

#include "WrappedText.h"

#include "DisplayText.h"
#include "Font.h"
#include "Utf8.h"

#include <cstring>

using namespace std;

namespace {
	bool IsCJK(char32_t c)
	{
		return (c >= 0x2E80 && c <= 0x9FFF) ||   // CJK Radicals, Kangxi Radicals, CJK Unified Ideographs
			   (c >= 0xAC00 && c <= 0xD7A3) ||   // Hangul Syllables
			   (c >= 0xF900 && c <= 0xFAFF) ||   // CJK Compatibility Ideographs
			   (c >= 0xFF00 && c <= 0xFFEF);      // Halfwidth and Fullwidth Forms
	}
}



WrappedText::WrappedText(const Font &font)
{
	SetFont(font);
}



void WrappedText::SetAlignment(Alignment align)
{
	alignment = align;
}



// Set the truncate mode.
void WrappedText::SetTruncate(Truncate trunc)
{
	truncate = trunc;
}



// Set the wrap width. This does not include any margins.
int WrappedText::WrapWidth() const
{
	return wrapWidth;
}



void WrappedText::SetWrapWidth(int width)
{
	wrapWidth = width;
}



// Set the font to use. This will also set sensible defaults for the tab
// width, line height, and paragraph break. You must specify the wrap width
// and the alignment separately.
void WrappedText::SetFont(const Font &font)
{
	this->font = &font;

	space = font.Space();
	SetTabWidth(4 * space);
	SetLineHeight(font.Height() * 120 / 100);
	SetParagraphBreak(font.Height() * 40 / 100);
}



// Set the width in pixels of a single '\t' character.
int WrappedText::TabWidth() const
{
	return tabWidth;
}



void WrappedText::SetTabWidth(int width)
{
	tabWidth = width;
}



// Set the height in pixels of one line of text within a paragraph.
int WrappedText::LineHeight() const
{
	return lineHeight;
}



void WrappedText::SetLineHeight(int height)
{
	lineHeight = height;
}



// Set the extra spacing in pixels to be added in between paragraphs.
int WrappedText::ParagraphBreak() const
{
	return paragraphBreak;
}



void WrappedText::SetParagraphBreak(int height)
{
	paragraphBreak = height;
}



void WrappedText::Wrap(const string &str)
{
	original = str;
	Rewrap();
}



void WrappedText::Wrap(const char *str)
{
	original.assign(str, strlen(str));
	Rewrap();
}



void WrappedText::Rewrap()
{
	// Copy the original text into a string that will be worked on to determine
	// the spacing for the chosen text alignment.
	text = original;
	// Clear any previous word-wrapping data. It becomes invalid as soon as the
	// underlying text buffer changes.
	words.clear();
	Wrap();
}



/// Get the height of the wrapped text.
/// With trailingBreak, include a paragraph break after the text.
int WrappedText::Height(bool trailingBreak) const
{
	if(!height)
		return 0;
	return height + trailingBreak * paragraphBreak;
}



// Return the width of the longest line of the wrapped text.
int WrappedText::LongestLineWidth() const
{
	return longestLineWidth;
}



// Draw the text.
void WrappedText::Draw(const Point &topLeft, const Color &color) const
{
	if(words.empty())
		return;
	
	scrollY.Step();

	if(truncate == Truncate::NONE)
	{
		double maxY = visibleHeight + topLeft.Y() - font->Height();
		for(const Word &w : words)
		{
			Point pos = w.Pos() + topLeft;
			if(visibleHeight != -1)
			{
				pos.Y() -= scrollY.AnimatedValue();
				if(pos.Y() < topLeft.Y() || pos.Y() > maxY)
					continue;
			}
			font->Draw(text.substr(w.Index(), w.Length()), pos, color);
		}
	}

	else
	{
		// Currently, we only apply truncation to a line if it contains a single word.
		int h = words[0].y - 1;
		for(size_t i = 0; i < words.size(); ++i)
		{
			const Word &w = words[i];
			if(h == w.y && (i != words.size() - 1 && w.y == words[i + 1].y))
				font->Draw(string(text.c_str() + w.Index(), w.Length()), w.Pos() + topLeft, color);
			else
				font->Draw({string(text.c_str() + w.Index(), w.Length()), {wrapWidth, truncate}}, w.Pos() + topLeft, color);
			h = w.y;
		}
	}
}



void WrappedText::SetVisibleHeight(int height)
{
	if(height > Height() || height < 0)
		visibleHeight = -1;
	else if(height < font->Height())
		visibleHeight = font->Height();
	else
		visibleHeight = height;
}



int WrappedText::VisibleHeight() const
{
	return visibleHeight == -1 ? Height() : visibleHeight;
}



void WrappedText::SetScroll(int offsetY)
{
	if(offsetY < 0)
		scrollY = 0;
	else if(offsetY > height - visibleHeight)
		scrollY = height - visibleHeight;
	else
		scrollY = offsetY;
}



size_t WrappedText::Word::Index() const
{
	return index;
}



size_t WrappedText::Word::Length() const
{
	return length;
}



Point WrappedText::Word::Pos() const
{
	return Point(x, y);
}



void WrappedText::Wrap()
{
	height = 0;
	longestLineWidth = 0;

	if(text.empty() || !font)
		return;

	// Do this as a finite state machine with UTF-8 support.
	Word word;
	bool traversingWord = false;
	bool currentLineHasWords = false;

	// Keep track of how wide the current line is. This is just so we know how
	// much extra space must be allotted by the alignment code.
	int lineWidth = 0;
	// This is the index in the "words" vector of the first word on this line.
	size_t lineBegin = 0;

	size_t pos = 0;
	while(pos < text.length())
	{
		size_t charStart = pos;
		char32_t c = Utf8::DecodeCodePoint(text, pos);
		bool breakableCJK = IsCJK(c);

		// Whitespace signals a word end - mark it and wrap the text if needed.
		if(c <= ' ' && traversingWord)
		{
			traversingWord = false;
			// Break the string at this point, and measure the word's width.
			text[charStart] = '\0';
			word.length = charStart - word.index;
			const int width = font->Width(text.c_str() + word.index, word.length, '\0');
			if(word.x + width > wrapWidth)
			{
				// If adding this word would overflow the length of the line,
				// this word will be the first on the next line.
				word.y += lineHeight;
				word.x = 0;

				// Adjust the spacing of words in the now-complete line.
				AdjustLine(lineBegin, lineWidth, false);
			}
			// Store this word, then advance the x position to the end of it.
			words.push_back(word);
			word.x += width;
			// Keep track of how wide this line is now that this word is added.
			lineWidth = word.x;
		}

		// If that whitespace was a newline, we must handle that, too.
		if(c == '\n')
		{
			// The next word will begin on a new line.
			word.y += lineHeight + paragraphBreak;
			word.x = 0;

			// Adjust the word spacings on the now-completed line.
			AdjustLine(lineBegin, lineWidth, true);
			currentLineHasWords = false;
		}
		// Otherwise, whitespace just adds to the x position.
		else if(c <= ' ')
			word.x += Space(c);
		// CJK characters can break before them.
		else if(breakableCJK)
		{
			// If we're in a word, end it at this CJK character.
			if(traversingWord)
			{
				traversingWord = false;
				word.length = charStart - word.index;
				const int width = font->Width(text.c_str() + word.index, word.length, '\0');
				if(word.x + width > wrapWidth)
				{
					word.y += lineHeight;
					word.x = 0;
					AdjustLine(lineBegin, lineWidth, false);
				}
				words.push_back(word);
				word.x += width;
				lineWidth = word.x;
			}

			// Measure the CJK character itself.
			size_t cjkStart = charStart;
			const int cjkWidth = font->Width(text.c_str() + cjkStart, pos - cjkStart, '\0');
			if(word.x + cjkWidth > wrapWidth && word.x > 0)
			{
				word.y += lineHeight;
				word.x = 0;
				AdjustLine(lineBegin, lineWidth, false);
			}

			// Store the CJK character as its own word.
			Word cjkWord;
			cjkWord.index = cjkStart;
			cjkWord.length = pos - cjkStart;
			cjkWord.x = word.x;
			cjkWord.y = word.y;
			words.push_back(cjkWord);
			word.x += cjkWidth;
			lineWidth = word.x;
			currentLineHasWords = true;
		}
		// If we've reached the start of a new word, remember where it begins.
		else if(!traversingWord)
		{
			traversingWord = true;
			currentLineHasWords = true;
			word.index = charStart;
		}
	}

	// Handle the final word.
	if(traversingWord)
	{
		word.length = text.length() - word.index;
		const int width = font->Width(text.c_str() + word.index, word.length, '\0');
		if(word.x + width > wrapWidth)
		{
			// If adding this word would overflow the length of the line,
			// this final word will be the first (and only) on the next line.
			word.y += lineHeight;
			word.x = 0;

			// Adjust the spacing of words in the now-complete line.
			AdjustLine(lineBegin, lineWidth, false);
		}
		// Store this word, then advance the x position to the end of it.
		words.push_back(word);
		word.x += width;
		// Keep track of how wide this line is now that this word is added.
		lineWidth = word.x;
	}

	// Ensure the very last line is aligned if it hasn't been yet.
	if(lineBegin < words.size())
	{
		AdjustLine(lineBegin, lineWidth, true);
	}

	// Calculate the total wrapped height, including the last line.
	if(!words.empty())
	{
		height = words.back().y + lineHeight;
	}
}



void WrappedText::AdjustLine(size_t &lineBegin, int &lineWidth, bool isEnd)
{
	int wordCount = static_cast<int>(words.size() - lineBegin);
	int extraSpace = wrapWidth - lineWidth;

	if(lineWidth > longestLineWidth)
		longestLineWidth = lineWidth;

	// Figure out how much space is left over. Depending on the alignment, we
	// will add that space to the left, to the right, to both sides, or to the
	// space in between the words. Exception: the last line of a "justified"
	// paragraph is left aligned, not justified.
	if(alignment == Alignment::JUSTIFIED && !isEnd && wordCount > 1)
	{
		for(int i = 0; i < wordCount; ++i)
			words[lineBegin + i].x += extraSpace * i / (wordCount - 1);
	}
	else if(alignment == Alignment::CENTER || alignment == Alignment::RIGHT)
	{
		int shift = (alignment == Alignment::CENTER) ? extraSpace / 2 : extraSpace;
		for(int i = 0; i < wordCount; ++i)
			words[lineBegin + i].x += shift;
	}

	lineBegin = words.size();
	lineWidth = 0;
}



int WrappedText::Space(char c) const
{
	return (c == ' ') ? space : (c == '\t') ? tabWidth : 0;
}