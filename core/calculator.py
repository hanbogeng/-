# -*- coding: utf-8 -*-
"""监测数据计算内核。

公式口径（来自《XXX治理工程.xlsx》模板）：

水平位移（X/Y 为坐标，单位 m；结果单位为 mm）：
    本次位移X1 = 1000 * (本次X - 上次X)
    本次位移Y1 = 1000 * (本次Y - 上次Y)
    累计X2     = 1000 * (本次X - 初始X)
    累计Y2     = 1000 * (本次Y - 初始Y)
    换算至主滑方向位移 = 累计X2 * cos(235°) + 累计Y2 * cos(145°)
    平均变化速率 = |ROUND(换算至主滑方向位移, 1)| / (本次日期 - 第1次日期)  [天]
        （位移量按报表显示精度 0.1mm 修约后再除以天数，保证速率与报表中
          打印的位移量一致；日均变化速率显示保留 2 位小数）

竖向位移（H 单位 m；结果单位为 mm）：
    本次位移 = 1000 * (本次H - 上次H)
    累计位移 = 1000 * (本次H - 初始H)
    平均变化速率 = |ROUND(累计位移, 1)| / (本次日期 - 第1次日期)  [天]

边界规则：
  * 首期（第1次）为初始值采集，位移与速率均为 0，数据分析显示“本次为初始值采集”。
  * 后期新增点以第一次开始监测的观测值作为初始值；该期报表仅打印初始值，
    从下一期起计算本次位移/累计位移/速率（“以其第一次开始监测起算”）。
  * 已开始监测的点在后续某期缺失时，按工程设置：
      - 延续上次：本次值取最近一次有效值，本次位移=0，累计位移延续，
                  平均变化速率仍按 |累计位移|/天数 计算；
      - 留空：该期不参与计算，报表对应行仅保留点号（其余留空），
              下一有效期的“上次监测值”取缺失前最近一次有效值。
  * 平均变化速率的天数基准为“本次观测日期 - 第1次观测日期”；速率由修约到
    0.1mm 的位移量（ROUND_HALF_UP，与报表打印值一致）除以天数得到；日期缺失
    或天数 ≤ 0 时速率无法计算（为空）。
  * 统计口径：最大累计位移取 |位移| 最大值并 ROUND(…,1)；最大平均速率取
    |速率| 最大值并 ROUND(…,2)；并列时按点号顺序取先出现者。
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from .db import ProjectDB
from .validators import point_seq

COS_235 = math.cos(math.radians(235.0))
COS_145 = math.cos(math.radians(145.0))


def excel_round(value: float, ndigits: int) -> float:
    """Excel ROUND 语义（四舍五入，远离零）。用于正值统计量。"""
    if value is None:
        return 0.0
    q = Decimal(1).scaleb(-ndigits)
    return float(Decimal(str(float(value))).quantize(q, rounding=ROUND_HALF_UP))


def fmt_excel_number(value: float, ndigits: int) -> str:
    """模拟 Excel 数值转文本（去掉末尾无意义的 0）。"""
    v = excel_round(value, ndigits)
    s = f"{v:.{ndigits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def _parse_date(s: Optional[str]) -> Optional[_dt.date]:
    if not s:
        return None
    try:
        return _dt.date.fromisoformat(s[:10])
    except Exception:
        return None


@dataclass
class HResult:
    point: str
    first_obs: int
    status: str  # initial / new / ok / carried / missing
    init_x: Optional[float] = None
    init_y: Optional[float] = None
    cur_x: Optional[float] = None
    cur_y: Optional[float] = None
    prev_x: Optional[float] = None
    prev_y: Optional[float] = None
    inc_x: Optional[float] = None
    inc_y: Optional[float] = None
    cum_x: Optional[float] = None
    cum_y: Optional[float] = None
    proj: Optional[float] = None
    rate: Optional[float] = None

    @property
    def has_displacement(self) -> bool:
        return self.status in ("initial", "ok", "carried", "new")


@dataclass
class VResult:
    point: str
    first_obs: int
    status: str
    init_h: Optional[float] = None
    cur_h: Optional[float] = None
    prev_h: Optional[float] = None
    inc_h: Optional[float] = None
    cum_h: Optional[float] = None
    rate: Optional[float] = None

    @property
    def has_displacement(self) -> bool:
        return self.status in ("initial", "ok", "carried", "new")


@dataclass
class Block:
    kind: str  # 'H' or 'V'
    round_no: int
    date: Optional[str]
    results: List = field(default_factory=list)
    analysis_text: str = ""
    note_text: str = ""
    base_note: str = ""
    max_disp: Optional[float] = None
    max_disp_point: Optional[str] = None
    max_rate: Optional[float] = None
    max_rate_point: Optional[str] = None
    valid_count: int = 0


class CalcEngine:
    def __init__(self, db: ProjectDB):
        self.db = db
        self.policy = db.get_meta_value("missing_policy", "carry") or "carry"
        if self.policy not in ("carry", "blank"):
            self.policy = "carry"
        self.dates: Dict[int, str] = db.db_dates()
        self.marks: Dict[Tuple[str, int, str], str] = db.get_marks()
        self.points: List[str] = db.points()

        h_raw = db.load_h_raw()
        self.h_data: Dict[str, Dict[int, Tuple[float, float]]] = {}
        for pt, mp in h_raw.items():
            good = {int(k): (float(x), float(y)) for k, (x, y) in mp.items()
                    if x is not None and y is not None}
            if good:
                self.h_data[pt] = good
        v_raw = db.load_v_raw()
        self.v_data: Dict[str, Dict[int, float]] = {}
        for pt, mp in v_raw.items():
            good = {int(k): float(v) for k, v in mp.items() if v is not None}
            if good:
                self.v_data[pt] = good

        self.h_starts: Dict[str, int] = {p: min(mp) for p, mp in self.h_data.items() if mp}
        self.v_starts: Dict[str, int] = {p: min(mp) for p, mp in self.v_data.items() if mp}
        self.h_rounds: List[int] = sorted({k for mp in self.h_data.values() for k in mp})
        self.v_rounds: List[int] = sorted({k for mp in self.v_data.values() for k in mp})
        self.h_max_obs = max(self.h_rounds, default=0)
        self.v_max_obs = max(self.v_rounds, default=0)
        self._h_blocks: Dict[int, Block] = {}
        self._v_blocks: Dict[int, Block] = {}

    # ------------------------------------------------------------ helpers
    def _days(self, k: int) -> Optional[int]:
        if k == 1:
            return 0
        d1 = _parse_date(self.dates.get(1))
        dk = _parse_date(self.dates.get(k))
        if d1 is None or dk is None:
            return None
        days = (dk - d1).days
        return days if days > 0 else None

    def _rate(self, cumulative: Optional[float], k: int) -> Optional[float]:
        """平均变化速率（mm/d）：以报表显示精度（0.1mm）的位移量除以天数。"""
        if k == 1:
            return 0.0
        if cumulative is None:
            return None
        days = self._days(k)
        if not days:
            return None
        disp = excel_round(abs(cumulative), 1)
        return disp / days

    @staticmethod
    def _prev_round(sorted_rounds: List[int], k: int) -> Optional[int]:
        prev = None
        for r in sorted_rounds:
            if r < k:
                prev = r
            else:
                break
        return prev

    @staticmethod
    def _summarize(kind: str, k: int, results: List) -> Dict:
        if k == 1:
            return {
                "analysis_text": "本次为初始值采集",
                "max_disp": None, "max_disp_point": None,
                "max_rate": None, "max_rate_point": None, "valid_count": 0,
            }
        valid = []
        for r in results:
            if r.status not in ("ok", "carried"):
                continue
            val = r.proj if kind == "H" else r.cum_h
            if val is None:
                continue
            valid.append((r, val))
        if not valid:
            return {
                "analysis_text": "本次无有效位移数据",
                "max_disp": None, "max_disp_point": None,
                "max_rate": None, "max_rate_point": None, "valid_count": 0,
            }
        best_r, best_v = valid[0]
        for r, v in valid[1:]:
            if abs(v) > abs(best_v):
                best_r, best_v = r, v
        max_disp = excel_round(abs(best_v), 1)
        max_disp_pt = best_r.point

        rate_r = None
        rate_best = None
        for r, _ in valid:
            if r.rate is None:
                continue
            if rate_best is None or abs(r.rate) > abs(rate_best):
                rate_r, rate_best = r, r.rate
        if rate_best is None:
            max_rate = None
            max_rate_pt = None
        else:
            max_rate = excel_round(abs(rate_best), 2)
            max_rate_pt = rate_r.point

        if kind == "H":
            head = "数据统计：截至本次监测，水平位移监测点在主滑方向累计最大位移量为"
        else:
            head = "数据统计：截至本次监测，竖向位移累计最大位移量为"
        text = f"{head}{fmt_excel_number(max_disp, 1)}mm，该点为{max_disp_pt}；"
        if max_rate is None:
            text += "平均变化速率无法计算（缺少观测日期）。"
        else:
            text += f"平均变化速率最大为{fmt_excel_number(max_rate, 2)}mm/d。"
        return {
            "analysis_text": text,
            "max_disp": max_disp, "max_disp_point": max_disp_pt,
            "max_rate": max_rate, "max_rate_point": max_rate_pt,
            "valid_count": len(valid),
        }

    def _compose_notes(self, kind: str, k: int, results: List) -> Tuple[str, str]:
        base = ("主滑方向位移量为正表示向主滑方向滑动，为负表示向相反方向滑动。"
                if kind == "H" else "规定沉降为负，反之为正。")
        extras: List[str] = []
        for r in results:
            if r.status == "carried":
                extras.append(f"{r.point}第{k}次观测缺失（延续上次）")
            elif r.status == "missing":
                extras.append(f"{r.point}第{k}次观测缺失（留空）")
        for r in results:
            key = (kind, k, r.point)
            if key in self.marks:
                note = (self.marks[key] or "").strip()
                if note:
                    extras.append(f"异常标记：{r.point}（{note}）")
                else:
                    extras.append(f"异常标记：{r.point}")
        if extras:
            base = base + "；".join(extras) + "。"
        return base, base

    # ------------------------------------------------------------ horizontal
    def h_block(self, k: int) -> Optional[Block]:
        if k in self._h_blocks:
            return self._h_blocks[k]
        if k not in self.h_rounds:
            return None
        results: List[HResult] = []
        for pt in self.points:
            first = self.h_starts.get(pt)
            if first is None or first > k:
                continue
            sorted_rounds = sorted(self.h_data[pt].keys())
            init_x, init_y = self.h_data[pt][first]
            if k == first:
                status = "initial" if k == 1 else "new"
                results.append(HResult(
                    point=pt, first_obs=first, status=status,
                    init_x=init_x, init_y=init_y,
                    cur_x=init_x, cur_y=init_y, prev_x=init_x, prev_y=init_y,
                    inc_x=0.0, inc_y=0.0, cum_x=0.0, cum_y=0.0,
                    proj=0.0, rate=0.0,
                ))
                continue
            prev_k = self._prev_round(sorted_rounds, k)
            if k in self.h_data[pt]:
                cur_x, cur_y = self.h_data[pt][k]
                prev_x, prev_y = self.h_data[pt][prev_k]
                status = "ok"
            else:
                if self.policy == "carry":
                    prev_x, prev_y = self.h_data[pt][prev_k]
                    cur_x, cur_y = prev_x, prev_y
                    status = "carried"
                else:
                    results.append(HResult(
                        point=pt, first_obs=first, status="missing",
                        init_x=init_x, init_y=init_y,
                    ))
                    continue
            prev_x, prev_y = self.h_data[pt][prev_k]
            inc_x = 1000.0 * (cur_x - prev_x)
            inc_y = 1000.0 * (cur_y - prev_y)
            cum_x = 1000.0 * (cur_x - init_x)
            cum_y = 1000.0 * (cur_y - init_y)
            proj = cum_x * COS_235 + cum_y * COS_145
            rate = self._rate(proj, k)
            results.append(HResult(
                point=pt, first_obs=first, status=status,
                init_x=init_x, init_y=init_y, cur_x=cur_x, cur_y=cur_y,
                prev_x=prev_x, prev_y=prev_y,
                inc_x=inc_x, inc_y=inc_y, cum_x=cum_x, cum_y=cum_y,
                proj=proj, rate=rate,
            ))
        stat = self._summarize("H", k, results)
        base, note = self._compose_notes("H", k, results)
        block = Block(kind="H", round_no=k, date=self.dates.get(k), results=results,
                      analysis_text=stat["analysis_text"], note_text=note,
                      base_note=base, max_disp=stat["max_disp"],
                      max_disp_point=stat["max_disp_point"],
                      max_rate=stat["max_rate"], max_rate_point=stat["max_rate_point"],
                      valid_count=stat["valid_count"])
        self._h_blocks[k] = block
        return block

    # ------------------------------------------------------------ vertical
    def v_block(self, k: int) -> Optional[Block]:
        if k in self._v_blocks:
            return self._v_blocks[k]
        if k not in self.v_rounds:
            return None
        results: List[VResult] = []
        for pt in self.points:
            first = self.v_starts.get(pt)
            if first is None or first > k:
                continue
            sorted_rounds = sorted(self.v_data[pt].keys())
            init_h = self.v_data[pt][first]
            if k == first:
                status = "initial" if k == 1 else "new"
                results.append(VResult(
                    point=pt, first_obs=first, status=status,
                    init_h=init_h, cur_h=init_h, prev_h=init_h,
                    inc_h=0.0, cum_h=0.0, rate=0.0,
                ))
                continue
            prev_k = self._prev_round(sorted_rounds, k)
            if k in self.v_data[pt]:
                cur_h = self.v_data[pt][k]
                prev_h = self.v_data[pt][prev_k]
                status = "ok"
            else:
                if self.policy == "carry":
                    prev_h = self.v_data[pt][prev_k]
                    cur_h = prev_h
                    status = "carried"
                else:
                    results.append(VResult(
                        point=pt, first_obs=first, status="missing", init_h=init_h
                    ))
                    continue
            prev_h = self.v_data[pt][prev_k]
            inc_h = 1000.0 * (cur_h - prev_h)
            cum_h = 1000.0 * (cur_h - init_h)
            rate = self._rate(cum_h, k)
            results.append(VResult(
                point=pt, first_obs=first, status=status,
                init_h=init_h, cur_h=cur_h, prev_h=prev_h,
                inc_h=inc_h, cum_h=cum_h, rate=rate,
            ))
        stat = self._summarize("V", k, results)
        base, note = self._compose_notes("V", k, results)
        block = Block(kind="V", round_no=k, date=self.dates.get(k), results=results,
                      analysis_text=stat["analysis_text"], note_text=note,
                      base_note=base, max_disp=stat["max_disp"],
                      max_disp_point=stat["max_disp_point"],
                      max_rate=stat["max_rate"], max_rate_point=stat["max_rate_point"],
                      valid_count=stat["valid_count"])
        self._v_blocks[k] = block
        return block

    # ------------------------------------------------------------ summaries
    def missing_cells(self, kind: str) -> List[Tuple[str, int]]:
        data = self.h_data if kind == "H" else self.v_data
        max_obs = self.h_max_obs if kind == "H" else self.v_max_obs
        out: List[Tuple[str, int]] = []
        for pt in self.points:
            mp = data.get(pt)
            if not mp:
                continue
            first = min(mp)
            for k in range(first, max_obs + 1):
                if k not in mp:
                    out.append((pt, k))
        return out

    def stats(self) -> Dict:
        marks = len(self.marks)
        return {
            "h_rounds": len(self.h_rounds),
            "v_rounds": len(self.v_rounds),
            "h_max_obs": self.h_max_obs,
            "v_max_obs": self.v_max_obs,
            "h_points": len(self.h_starts),
            "v_points": len(self.v_starts),
            "points": len(self.points),
            "h_missing": len(self.missing_cells("H")),
            "v_missing": len(self.missing_cells("V")),
            "marks": marks,
        }
