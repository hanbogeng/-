# -*- coding: utf-8 -*-
"""监测数据校验规则。

坐标/高程均为非负十进制数：不允许正负号、空格、字母、千分位、科学计数法等。
这是 readme 中“X/Y/H 不应该有符号、空格等不合法字符”的统一实现。
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional, Tuple, List

_NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
_POINT_RE = re.compile(r"^JC(\d+)$")

_SPECIAL_NAMES = {
    " ": "空格",
    "\u3000": "全角空格",
    "\t": "制表符",
    "\n": "换行符",
    "\r": "回车符",
    "-": "负号“-”",
    "+": "正号“+”",
    "，": "中文逗号“，”",
    ",": "逗号“,”",
    "。": "中文句号“。”",
}


def display_char(ch: str) -> str:
    if ch in _SPECIAL_NAMES:
        return _SPECIAL_NAMES[ch]
    return f"“{ch}”"


def validate_number_cell(raw: Any) -> Tuple[Optional[float], Optional[str], List[str]]:
    """校验单个坐标/高程单元格。

    返回 (数值或 None, 错误信息或 None, 不合法字符列表)。
    空单元格返回 (None, None, [])。非法返回 (None, 说明, chars)。
    """
    if raw is None:
        return None, None, []
    if isinstance(raw, bool):
        return None, "不是有效的数值", [str(raw)]
    if isinstance(raw, (int, float)):
        try:
            val = float(raw)
        except Exception:
            return None, "不是有效的数值", [str(raw)]
        if not math.isfinite(val):
            return None, "不是有效的有限数值", [str(raw)]
        if val < 0:
            return None, "坐标/高程不能为负数（含正负号）", ["-"]
        return val, None, []

    if not isinstance(raw, str):
        return None, f"不支持的数据类型：{type(raw).__name__}", [str(raw)]

    if raw == "":
        return None, None, []

    if _NUM_RE.match(raw):
        try:
            val = float(raw)
        except Exception:
            return None, "不是有效的数值", [raw]
        if not math.isfinite(val):
            return None, "不是有效的有限数值", [raw]
        return val, None, []

    # 找出所有非法字符（数字和小数点之外的字符）
    invalid: List[str] = []
    for ch in raw:
        if (ch < "0" or ch > "9") and ch != "." and ch not in invalid:
            invalid.append(ch)
    if invalid:
        names = "、".join(display_char(c) for c in invalid)
        return None, f"存在不合法字符：{names}", invalid

    if raw.count(".") > 1:
        return None, "小数点数量不合法（存在多个小数点）", ["."]
    if raw.startswith(".") or raw.endswith("."):
        return None, "小数点位置不合法", ["."]
    return None, "数值格式不合法", []


def describe_invalid_chars(chars: List[str]) -> str:
    if not chars:
        return ""
    return "、".join(display_char(c) for c in chars)


def is_valid_point_name(name: Any) -> bool:
    return isinstance(name, str) and bool(_POINT_RE.match(name.strip()))


def point_seq(name: str) -> int:
    m = _POINT_RE.match(name.strip())
    return int(m.group(1)) if m else 10 ** 9


def normalize_point_name(name: Any) -> Optional[str]:
    if name is None:
        return None
    s = str(name).strip()
    if not s:
        return None
    return s


def fmt_num(v: Optional[float], decimals: int = 4, dash: str = "") -> str:
    if v is None:
        return dash
    return f"{v:.{decimals}f}"
