/* Display-only localization for the Endless Sky CJK data pack. */

#ifndef CJK_DISPLAY_LABEL_H_
#define CJK_DISPLAY_LABEL_H_

#include "../GameData.h"

#include <string>

namespace CjkDisplay {
	inline std::string Label(const std::string &text)
	{
		if(text.empty())
			return text;
		std::string translated = GameData::Tooltip("display label: " + text);
		return translated.empty() ? text : translated;
	}
}

#endif
