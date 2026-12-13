"""3C 產品與電腦零件真實貼文語料回歸測試（v1.7.0 專業版）：
涵蓋優先順序：
1. 二手電腦零件（顯卡／CPU／主機板／RAM／SSD）：電競筆電與整機不拆隔離、壞卡／礦卡、
   2K/4K 解析度、DDR 頻率與 CL 時序、多品項局部售出隔離、分段欄位與 PTT 編號平行綁定、
   扣訂金尾款、板規多段編號（2-7-2-B）不誤當區間價。
2. 二手桌機與筆電（組裝電競主機／電競筆電／MacBook）：16+512 規格、電池循環與瓦時、
   準系統雙價位區塊、單賣筆電包／變壓器／空機殼隔離、抽獎獲得全新轉售不誤殺。
3. 二手手機與平板（iPhone／iPad／安卓旗艦機）：[售價] 換行裸價與多行價目、裸容量 128/256/512、
   12/256 規格、電池健康度／循環次數、IMEI 15 碼、通訊行門號／資費／攜碼／月付誘餌、
   單賣保護殼／Apple Pencil／巧控鍵盤隔離、無烙印／無綠線／無拆修／非卡貼否定語境保護。
"""

import unittest

from ps5hunter.generic import Rule, analyze_detail
from ps5hunter.prices import find_prices


def make_gpu_rule(min_price: int = 6000, max_price: int = 23000) -> Rule:
    return Rule(
        name="RTX 顯示卡",
        keywords=["RTX 4070", "4070", "4070Ti", "RTX 4060", "4060", "4060 Ti", "RTX 3080", "3080", "RTX 3060", "5060", "5060Ti"],
        require=["RTX", "GeForce", "顯卡", "顯示卡", "8G", "12G", "16G", "16GB", "ASUS", "MSI", "GIGABYTE"],
        exclude=["整機出售不拆", "整機不拆", "不拆賣", "故障", "壞卡", "讀不到卡", "破圖", "花屏", "挖礦", "礦卡", "空盒"],
        accessory_exclude=[
            "電競筆電", "筆電", "筆記型電腦", "Laptop", "MacBook", "迷你電腦", "Mini PC",
            "整機", "套裝機", "輕遊戲主機", "遊戲電腦主機", "支架", "轉接線", "水冷頭", "水冷", "電源供應器", "電供",
        ],
        ignore_numbers=["3060", "3080", "4060", "4070", "5060"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=70,
    )


def make_cpu_mb_rule(min_price: int = 2500, max_price: int = 16500) -> Rule:
    return Rule(
        name="CPU與主機板",
        keywords=["7800X3D", "9800X3D", "9900X3D", "9950X", "7900x", "7500F", "14400f", "B650", "b650-e"],
        require=["AMD", "Ryzen", "R5", "R7", "R9", "INTEL", "i5", "i7", "CPU", "處理器", "主機板", "主板", "Tray", "盒裝"],
        exclude=["整機出售不拆", "不拆賣", "故障", "歪針", "壞"],
        accessory_exclude=["電競筆電", "筆電", "Laptop", "迷你電腦", "Mini PC", "輕遊戲主機", "遊戲電腦主機"],
        ignore_numbers=["7800", "7900", "9800", "9900", "9950", "14400", "650"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=70,
    )


def make_laptop_rule(min_price: int = 9000, max_price: int = 40000) -> Rule:
    return Rule(
        name="二手筆電",
        keywords=["電競筆電", "筆電", "ROG", "Zephyrus", "ThinkPad", "MacBook Air", "MacBook Pro"],
        require=["筆電", "Laptop", "MacBook", "14吋", "15.6吋", "16吋", "M2", "M3", "M4", "RTX", "16G", "32G"],
        exclude=["故障", "無法開機", "零件機", "螢幕破裂", "MDM", "空盒"],
        accessory_exclude=["筆電包", "內膽包", "散熱墊", "變壓器", "充電器", "保護殼", "保護貼", "鍵盤膜"],
        ignore_numbers=["4060", "4070", "16", "32", "256", "512"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=80,
    )


def make_iphone_rule(min_price: int = 12000, max_price: int = 35000) -> Rule:
    return Rule(
        name="iPhone Pro 系列",
        keywords=["iPhone 15 Pro", "iPhone 16 Pro", "iPhone 16 pro", "iPhone 18 Pro Max"],
        require=["128G", "256G", "512G", "128GB", "256GB", "512GB", "電池健康度", "健康度", "空機", "Pro"],
        exclude=["零件機", "無法開機", "ID鎖", "卡貼", "美版卡貼", "螢幕破裂", "綠線", "無面容", "空盒"],
        accessory_exclude=["保護殼", "手機殼", "保護貼", "玻璃貼", "鏡頭貼", "充電頭", "充電線"],
        ignore_numbers=["128", "256", "512", "1024"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=70,
    )


def make_ipad_rule(min_price: int = 6000, max_price: int = 30000) -> Rule:
    return Rule(
        name="iPad 平板",
        keywords=["iPad Air", "iPad Pro", "iPad mini", "iPad"],
        require=["64G", "128G", "256G", "512G", "WiFi", "Wi-Fi", "M1", "M2", "M3", "M4", "吋"],
        exclude=["零件機", "無法開機", "ID鎖", "MDM", "螢幕破裂", "空盒"],
        accessory_exclude=["Apple Pencil", "觸控筆", "巧控鍵盤", "鍵盤保護殼", "保護套", "保護殼", "保護貼", "類紙膜"],
        ignore_numbers=["64", "128", "256", "512", "11", "12", "13"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=75,
    )


def make_android_rule(min_price: int = 8000, max_price: int = 32000) -> Rule:
    return Rule(
        name="安卓旗艦手機",
        keywords=["S24 Ultra", "S25 Ultra", "Pixel 9 Pro", "小米 14 Ultra", "ROG Phone 8"],
        require=["128G", "256G", "512G", "12G", "16G", "空機", "公司貨", "Ultra", "Pro", "Phone"],
        exclude=["零件機", "無法開機", "螢幕破裂", "綠線", "粉線", "嚴重烙印", "空盒"],
        accessory_exclude=["保護殼", "手機殼", "保護貼", "玻璃貼", "充電頭", "充電線", "風扇", "散熱器"],
        ignore_numbers=["128", "256", "512", "1024"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=70,
    )


class PriceV4ThreeCTest(unittest.TestCase):
    def test_phone_711_resolution_ddr_and_rule_code_filtered(self):
        # 手機號碼含連字號與全形「一」、7-11 賣貨便、全形運費 +38、全形金額 4200 元
        text1 = "售美光 BX 500 SATA SSD 2TB 健康度９７％ ４２００元 7-11賣貨便＋３８ 電話0912-345-678 / 0987一654一321"
        hits1 = [h.amount for h in find_prices(text1) if not h.is_original]
        self.assertEqual(hits1, [4200])

        # 2K / 2.5K / 4K 螢幕解析度不可當成 $2,000 / $4,000
        text2 = "華碩 ROG Strix RTX 4070 12G (保內 2K 順跑神卡) 16吋 2.5K (2560x1600) 240Hz 我用4K螢幕"
        self.assertEqual(find_prices(text2), [])

        # DDR4/DDR5 頻率、CL 時序、腳位不可當成價格
        text3 = "十銓 DDR5-6000 16GB CL38-46-46-76 欲售價格：NT$6,500 另有 D4-2400_3200 與 LGA 1700"
        hits3 = [h.amount for h in find_prices(text3) if not h.is_original]
        self.assertEqual(hits3, [6500])

        # PTT 板規多段編號 2-7-2-B 不可誤當區間價 2~7
        text4 = "◎硬體型號：ASUS DUAL 5060Ti 16GB\n◎欲售價格：\n$22500\n◎售價依據（板規 2-7-2-B 綑綁銷售品）"
        hits4 = [h.amount for h in find_prices(text4) if not h.is_original]
        self.assertEqual(hits4, [22500])

    def test_mobile_battery_cycle_storage_ram_rom_imei_and_carrier_bait_filtered(self):
        # 電池健康度、循環次數、裸容量 256、IMEI 15 碼皆不可當價格
        text1 = (
            "售 iPhone 15 Pro 256 原色鈦金屬 電池健康度89 循環次數185次 "
            "IMEI 351234567890123 售價 21500元"
        )
        hits1 = [h.amount for h in find_prices(text1) if not h.is_original]
        self.assertEqual(hits1, [21500])

        # RAM/ROM 組合（12/256、16+512）與電量 5000mAh 不可當價格
        text2 = "售 Samsung S24 Ultra 12/256 鈦灰 電量5000mAh 官網價43900 現售 22800"
        hits2 = [h.amount for h in find_prices(text2) if not h.is_original]
        self.assertEqual(hits2, [22800])

        # 通訊行門號／資費／攜碼／月付誘餌價不可當空機價
        text3 = "iPhone 16 Pro 256G 搭配 1399月租方案 攜碼價 5990 續約折 3000 分24期每期 1299 舊換新折 8000"
        hits3 = [h.amount for h in find_prices(text3) if not h.is_original]
        self.assertEqual(hits3, [])

    def test_price_section_multiline_and_bare_price_line_parsed(self):
        # PTT MacShop 常見 [售價]\n18000 獨立純數字行
        macshop_post = "[型號]\niPhone 16 pro\n\n[規格]\n256GB，電池健康度89%\n\n[售價]\n18000\n\n[交易方式/地點]\n桃園面交"
        hits = [h.amount for h in find_prices(macshop_post) if not h.is_original]
        self.assertEqual(hits, [18000])

        # PTT 售價區塊多行裸價（第 2 行 13500 與 51,000 皆須命中）
        msi_post = "◎欲售價格： (沒有明確價格=水桶)\n11500 (不含RAM, 不含SSD)\n13500 (不含RAM, 含SSD)\n◎品樣狀況：原價17900"
        hits_msi = [h.amount for h in find_prices(msi_post) if not h.is_original]
        self.assertEqual(hits_msi, [11500, 13500])

        multi_ip = "[售價]\niPhone 18 Pro Max 256GB: 44,500\niPhone 18 Pro Max 512GB: 51,000\n\n[交易方式/地點]\n台南面交"
        hits_ip = [h.amount for h in find_prices(multi_ip) if not h.is_original]
        self.assertEqual(hits_ip, [44500, 51000])

    def test_chinese_mixed_numeral_and_deposit_balance_ignored(self):
        self.assertEqual([h.amount for h in find_prices("交易價格：一組$一萬2000")], [12000])
        self.assertEqual([h.amount for h in find_prices("便宜賣兩萬五")], [25000])
        cpu_post = "我要賣 售價7500元 AMD R7-7800X3D 可面交-500 可開賣貨便 需付訂金1500元+65元運費 付完訂金運費 貨到付款就是6000元"
        clean_cpu = [h.amount for h in find_prices(cpu_post) if not h.is_original]
        self.assertEqual(clean_cpu, [7500])


class PcPartsAndLaptopCorpusTest(unittest.TestCase):
    def test_gpu_excludes_gaming_laptops_full_rig_and_faulty_cards(self):
        gpu_rule = make_gpu_rule()

        # 1. 電競筆電搭載 RTX 4060（價格落在桌機顯卡區間，須識別主體為電競筆電排除）
        d_laptop = analyze_detail(
            "【出售】高效能 RTX 4060 電競筆電\n【價格】NT$ 19900\n• 獨立顯卡：NVIDIA GeForce RTX 4060 Laptop GPU 8GB",
            gpu_rule,
            listing_title="【出售】高效能 RTX 4060 電競筆電 acer",
            listing_price="NT$19,900",
        )
        self.assertFalse(d_laptop["matched"], d_laptop)
        self.assertIn("電競筆電", d_laptop["reason"])

        # 2. 整機出售不拆賣
        d_rig = analyze_detail(
            "換新機 整機出售不拆賣\n沒有保固但沒有挖礦\nCPU: I7-12700\n顯示卡: EVGA RTX FTW3 Ultra 3080-12G",
            gpu_rule,
            listing_title="I7-12700 +3080",
            listing_price="NT$21,500",
        )
        self.assertFalse(d_rig["matched"], d_rig)
        self.assertIn("整機出售不拆", d_rig["reason"])

        # 3. 故障壞卡
        d_dead = analyze_detail(
            "【售／壞卡】技嘉 GeForce RTX 3060 GAMING OC 12G 顯示卡\n此為故障壞卡（讀不到卡）售出後不保固、不退換貨 售價：NT$ 8000",
            gpu_rule,
        )
        self.assertFalse(d_dead["matched"], d_dead)

        # 4. 正常單賣顯卡（無挖礦、無故障受否定語境保護）
        d_ok = analyze_detail(
            "顯卡型號：GIGABYTE RTX 4060 Ti eagle OC 8G\n售價：11000元\n狀況：功能正常，無挖礦、無故障，2K 順跑神卡",
            gpu_rule,
        )
        self.assertTrue(d_ok["matched"], d_ok)
        self.assertEqual(d_ok["price"], 11000)

    def test_multi_item_partial_sold_block_fields_and_numbered_pairs(self):
        cpu_rule = make_cpu_mb_rule()
        gpu_rule = make_gpu_rule()

        partial_post = (
            "售半套電腦\n"
            "處理器i5 14400f 使用不到半年\n"
            "主機版 Msi b760m d4\n"
            "電供 Msi銅牌 650w 未註冊900元\n"
            "顯卡 Msi RTX 5060 8G 未註冊\n"
            "台南面交 處理器主機板記憶體合售10500\n"
            "顯示卡 10500（售出） 可以賣貨便"
        )
        d_cpu = analyze_detail(partial_post, cpu_rule)
        self.assertTrue(d_cpu["matched"], d_cpu)
        self.assertEqual(d_cpu["price"], 10500)
        d_gpu = analyze_detail(partial_post, gpu_rule)
        self.assertFalse(d_gpu["matched"], d_gpu)

        block_post = (
            "售\n"
            "1.主機板ASUS ROG Strix B650-A Gaming WiFi\n"
            "價格：4500元\n"
            "2.AMD Ryzen 9-9950X 4.3GHz 16核心CPU\n"
            "價格：20350元(全新未拆封)\n"
            "3.威剛64GB D5-5600\n"
            "價格：32000元"
        )
        only_9950_rule = Rule(name="9950X", keywords=["9950X"], require=["AMD", "Ryzen", "CPU"], min_price=8000, max_price=18000)
        d_9950 = analyze_detail(block_post, only_9950_rule)
        self.assertFalse(d_9950["matched"], d_9950)
        self.assertEqual(d_9950["price"], 20350)

        leader_post = (
            "出清多餘零件\n"
            "R5 3600+散熱器.......暫售\n"
            "R9-7900x(原盒還在)....................7500\n"
            "威剛 DDR5 6000 16gb*2.......暫售"
        )
        d_7900 = analyze_detail(leader_post, cpu_rule)
        self.assertTrue(d_7900["matched"], d_7900)
        self.assertEqual(d_7900["price"], 7500)

        numbered_post = (
            "◎硬體型號：(1)SanDisk Extreme PRO 480GB\n"
            "            (2)Intel SSD 545s 1TB\n"
            "            (3)金士頓 DDR4 3200 8gx2\n"
            "◎欲售價格：(1)1400\n"
            "            (2)2500\n"
            "            (3)1100"
        )
        ram_only_rule = Rule(name="DDR4 8Gx2", keywords=["DDR4"], require=["8G"], min_price=900, max_price=1300)
        d_num = analyze_detail(numbered_post, ram_only_rule)
        self.assertTrue(d_num["matched"], d_num)
        self.assertEqual(d_num["price"], 1100)
        self.assertEqual(d_num["price_source"], "numbered_pair")

    def test_laptop_true_positive_prize_resale_and_accessory_exclusion(self):
        laptop_rule = make_laptop_rule()

        # 1. 尾牙抽獎獲得全新 MacBook Air M3（含附件變壓器與保護殼），絕不可被「抽獎」或「變壓器」誤殺
        d_mac = analyze_detail(
            "[型號] MacBook Air M3 13吋 16+512 午夜色\n"
            "[保固] 全新未拆，公司抽獎獲得\n"
            "[配件] 原廠變壓器與充電線\n"
            "[售價]\n29500",
            laptop_rule,
        )
        self.assertTrue(d_mac["matched"], d_mac)
        self.assertEqual(d_mac["price"], 29500)

        # 2. 單賣筆電原廠變壓器（主體為變壓器，必須排除）
        d_charger = analyze_detail(
            "售 ROG Zephyrus 16吋 電競筆電 專用 240W 原廠變壓器 售價 12000元",
            laptop_rule,
        )
        self.assertFalse(d_charger["matched"], d_charger)


class MobileAndTabletCorpusTest(unittest.TestCase):
    def test_iphone_true_positive_negated_defects_and_traps(self):
        rule = make_iphone_rule()

        # 1. PTT MacShop 實戰格式：[售價]\n18000，附保護殼與保護貼，全機無拆修、非卡貼、無綠線
        d1 = analyze_detail(
            "[型號]\niPhone 16 pro\n[規格]\n256GB，電池健康度89%，全機無拆修、非卡貼、螢幕無綠線\n"
            "[盒裝配件]\n原廠盒裝，附手機殼與玻璃貼\n[售價]\n18000\n[交易方式/地點]\n桃園面交",
            rule,
            listing_title="[販售] 桃園 iPhone 16 pro 256G 原鈦色",
        )
        self.assertTrue(d1["matched"], d1)
        self.assertEqual(d1["price"], 18000)

        # 2. 單賣手機殼（適用 iPhone 16 Pro）必須排除
        d_case = analyze_detail(
            "售 原廠 MagSafe 矽膠手機殼（適用 iPhone 16 Pro 256G 空機）售價 12500",
            rule,
        )
        self.assertFalse(d_case["matched"], d_case)

        # 3. 美版卡貼機／ID 鎖／通訊行月租誘餌必須排除
        d_lock = analyze_detail(
            "售 iPhone 15 Pro 256G 美版卡貼 電池健康度92% 售價 16000",
            rule,
        )
        self.assertFalse(d_lock["matched"], d_lock)

        d_carrier = analyze_detail(
            "iPhone 16 Pro 256G 空機 搭配月租1399資費 攜碼價 15900",
            rule,
            listing_title="iPhone 16 Pro 256G",
            listing_price="NT$1,399",
        )
        self.assertFalse(d_carrier["matched"], d_carrier)

    def test_ipad_and_android_corpus(self):
        ipad_rule = make_ipad_rule()
        android_rule = make_android_rule()

        # 1. iPad Air M2 附贈 Apple Pencil（主體是 iPad，不應被附件觸控筆誤殺）
        d_ipad = analyze_detail(
            "售 iPad Air M2 11吋 128 WiFi 太空灰 附 Apple Pencil Pro 與保護套\n"
            "電池健康度100% 循環次數12次 售價：17500元",
            ipad_rule,
        )
        self.assertTrue(d_ipad["matched"], d_ipad)
        self.assertEqual(d_ipad["price"], 17500)

        # 2. 單賣 iPad Pro 巧控鍵盤（必須排除）
        d_kb = analyze_detail(
            "售 Apple 原廠 11吋 巧控鍵盤（適用 iPad Pro M4 256G WiFi）售價 6500元",
            ipad_rule,
        )
        self.assertFalse(d_kb["matched"], d_kb)

        # 3. 安卓旗艦 S24 Ultra 12/256（螢幕無烙印、無綠線受否定語境保護）
        d_s24 = analyze_detail(
            "【自售】Samsung S24 Ultra 12/256 鈦黑 台灣公司貨\n"
            "螢幕無烙印、無綠線、功能正常，附兩個手機殼\n售價：21500元",
            android_rule,
        )
        self.assertTrue(d_s24["matched"], d_s24)
        self.assertEqual(d_s24["price"], 21500)

        # 4. 安卓螢幕有綠線（真瑕疵須排除）
        d_green = analyze_detail(
            "【自售】Samsung S24 Ultra 256G 台灣公司貨 螢幕有一條綠線不影響使用 售價：12000元",
            android_rule,
        )
        self.assertFalse(d_green["matched"], d_green)


if __name__ == "__main__":
    unittest.main()
