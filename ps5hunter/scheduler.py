"""智慧抗風控排程引擎（v1.5.0）：自適應冷熱分層、平滑滴灌佇列、晝夜作息、自然小休與每小時請求預算。

核心目標：在「主力熱門社團維持同等搶快頻率」的前提下，
1. 依各社團實際發文活躍度動態分層（Hot 1× / Warm 3× / Cold 6×），一有新文立刻回升 Hot；
2. 用 Next-Due 優先佇列一次只掃 1 個到期社團，徹底消除 10 連發突波特徵；
3. 內建台灣深夜作息係數與隨機自然小休，打破 24 小時機器人節奏；
4. 用滑動 60 分鐘請求預算（Token Bucket）防止社團數增加時不知不覺爆量。
"""

from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime


TIER_MULTIPLIERS = {
    "hot": 1.0,
    "warm": 3.0,
    "cold": 6.0,
}

# 超過此秒數沒有新文即降層
WARM_AFTER_SECONDS = 30 * 60       # 30 分鐘無新文 → Warm
COLD_AFTER_SECONDS = 180 * 60      # 3 小時無新文 → Cold
WARM_AFTER_EMPTY_SCANS = 4
COLD_AFTER_EMPTY_SCANS = 12


def classify_tier(
    seconds_since_new: float | None,
    consecutive_empty: int,
) -> str:
    """依距離上次發現新貼文的時間與連續空掃次數，判定社團冷熱分層。"""
    if consecutive_empty >= COLD_AFTER_EMPTY_SCANS:
        return "cold"
    if seconds_since_new is not None:
        if seconds_since_new >= COLD_AFTER_SECONDS:
            return "cold"
        if seconds_since_new >= WARM_AFTER_SECONDS:
            return "warm"
    if consecutive_empty >= WARM_AFTER_EMPTY_SCANS:
        return "warm"
    return "hot"


def circadian_multiplier(hour: int, *, enabled: bool = True) -> float:
    """台灣作息係數：深夜 02–06 點自動放慢 3.5 倍、過渡時段 1.8 倍，其餘全速。"""
    if not enabled:
        return 1.0
    h = int(hour) % 24
    if 2 <= h <= 6:
        return 3.5
    if h in (1, 7):
        return 1.8
    return 1.0


def human_jitter_factor(rng: random.Random | None = None) -> float:
    """擬人化對數常態抖動（中位數約 1.0，範圍夾在 0.78–1.45，避免均勻分布規律）。"""
    r = rng or random
    val = math.exp(r.gauss(0.0, 0.16))
    return max(0.78, min(1.45, val))


def paced_gap_seconds(
    min_sec: float,
    max_sec: float,
    *,
    rng: random.Random | None = None,
) -> float:
    """單一社團之間的擬人化間隔（三角分布偏中段＋偶爾長一點停頓）。"""
    lo = max(0.0, float(min_sec or 0.0))
    hi = max(lo, float(max_sec or 0.0))
    if hi <= 0.0:
        return 0.0
    if hi == lo:
        return lo
    r = rng or random
    # 15% 機率模擬多看幾秒貼文（上限不超過 hi * 1.4）
    if r.random() < 0.15:
        return r.uniform(hi * 0.85, hi * 1.35)
    return r.triangular(lo, hi, lo + (hi - lo) * 0.45)


def random_browser_recycle_seconds(rng: random.Random | None = None) -> float:
    """隨機瀏覽器重啟週期（90–180 分鐘），避免每滿整點 3600 秒固定重開。"""
    r = rng or random
    return r.uniform(90 * 60, 180 * 60)


class HourlyBudget:
    """滑動 60 分鐘社團請求預算上限，防止高頻或大量社團爆量。"""

    def __init__(self, max_per_hour: int = 120, window_seconds: float = 3600.0):
        self.max_per_hour = max(0, int(max_per_hour or 0))
        self.window_seconds = float(window_seconds)
        self._stamps: deque[float] = deque()

    def set_limit(self, max_per_hour: int) -> None:
        self.max_per_hour = max(0, int(max_per_hour or 0))

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._stamps and self._stamps[0] <= cutoff:
            self._stamps.popleft()

    def record(self, now: float | None = None) -> None:
        t = time.time() if now is None else float(now)
        self._prune(t)
        self._stamps.append(t)

    def used(self, now: float | None = None) -> int:
        t = time.time() if now is None else float(now)
        self._prune(t)
        return len(self._stamps)

    def wait_seconds(self, now: float | None = None) -> float:
        """若已達每小時上限，回傳需等待幾秒才釋放下一格配額；否則回傳 0。"""
        if self.max_per_hour <= 0:
            return 0.0
        t = time.time() if now is None else float(now)
        self._prune(t)
        if len(self._stamps) < self.max_per_hour:
            return 0.0
        oldest = self._stamps[0]
        return max(1.0, (oldest + self.window_seconds) - t + 1.0)


class MicroBreakPlanner:
    """每掃描 40–65 次社團插入一次 3–5 分鐘自然小休，模擬真人離開座位。"""

    def __init__(
        self,
        *,
        min_scans: int = 40,
        max_scans: int = 65,
        min_break_sec: float = 180.0,
        max_break_sec: float = 300.0,
        rng: random.Random | None = None,
    ):
        self.min_scans = max(10, int(min_scans))
        self.max_scans = max(self.min_scans, int(max_scans))
        self.min_break_sec = max(30.0, float(min_break_sec))
        self.max_break_sec = max(self.min_break_sec, float(max_break_sec))
        self._rng = rng or random.Random()
        self.scans_since_break = 0
        self.next_threshold = self._rng.randint(self.min_scans, self.max_scans)
        self.break_until = 0.0

    def record_scan(self, now: float | None = None, *, enabled: bool = True) -> float:
        """記錄一次社團掃描；若觸發小休回傳休息秒數，否則回傳 0。"""
        if not enabled:
            return 0.0
        t = time.time() if now is None else float(now)
        self.scans_since_break += 1
        if self.scans_since_break >= self.next_threshold:
            dur = self._rng.uniform(self.min_break_sec, self.max_break_sec)
            self.break_until = t + dur
            self.scans_since_break = 0
            self.next_threshold = self._rng.randint(self.min_scans, self.max_scans)
            return dur
        return 0.0

    def remaining_seconds(self, now: float | None = None) -> float:
        t = time.time() if now is None else float(now)
        return max(0.0, self.break_until - t)


@dataclass
class GroupScheduleState:
    group_id: str
    tier: str = "hot"
    last_scanned_at: float = 0.0
    last_new_post_at: float | None = None
    next_due_at: float = 0.0
    consecutive_empty: int = 0
    total_scans: int = 0
    total_new_posts: int = 0


class AdaptiveScheduler:
    """自適應分層＋平滑滴灌社團排程器。"""

    def __init__(
        self,
        *,
        hourly_budget: int = 120,
        rng: random.Random | None = None,
    ):
        self._rng = rng or random.Random()
        self.states: dict[str, GroupScheduleState] = {}
        self.budget = HourlyBudget(max_per_hour=hourly_budget)
        self.breaks = MicroBreakPlanner(rng=self._rng)
        self.last_scan_finished_at: float = 0.0

    def sync_groups(
        self,
        group_ids: list[str],
        *,
        now: float | None = None,
        base_interval: float = 180.0,
    ) -> None:
        """同步監控社團清單，新加入的社團分散排入初始佇列避免瞬間突波。"""
        t = time.time() if now is None else float(now)
        keep = set(group_ids)
        for gid in list(self.states.keys()):
            if gid not in keep:
                del self.states[gid]
        new_ids = [gid for gid in group_ids if gid not in self.states]
        if not new_ids:
            return
        self._rng.shuffle(new_ids)
        # 把新社團均勻鋪開在第一個基準週期內（每社團至少錯開 4–12 秒）
        spread = min(max(30.0, base_interval * 0.75), max(12.0, len(new_ids) * 10.0))
        step = spread / max(1, len(new_ids))
        for idx, gid in enumerate(new_ids):
            offset = 0.0 if idx == 0 else idx * step + self._rng.uniform(0.0, min(4.0, step * 0.3))
            self.states[gid] = GroupScheduleState(
                group_id=gid,
                tier="hot",
                next_due_at=t + offset,
            )

    def pick_next(
        self,
        active_ids: list[str],
        *,
        now: float | None = None,
        min_gap_sec: float = 8.0,
        max_gap_sec: float = 18.0,
    ) -> tuple[str | None, float]:
        """選出下一個應掃描的社團。

        回傳 ``(group_id, wait_seconds)``：
        - 若立刻可掃：``(gid, 0.0)``
        - 若尚須等待（未到期／節流間隔／自然小休／每小時預算滿）：``(None, wait_seconds)``
        """
        if not active_ids:
            return None, 30.0
        t = time.time() if now is None else float(now)

        # 1. 自然小休優先
        br = self.breaks.remaining_seconds(t)
        if br > 0.5:
            return None, br

        # 2. 每小時請求預算檢查
        bw = self.budget.wait_seconds(t)
        if bw > 0.5:
            return None, bw

        # 3. 社團間最小滴灌間隔（確保不連續爆衝）
        if self.last_scan_finished_at > 0:
            gap_needed = paced_gap_seconds(min_gap_sec, max_gap_sec, rng=self._rng)
            since_last = t - self.last_scan_finished_at
            if since_last < gap_needed:
                return None, max(1.0, gap_needed - since_last)

        # 4. 找出已到期的社團（超過 1 個到期時，從最迫切前 2 名隨機抽 1 個打散固定順序）
        due: list[tuple[float, str]] = []
        soonest_at: float | None = None
        for gid in active_ids:
            st = self.states.get(gid)
            if st is None:
                st = GroupScheduleState(group_id=gid, next_due_at=t)
                self.states[gid] = st
            if st.next_due_at <= t:
                due.append((st.next_due_at, gid))
            elif soonest_at is None or st.next_due_at < soonest_at:
                soonest_at = st.next_due_at

        if due:
            due.sort(key=lambda x: x[0])
            top_pool = due[: min(2, len(due))]
            _, chosen = self._rng.choice(top_pool)
            return chosen, 0.0

        wait = max(1.0, (soonest_at - t) if soonest_at is not None else 15.0)
        return None, wait

    def record_result(
        self,
        gid: str,
        *,
        new_posts: int,
        base_interval: float,
        now: float | None = None,
        hour: int | None = None,
        circadian_enabled: bool = True,
        micro_break_enabled: bool = True,
        quiet_slow_interval: float | None = None,
    ) -> tuple[str, float, float]:
        """記錄單一社團掃描結果並排定下次時間。

        回傳 ``(new_tier, next_interval_sec, micro_break_sec)``。
        """
        t = time.time() if now is None else float(now)
        cur_hour = datetime.now().hour if hour is None else int(hour)
        st = self.states.get(gid)
        if st is None:
            st = GroupScheduleState(group_id=gid)
            self.states[gid] = st

        st.last_scanned_at = t
        st.total_scans += 1
        if new_posts > 0:
            st.last_new_post_at = t
            st.consecutive_empty = 0
            st.total_new_posts += int(new_posts)
        else:
            st.consecutive_empty += 1

        since_new = (t - st.last_new_post_at) if st.last_new_post_at is not None else None
        st.tier = classify_tier(since_new, st.consecutive_empty)

        eff_base = max(60.0, float(base_interval or 180.0))
        if quiet_slow_interval is not None and quiet_slow_interval > eff_base:
            eff_base = float(quiet_slow_interval)

        tier_mult = TIER_MULTIPLIERS.get(st.tier, 1.0)
        circ_mult = circadian_multiplier(cur_hour, enabled=circadian_enabled)
        jitter = human_jitter_factor(self._rng)
        # 單社團最長等待上限 45 分鐘（避免冷門社團完全失聯）
        next_sec = min(45 * 60.0, max(45.0, eff_base * tier_mult * circ_mult * jitter))
        st.next_due_at = t + next_sec

        self.last_scan_finished_at = t
        self.budget.record(t)
        break_sec = self.breaks.record_scan(t, enabled=micro_break_enabled)
        return st.tier, next_sec, break_sec

    def summary(
        self,
        *,
        now: float | None = None,
        hour: int | None = None,
        circadian_enabled: bool = True,
    ) -> dict:
        t = time.time() if now is None else float(now)
        cur_hour = datetime.now().hour if hour is None else int(hour)
        counts = {"hot": 0, "warm": 0, "cold": 0}
        for st in self.states.values():
            counts[st.tier] = counts.get(st.tier, 0) + 1
        br_rem = self.breaks.remaining_seconds(t)
        return {
            "hot": counts["hot"],
            "warm": counts["warm"],
            "cold": counts["cold"],
            "requests_last_hour": self.budget.used(t),
            "hourly_budget": self.budget.max_per_hour,
            "circadian_mult": circadian_multiplier(cur_hour, enabled=circadian_enabled),
            "on_break": br_rem > 1.0,
            "break_remaining_sec": int(br_rem) if br_rem > 1.0 else 0,
            "break_until": (
                datetime.fromtimestamp(self.breaks.break_until).strftime("%H:%M")
                if br_rem > 1.0
                else ""
            ),
        }
