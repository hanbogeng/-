# -*- coding: utf-8 -*-
"""监测数据计算内核。

公式口径（与《茂县土门镇半坡滑坡治理工程.xlsx》报表公式一致）：

水平位移（X/Y 为坐标，单位 m；结果单位为 mm）：
    本次位移X1 = 1000 * (本次X - 上次X)
    本次位移Y1 = 1000 * (本次Y - 上次Y)
    累计X2     = 1000 * (本次X - 初始X)
    累计Y2     = 1000 * (本次Y - 初始Y)
    换算至主滑方向位移 = 累计X2 * cos(235°) + 累计Y2 * cos(145°)
    平均变化速率 = |换算至主滑方向位移| / (本次日期 - 该点首次观测日期)  [天]

竖向位移（H 单位 m；结果单位为 mm）：
    本次位移 = 1000 * (本次H - 上次H)
    累计位移 = 1000 * (本次H - 初始H)
    平均变化速率 = |累计位移| / (本次日期 - 该点首次观测日期)  [天]

边界规则：
  * 首期（第1次）为初始值采集，位移与速率均为 0，数据分析显示“本次为初始值采集”。
  * 后期新增点以第一次开始监测的观测值作为初始值；该期报表仅打印初始值，
    从下一期起计算本次位移/累计位移/速率（“以其第一次开始监测起算”）。
    速率天数的起算日期同样是该点首次观测日期，而不是工程第1次观测日期。
  * 已开始监测的点在后续某期缺失时，按工程设置：
      - 延续上次（carry）：缺失期显示最近一次有效值，本次位移=0、累计位移延续；
        缺失结束恢复观测的首期，以恢复首期观测值作为新的初始值，累计位移延续
        缺失前的数值（中断期间的读数跳变不计入累计位移）；其后各期从新初始值
        累计并叠加此前累计量。
      - 留空（blank）：缺失期仅保留点号，不参与计算；恢复观测后仍以原初始值
        计算累计位移，上次监测值取缺失前最近一次有效值。
  * 平均变化速率的天数基准为“本次观测日期 - 该点首次观测日期”；直接使用未修约
    的位移量除以天数（与 Excel 报表公式 =ABS(位移/天数) 一致）；显示时位移保留
    1 位小数、速率保留 2 位小数（四舍五入）；日期缺失或天数 ≤ 0 时速率无法计算。
  * 统计口径：最大累计位移取 |位移| 最大值并 ROUND(…,1)；最大平均速率取
    |速率| 最大值并 ROUND(…,2)；并列时按点号顺序先出现者。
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
    status: str  # initial / new / ok / carried / missing / resumed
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
        return self.status in ("initial", "ok", "carried", "new", "resumed")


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
        return self.status in ("initial", "ok", "carried", "new", "resumed")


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
        self._h_series: Dict[str, Dict[int, HResult]] = {
            pt: self._build_h_series(pt, mp) for pt, mp in self.h_data.items()
        }
        self._v_series: Dict[str, Dict[int, VResult]] = {
            pt: self._build_v_series(pt, mp) for pt, mp in self.v_data.items()
        }
        self._h_blocks: Dict[int, Block] = {}
        self._v_blocks: Dict[int, Block] = {}

    # ------------------------------------------------------------ helpers
    def _days_for(self, first_obs: int, k: int) -> Optional[int]:
        """本次观测日期与该点首次观测日期相差天数。"""
        if k == first_obs:
            return 0
        d1 = _parse_date(self.dates.get(first_obs))
        dk = _parse_date(self.dates.get(k))
        if d1 is None or dk is None:
            return None
        days = (dk - d1).days
        return days if days > 0 else None

    def _rate_for(self, displacement: Optional[float], first_obs: int,
                  k: int) -> Optional[float]:
        """平均变化速率（mm/d）= |未修约位移量| ÷（本次日期 - 该点首次观测日期）。"""
        if k == first_obs:
            return 0.0
        if displacement is None:
            return None
        days = self._days_for(first_obs, k)
        if not days:
            return None
        return abs(displacement) / days

    # ------------------------------------------------------------ H series
    def _build_h_series(self, pt: str, mp: Dict[int, Tuple[float, float]]) -> Dict[int, HResult]:
        obs = sorted(mp.keys())
        first = obs[0]
        out: Dict[int, HResult] = {}
        # blank 策略：始终以首次观测为初始值
        orig_base = mp[first]
        # carry 策略：维护当前分段基线、分段起始累计量、最近一次累计量
        baseline = orig_base
        seg_ox = seg_oy = 0.0
        last_cum_x = last_cum_y = 0.0
        last_val = orig_base
        last_obs_round: Optional[int] = None

        for k in range(first, self.h_max_obs + 1):
            if k in mp:
                cur = mp[k]
                if k == first:
                    status = "initial" if k == 1 else "new"
                    out[k] = HResult(
                        point=pt, first_obs=first, status=status,
                        init_x=cur[0], init_y=cur[1],
                        cur_x=cur[0], cur_y=cur[1],
                        prev_x=cur[0], prev_y=cur[1],
                        inc_x=0.0, inc_y=0.0, cum_x=0.0, cum_y=0.0,
                        proj=0.0, rate=0.0,
                    )
                    baseline = cur
                    seg_ox = seg_oy = 0.0
                    last_cum_x = last_cum_y = 0.0
                    last_val = cur
                    last_obs_round = k
                    continue

                if self.policy == "blank":
                    # 留空策略：恢复后仍以最初观测为初始值计算累计位移
                    prev = last_val
                    inc_x = 1000.0 * (cur[0] - prev[0])
                    inc_y = 1000.0 * (cur[1] - prev[1])
                    cum_x = 1000.0 * (cur[0] - orig_base[0])
                    cum_y = 1000.0 * (cur[1] - orig_base[1])
                    proj = cum_x * COS_235 + cum_y * COS_145
                    out[k] = HResult(
                        point=pt, first_obs=first, status="ok",
                        init_x=orig_base[0], init_y=orig_base[1],
                        cur_x=cur[0], cur_y=cur[1],
                        prev_x=prev[0], prev_y=prev[1],
                        inc_x=inc_x, inc_y=inc_y, cum_x=cum_x, cum_y=cum_y,
                        proj=proj, rate=self._rate_for(proj, first, k),
                    )
                    last_val = cur
                    last_obs_round = k
                    continue

                # carry 策略
                gap = last_obs_round is not None and k > last_obs_round + 1
                if gap:
                    # 缺失后恢复：本次观测成为新的初始值，累计位移延续缺失前数值
                    seg_ox, seg_oy = last_cum_x, last_cum_y
                    baseline = cur
                    cum_x, cum_y = seg_ox, seg_oy
                    proj = cum_x * COS_235 + cum_y * COS_145
                    out[k] = HResult(
                        point=pt, first_obs=first, status="resumed",
                        init_x=baseline[0], init_y=baseline[1],
                        cur_x=cur[0], cur_y=cur[1],
                        prev_x=None, prev_y=None, inc_x=None, inc_y=None,
                        cum_x=cum_x, cum_y=cum_y,
                        proj=proj, rate=self._rate_for(proj, first, k),
                    )
                else:
                    prev = last_val
                    inc_x = 1000.0 * (cur[0] - prev[0])
                    inc_y = 1000.0 * (cur[1] - prev[1])
                    cum_x = seg_ox + 1000.0 * (cur[0] - baseline[0])
                    cum_y = seg_oy + 1000.0 * (cur[1] - baseline[1])
                    proj = cum_x * COS_235 + cum_y * COS_145
                    out[k] = HResult(
                        point=pt, first_obs=first, status="ok",
                        init_x=baseline[0], init_y=baseline[1],
                        cur_x=cur[0], cur_y=cur[1],
                        prev_x=prev[0], prev_y=prev[1],
                        inc_x=inc_x, inc_y=inc_y, cum_x=cum_x, cum_y=cum_y,
                        proj=proj, rate=self._rate_for(proj, first, k),
                    )
                last_cum_x, last_cum_y = out[k].cum_x, out[k].cum_y
                last_val = cur
                last_obs_round = k
            else:
                if self.policy == "carry":
                    proj = last_cum_x * COS_235 + last_cum_y * COS_145
                    out[k] = HResult(
                        point=pt, first_obs=first, status="carried",
                        init_x=baseline[0], init_y=baseline[1],
                        cur_x=last_val[0], cur_y=last_val[1],
                        prev_x=last_val[0], prev_y=last_val[1],
                        inc_x=0.0, inc_y=0.0,
                        cum_x=last_cum_x, cum_y=last_cum_y,
                        proj=proj, rate=self._rate_for(proj, first, k),
                    )
                else:
                    out[k] = HResult(
                        point=pt, first_obs=first, status="missing",
                        init_x=orig_base[0], init_y=orig_base[1],
                    )
        return out

    # ------------------------------------------------------------ V series
    def _build_v_series(self, pt: str, mp: Dict[int, float]) -> Dict[int, VResult]:
        obs = sorted(mp.keys())
        first = obs[0]
        out: Dict[int, VResult] = {}
        orig_base = mp[first]
        baseline = orig_base
        seg_off = 0.0
        last_cum = 0.0
        last_val = orig_base
        last_obs_round: Optional[int] = None

        for k in range(first, self.v_max_obs + 1):
            if k in mp:
                cur = mp[k]
                if k == first:
                    status = "initial" if k == 1 else "new"
                    out[k] = VResult(
                        point=pt, first_obs=first, status=status,
                        init_h=cur, cur_h=cur, prev_h=cur,
                        inc_h=0.0, cum_h=0.0, rate=0.0,
                    )
                    baseline = cur
                    seg_off = 0.0
                    last_cum = 0.0
                    last_val = cur
                    last_obs_round = k
                    continue

                if self.policy == "blank":
                    prev = last_val
                    inc_h = 1000.0 * (cur - prev)
                    cum_h = 1000.0 * (cur - orig_base)
                    out[k] = VResult(
                        point=pt, first_obs=first, status="ok",
                        init_h=orig_base, cur_h=cur, prev_h=prev,
                        inc_h=inc_h, cum_h=cum_h,
                        rate=self._rate_for(cum_h, first, k),
                    )
                    last_val = cur
                    last_obs_round = k
                    continue

                gap = last_obs_round is not None and k > last_obs_round + 1
                if gap:
                    seg_off = last_cum
                    baseline = cur
                    out[k] = VResult(
                        point=pt, first_obs=first, status="resumed",
                        init_h=baseline, cur_h=cur, prev_h=None,
                        inc_h=None, cum_h=seg_off,
                        rate=self._rate_for(seg_off, first, k),
                    )
                else:
                    prev = last_val
                    inc_h = 1000.0 * (cur - prev)
                    cum_h = seg_off + 1000.0 * (cur - baseline)
                    out[k] = VResult(
                        point=pt, first_obs=first, status="ok",
                        init_h=baseline, cur_h=cur, prev_h=prev,
                        inc_h=inc_h, cum_h=cum_h,
                        rate=self._rate_for(cum_h, first, k),
                    )
                last_cum = out[k].cum_h
                last_val = cur
                last_obs_round = k
            else:
                if self.policy == "carry":
                    out[k] = VResult(
                        point=pt, first_obs=first, status="carried",
                        init_h=baseline, cur_h=last_val, prev_h=last_val,
                        inc_h=0.0, cum_h=last_cum,
                        rate=self._rate_for(last_cum, first, k),
                    )
                else:
                    out[k] = VResult(
                        point=pt, first_obs=first, status="missing",
                        init_h=orig_base,
                    )
        return out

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
            if r.status not in ("ok", "carried", "resumed"):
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
            elif r.status == "resumed":
                extras.append(
                    f"{r.point}第{k}次观测恢复，初始值已更换，累计位移量延续恢复前的数值")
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

    @staticmethod
    def _end_of_round(sorted_rounds: List[int], k: int) -> Optional[int]:
        prev = None
        for r in sorted_rounds:
            if r < k:
                prev = r
            else:
                break
        return prev

    # ------------------------------------------------------------ horizontal
    def h_block(self, k: int) -> Optional[Block]:
        if k in self._h_blocks:
            return self._h_blocks[k]
        if k not in self.h_rounds:
            return None
        results: List[HResult] = []
        for pt in self.points:
            series = self._h_series.get(pt)
            if not series:
                continue
            res = series.get(k)
            if res is not None:
                results.append(res)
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
            series = self._v_series.get(pt)
            if not series:
                continue
            res = series.get(k)
            if res is not None:
                results.append(res)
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
