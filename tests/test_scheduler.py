"""v1.5.0 智慧抗風控排程引擎與首屏零捲動早停單元測試。"""

from __future__ import annotations

import random
import sys
import types
import unittest
from pathlib import Path

from ps5hunter.scheduler import (
    AdaptiveScheduler,
    HourlyBudget,
    MicroBreakPlanner,
    circadian_multiplier,
    classify_tier,
    human_jitter_factor,
    paced_gap_seconds,
    random_browser_recycle_seconds,
)

# 允許在未安裝 playwright 的環境下測試 scraper 的純邏輯
if "playwright" not in sys.modules:
    _pw = types.ModuleType("playwright")
    _sa = types.ModuleType("playwright.sync_api")
    _sa.BrowserContext = object
    _sa.Page = object
    _sa.sync_playwright = lambda: None
    sys.modules["playwright"] = _pw
    sys.modules["playwright.sync_api"] = _sa


class SchedulerUnitTest(unittest.TestCase):
    def test_classify_tier_progression(self):
        self.assertEqual(classify_tier(None, 0), "hot")
        self.assertEqual(classify_tier(600, 1), "hot")
        self.assertEqual(classify_tier(31 * 60, 1), "warm")
        self.assertEqual(classify_tier(None, 4), "warm")
        self.assertEqual(classify_tier(185 * 60, 2), "cold")
        self.assertEqual(classify_tier(None, 12), "cold")

    def test_circadian_multiplier(self):
        self.assertEqual(circadian_multiplier(3, enabled=True), 3.5)
        self.assertEqual(circadian_multiplier(6, enabled=True), 3.5)
        self.assertEqual(circadian_multiplier(1, enabled=True), 1.8)
        self.assertEqual(circadian_multiplier(7, enabled=True), 1.8)
        self.assertEqual(circadian_multiplier(14, enabled=True), 1.0)
        self.assertEqual(circadian_multiplier(22, enabled=True), 1.0)
        self.assertEqual(circadian_multiplier(3, enabled=False), 1.0)

    def test_jitter_gap_and_recycle_bounds(self):
        rng = random.Random(42)
        for _ in range(50):
            j = human_jitter_factor(rng)
            self.assertGreaterEqual(j, 0.78)
            self.assertLessEqual(j, 1.45)
            g = paced_gap_seconds(6, 14, rng=rng)
            self.assertGreaterEqual(g, 6.0)
            self.assertLessEqual(g, 14 * 1.35 + 1e-6)
            rc = random_browser_recycle_seconds(rng)
            self.assertGreaterEqual(rc, 90 * 60)
            self.assertLessEqual(rc, 180 * 60)

    def test_hourly_budget_sliding_window(self):
        b = HourlyBudget(max_per_hour=3, window_seconds=3600)
        b.record(1000.0)
        b.record(1010.0)
        b.record(1020.0)
        self.assertEqual(b.used(1025.0), 3)
        self.assertGreater(b.wait_seconds(1025.0), 3500.0)
        # 滿一小時後第一筆過期，立即釋放配額
        self.assertEqual(b.wait_seconds(4601.0), 0.0)
        self.assertEqual(b.used(4601.0), 2)

        unlimited = HourlyBudget(max_per_hour=0)
        for i in range(20):
            unlimited.record(1000.0 + i)
        self.assertEqual(unlimited.wait_seconds(1030.0), 0.0)

    def test_micro_break_triggers_and_resets(self):
        mb = MicroBreakPlanner(min_scans=10, max_scans=10, min_break_sec=180, max_break_sec=240, rng=random.Random(7))
        now = 10000.0
        for i in range(9):
            self.assertEqual(mb.record_scan(now + i), 0.0)
        dur = mb.record_scan(now + 10)
        self.assertGreaterEqual(dur, 180.0)
        self.assertLessEqual(dur, 240.0)
        self.assertGreater(mb.remaining_seconds(now + 15), 100.0)
        self.assertEqual(mb.remaining_seconds(now + 10 + dur + 1), 0.0)

    def test_adaptive_scheduler_cuts_volume_while_keeping_hot_groups_fast(self):
        """模擬 10 個社團（2 個熱門持續有新文、8 個冷門無新文）跑 2 小時：
        驗證總請求量比傳統每 2 分鐘全掃（600 次/2小時）大幅減少 >50%，且熱門社團維持高頻、冷門降為 Cold，
        一旦冷門社團出現新文會立刻升回 Hot。
        """
        sched = AdaptiveScheduler(hourly_budget=180, rng=random.Random(123))
        gids = [f"g{i}" for i in range(10)]
        hot_set = {"g0", "g1"}
        t = 1_700_000_000.0
        sched.sync_groups(gids, now=t, base_interval=120.0)

        counts = {g: 0 for g in gids}
        end_t = t + 7200.0
        while t < end_t:
            gid, wait = sched.pick_next(gids, now=t, min_gap_sec=6.0, max_gap_sec=10.0)
            if gid is None:
                t += wait
                continue
            counts[gid] += 1
            new_posts = 2 if gid in hot_set else 0
            sched.record_result(
                gid,
                new_posts=new_posts,
                base_interval=120.0,
                now=t,
                hour=14,
                circadian_enabled=True,
                micro_break_enabled=True,
            )
            t += 4.0

        total_scans = sum(counts.values())
        # 傳統每 2 分鐘全掃 10 社團 2 小時 = 600 次；智慧分層應降到 < 260 次
        self.assertLess(total_scans, 260)
        # 熱門社團 2 小時仍維持高頻（遠高於冷門社團）
        self.assertGreater(counts["g0"], counts["g5"] * 2.5)
        self.assertEqual(sched.states["g0"].tier, "hot")
        self.assertIn(sched.states["g5"].tier, ("warm", "cold"))

        # 冷門社團突然有新文 → 立刻回升 Hot
        tier, _, _ = sched.record_result(
            "g5", new_posts=1, base_interval=120.0, now=t, hour=14
        )
        self.assertEqual(tier, "hot")
        snap = sched.summary(now=t, hour=14)
        self.assertGreaterEqual(snap["hot"], 3)


class ZeroScrollFastPathTest(unittest.TestCase):
    def test_zero_scroll_when_first_screen_has_only_seen_posts(self):
        from ps5hunter.scraper import FBScraper

        wheel_calls = []

        class DummyMouse:
            @staticmethod
            def move(*a, **kw):
                pass

            @staticmethod
            def wheel(*a, **kw):
                wheel_calls.append(a)

        class DummyPage:
            url = "https://www.facebook.com/groups/12345/"
            mouse = DummyMouse()

            def goto(self, *a, **kw):
                pass

            def wait_for_selector(self, *a, **kw):
                pass

            def inner_text(self, *a, **kw):
                return "正常社團"

            def evaluate(self, script, *args):
                if isinstance(script, str) and "listing_title" in script:
                    return [
                        {"id": 0, "text": "舊置頂貼文內容測試", "author": "管理員", "pid": "1001", "age": "2天"},
                        {"id": 1, "text": "上一輪已經看過的舊貼文", "author": "賣家A", "pid": "1002", "age": "5分鐘"},
                    ]
                return None

        fb = FBScraper(Path("."))
        fb.page = DummyPage()
        fb._popups_dismissed = True
        fb._check_blocked = lambda page: None
        fb._dismiss_popups = lambda page: None
        fb._expand_see_more = lambda page, idx, text, expand_keywords=None: text

        seen_keys = {"12345_1001", "12345_1002"}
        posts = fb.scrape_group(
            "測試社團",
            "https://www.facebook.com/groups/12345/",
            max_posts=20,
            max_scrolls=5,
            is_seen=lambda k: k in seen_keys,
        )
        self.assertEqual(posts, [])
        # 首屏全都是已看過貼文（>=2 篇、0 篇新文）→ 必須 0 次捲頁！
        self.assertEqual(len(wheel_calls), 0)


if __name__ == "__main__":
    unittest.main()
