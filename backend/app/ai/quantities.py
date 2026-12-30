"""Normalize explicit amounts and durations, without guessing ambiguous shorthand."""
import re
import unicodedata

DIGITS = {v: i for i, v in enumerate("零一二三四五六七八九")}
DIGITS.update(两=2, 〇=0)
UNITS = {"十": 10, "百": 100, "千": 1000}


def integer(s):
    if not s:
        return None
    if s.isdecimal():
        return int(s) if len(s) <= 9 else None
    if s.count("万") == 1:
        left, right = s.split("万")
        high = integer(left)
        low = integer(right) if right else 0
        if high and low is not None and low < 10000 and len(right) != 1:
            return high * 10000 + low
        return None
    total, last, digit, zero = 0, 10000, None, False
    for i, char in enumerate(s):
        if char in DIGITS:
            if digit is not None:
                return None
            if not DIGITS[char]:
                zero = True
            else:
                digit = DIGITS[char]
        elif char in UNITS:
            unit = UNITS[char]
            if digit is None and not (unit == 10 and not i):
                return None
            if unit >= last:
                return None
            total += (digit or 1) * unit
            last, digit, zero = unit, None, False
        else:
            return None
    if total and last > 10 and digit and not zero:  # “两千六”需要用户确认
        return None
    return total + (digit or 0)


def normalize(text):
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    s = re.sub(r"(?<=\d),(?=\d{3}(?:,|元|块|谁|由|找|$))", "", s)
    def convert(m):
        n = integer(m[0])
        return str(n) if n is not None else m[0]
    return re.sub(r"[一二三四五六七八九十百千万零〇两]+(?=个?工作日|天|年(?!假|休假)|元|块)", convert, s)
