"""Version from limeqt/base.py:  python release/version.py [deb]   1.0 beta 8 -> 1.0-beta8, for deb 1.0~beta8"""
import pathlib
import re
import sys

s = (pathlib.Path(__file__).parent.parent / "limeqt" / "base.py").read_text(encoding="utf-8")
v = re.search(r'^VERSION = "([^"]+)"', s, re.M).group(1).split()
print(v[0] + (("~" if "deb" in sys.argv else "-") + "".join(v[1:]) if v[1:] else ""))
