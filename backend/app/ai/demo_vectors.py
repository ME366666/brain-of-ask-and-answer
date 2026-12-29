"""Deterministic 1024-bin character features for the shareable, offline demo only."""
import re
from zlib import crc32


def features(text):
    chars = re.sub(r"[^\w]", "", text.casefold())
    bins = [0] * 1024
    for width in (1, 2):
        for i in range(len(chars) - width + 1):
            token = chars[i:i + width].encode("utf8")
            bins[crc32(token) % len(bins)] += width
    return bins
