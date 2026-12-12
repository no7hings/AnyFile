"""拼音检索辅助：把中文文本转成无声调全拼和首字母。"""

from __future__ import annotations

from functools import lru_cache

from .pinyin_data import PINYIN


@lru_cache(maxsize=16384)
def pinyin_index(text: str) -> tuple[str, str]:
    """返回 (全拼, 首字母)，只处理有拼音的汉字；其他字符忽略。"""
    full: list[str] = []
    initials: list[str] = []
    for char in text:
        pinyin = PINYIN.get(char)
        if pinyin:
            full.append(pinyin)
            initials.append(pinyin[0])
    return "".join(full), "".join(initials)


def pinyin_of(text: str) -> str:
    return pinyin_index(text)[0]


def initials_of(text: str) -> str:
    return pinyin_index(text)[1]
