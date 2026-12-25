/* Display-only localization for the Endless Sky CJK data pack. */

#ifndef CJK_DISPLAY_LABEL_H_
#define CJK_DISPLAY_LABEL_H_

#include "../GameData.h"

#include <string>
#include <vector>

namespace CjkDisplay {
	inline std::string LookupRaw(const std::string &text)
	{
		std::string translated = GameData::Tooltip("display label: " + text);
		// Tooltip paragraphs append a newline, which is not part of a display label.
		if(!translated.empty() && translated.back() == '\n')
			translated.pop_back();
		return translated;
	}

	inline std::string ObjectLabel(const char *kind, const std::string &text)
	{
		if(text.empty())
			return text;
		std::string translated = GameData::Tooltip(std::string("display name: ") + kind + ": " + text);
		if(!translated.empty() && translated.back() == '\n')
			translated.pop_back();
		return translated.empty() ? text : translated;
	}

	inline std::string Label(const std::string &text)
	{
		if(text.empty())
			return text;
		std::string translated = LookupRaw(text);
		if(!translated.empty())
			return translated;

		// Handle depreciated price labels such as "cost (97%):", "sells for (97%):", "empty hull (97%):"
		// without modifying upstream C++ or breaking UniverseObjects::Tooltip prefix matching.
		if(text.size() > 5 && text.compare(text.size() - 3, 3, "%):") == 0)
		{
			size_t openParen = text.rfind(" (");
			if(openParen != std::string::npos && openParen + 2 < text.size() - 3)
			{
				std::string base = LookupRaw(text.substr(0, openParen) + ":");
				if(!base.empty())
				{
					std::string colon = ":";
					if(base.back() == ':')
						base.pop_back();
					else if(base.size() >= 3 && base.compare(base.size() - 3, 3, "\xEF\xBC\x9A") == 0)
					{
						base.erase(base.size() - 3);
						colon = "\xEF\xBC\x9A";
					}
					return base + "\xEF\xBC\x88" + text.substr(openParen + 2, text.size() - openParen - 5) + "%\xEF\xBC\x89" + colon;
				}
			}
		}

		return text;
	}

	inline std::vector<std::string> CreditsNoticeLines()
	{
		std::string notice = GameData::Tooltip("credits: notice");
		if(notice.empty())
			return {};
		if(notice.back() == '\n')
			notice.pop_back();

		std::vector<std::string> lines;
		size_t start = 0;
		bool first = true;
		while(true)
		{
			size_t end = notice.find('\n', start);
			std::string piece = (end == std::string::npos)
				? notice.substr(start)
				: notice.substr(start, end - start);
			// Paragraphs::LoadSingle prepends a single tab to every line after the first.
			if(!first && !piece.empty() && piece.front() == '\t')
				piece.erase(piece.begin());
			lines.push_back(std::move(piece));
			if(end == std::string::npos)
				break;
			start = end + 1;
			first = false;
		}
		return lines;
	}
}

#endif
