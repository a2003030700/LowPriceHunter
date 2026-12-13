"""跨品類真實貼文語料回歸測試（二手機車、二手汽車、二手電腦零件）：
源自 121 則台灣 Facebook 公開買賣社團真實貼文與 15 則硬體買賣版真實案例。
涵蓋：里程數、排氣量、電話號碼、2K/4K 解析度、DDR 頻率、新車牌價與改裝價值、
扣訂金尾款、月付與交車頭期誘餌、商品卡省略萬字／縮水百倍假價、權利車與營業車、
否定語境保護（非事故車／無泡水／沒有挖礦／非AB車）、商家附帶收購簽名檔不誤殺、
電競筆電與整機不拆賣隔離、多品項局部售出隔離、分段欄位與編號平行綁定。
"""

import unittest

from ps5hunter.generic import Rule, analyze_detail
from ps5hunter.prices import find_prices


def make_scooter_rule(min_price: int = 15000, max_price: int = 85000) -> Rule:
    return Rule(
        name="二手機車通用規則",
        keywords=[
            "JET SL", "JET SL+", "JET SR", "Jet SR", "DRG", "MMBCU", "曼巴",
            "勁戰四代", "勁戰六代", "四代", "水冷BWS", "BWS125", "KRV", "GT 125", "迪爵",
        ],
        require=["自售", "里程", "公里", "km", "出廠", "年份", "過戶", "看車", "試騎", "車種", "車款"],
        exclude=["權利車", "報廢", "零件車", "殺肉", "待註銷", "重大事故", "泡水", "泡水車", "事故車", "AB車"],
        accessory_exclude=[
            "排氣管", "砲管", "避震", "避震器", "前叉", "卡鉗", "碟盤", "傳動",
            "車殼", "坐墊", "座墊", "輪框", "鍛框", "鋁圈", "尾燈", "大燈", "襯套", "吊架", "拉桿", "車廂",
        ],
        ignore_numbers=["125", "155", "158", "180"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=80,
    )


def make_car_rule(min_price: int = 80000, max_price: int = 650000) -> Rule:
    return Rule(
        name="二手汽車通用規則",
        keywords=[
            "Altis", "ALTIS", "阿提斯", "Focus", "FOCUS", "RAV4", "rav4",
            "MAZDA 2", "CX3", "TIIDA", "Sentra", "Golf", "菱利", "GLC300", "E300", "RX450h",
        ],
        require=["萬", "自售", "里程", "公里", "km", "出廠", "年份", "原鈑件", "看車", "賞車"],
        exclude=[
            "權利車", "流當", "待註銷", "報廢", "零件車", "材料車", "殺肉",
            "重大事故", "事故車", "泡水", "泡水車", "營業車", "黃復銀", "計程車", "AB車",
        ],
        accessory_exclude=[
            "鋁圈", "輪框", "輪胎", "避震器", "卡鉗", "排氣管",
            "安卓機", "方向盤", "大燈", "尾燈", "保桿", "保險桿", "空力套件", "橫桿",
        ],
        ignore_numbers=["1500", "1600", "1800"],
        min_price=min_price,
        max_price=max_price,
        price_near_keyword=True,
        near_distance=100,
    )


def make_gpu_rule(min_price: int = 6000, max_price: int = 23000) -> Rule:
    return Rule(
        name="RTX 顯示卡",
        keywords=["RTX 4070", "4070", "4070Ti", "RTX 4060", "4060", "4060 Ti", "RTX 3080", "3080", "RTX 3060", "5060"],
        require=["RTX", "GeForce", "顯卡", "顯示卡", "8G", "12G", "16G"],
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


class PriceV3CrossCategoryTest(unittest.TestCase):
    def test_mileage_never_parsed_as_price(self):
        cases = [
            ("年份2023 車種：KRV TCS 180 價格：55000 里程22000", [55000]),
            ("售一手車 實跑35000公里 售25000元 誠可議", [25000]),
            ("2013 C250 跑9萬 一手女用車 里程9萬公里/ 售價：28萬", [280000]),
            ("自售2023/03出廠 Model Y p版 里程3萬7 全車原版件", []),
            ("【自售】Lexus RX450h 行駛里程：14.7萬公里 誠意出售價格可議", []),
            ("2024 Luxgen n7 純電 里程1W 售價68.8萬 0元交車", [688000]),
            ("SYM JET SL+158 公里數17745 售價88000$", [88000]),
            ("Only 4.7K KM 開價239.8", []),
        ]
        for text, expected in cases:
            non_orig = [h.amount for h in find_prices(text) if not h.is_original and not h.is_placeholder]
            self.assertEqual(non_orig, expected, f"Failed on: {text} -> {non_orig}")

    def test_phone_711_resolution_and_ddr_freq_filtered(self):
        # 手機號碼含連字號與全形「一」、7-11 賣貨便、全形運費 +38、全形金額 4200 元
        text1 = "售美光 BX 500 SATA SSD 2TB 健康度９７％ ４２００元 7-11賣貨便＋３８ 電話0912-345-678 / 0987一654一321"
        hits1 = [h.amount for h in find_prices(text1) if not h.is_original]
        self.assertEqual(hits1, [4200])

        # 2K / 2.5K / 4K 螢幕與行車紀錄器解析度不可當成 $2,000 / $4,000
        text2 = "華碩 ROG Strix RTX 4070 12G (保內 2K 順跑神卡) 16吋 2.5K (2560x1600) 240Hz 我用4K螢幕 前後4k+2k行車記錄器"
        self.assertEqual(find_prices(text2), [])

        # DDR4/DDR5 頻率、CL 時序、腳位不可當成價格
        text3 = "十銓 DDR5-6000 16GB CL38-46-46-76 欲售價格：NT$6,500 另有 D4-2400_3200 與 LGA 775"
        hits3 = [h.amount for h in find_prices(text3) if not h.is_original]
        self.assertEqual(hits3, [6500])

    def test_chinese_mixed_numeral_and_cross_unit_range(self):
        self.assertEqual([h.amount for h in find_prices("交易價格：四顆$一萬2000")], [12000])
        self.assertEqual([h.amount for h in find_prices("便宜賣兩萬五")], [25000])
        r_hits = find_prices("尋福斯 caddy 預算15至20萬")
        self.assertEqual([(h.low, h.upper) for h in r_hits], [(150000, 200000)])

    def test_deposit_balance_discount_monthly_and_modification_value_ignored(self):
        # 扣訂金後貨到付款尾款 6000 不可覆蓋真實售價 7500
        cpu_post = "我要賣 售價7500元 AMD R7-7800X3D 可面交-500 可開賣貨便 需付訂金1500元+65元運費 付完訂金運費 貨到付款就是6000元"
        clean_cpu = [h.amount for h in find_prices(cpu_post) if not h.is_original]
        self.assertEqual(clean_cpu, [7500])

        # 改裝保養「價值 XXXX 元」標記為 is_original，不當成整車售價
        scooter_post = "車種：Jet SR 125 售價：57800元 更換前後雙避震器總價值約 12000元 大保養價值 4600元 鍍膜，價值5000元"
        clean_sc = [h.amount for h in find_prices(scooter_post) if not h.is_original]
        self.assertEqual(clean_sc, [57800])

        # 新車牌價、銀行鑑價、無實車補貼、打卡現折、3500元可交車、月付7000
        car_post = (
            "2019年豐田ALTIS 1.8 新車牌價78萬 銀行鑑價35萬 售價：288000元不二價 "
            "（只要3500元可交車）月付只要7000 如無實車補貼2萬元 出示粉專現折$5000"
        )
        clean_car = [h.amount for h in find_prices(car_post) if not h.is_original]
        self.assertEqual(clean_car, [288000])


class ScooterCorpusTest(unittest.TestCase):
    def setUp(self):
        self.rule = make_scooter_rule()

    def test_true_positive_scooters_with_negated_defects_and_shop_services(self):
        # 1. 標題括號含「雙後避震器」且內文寫「非事故車、非泡水」與多筆改裝「價值」，應精準命中 57800
        d1 = analyze_detail(
            "1. 車種：Jet SR 125 ABS 版本\n3. 車輛年份：2021年\n4. 里程：21000公里\n5. 售價：57800元\n"
            "更換前後雙避震器，總價值約 12000元。保證非事故車、非泡水、無車禍。",
            self.rule,
            listing_title="Jet SR 125 ABS 版本\n(前後雙迴路BOSCH ABS+雙後避震器)\n(總價值約 12000元)",
            listing_price="NT$57,800",
        )
        self.assertTrue(d1["matched"], d1)
        self.assertEqual(d1["price"], 57800)

        # 2. 車行文末附「二手車收購」服務項目且含「無卡分期」，不應被誤殺為收購文或非出售文
        d2 = analyze_detail(
            "SYM GT 125 (銀黑）\n年份：2019年\n里程：24304km\n二手優惠價：17000元（可車換車）\n"
            "無卡分期、信用卡分期皆可\n服務項目：Gogoro鏈條保養\nGogoro二手車收購",
            self.rule,
            listing_title="SYM GT 125 (銀黑）",
            listing_price="NT$17,000",
        )
        self.assertTrue(d2["matched"], d2)
        self.assertEqual(d2["price"], 17000)
        self.assertIn("無卡分期", d2["risk_words"])

        # 3. 商品卡填縮水百倍誘餌 NT$400、正文寫價格：40000，應採用正文 40000（若設上限 30000 絕不可退回命中 $400）
        d3 = analyze_detail(
            "年份：2018\n車種：勁戰四代\n價格：40000\n實車在店",
            self.rule,
            listing_title="勁戰四代",
            listing_price="NT$400",
        )
        self.assertTrue(d3["matched"], d3)
        self.assertEqual(d3["price"], 40000)

        low_rule = make_scooter_rule(min_price=0, max_price=30000)
        d3_low = analyze_detail(
            "年份：2018\n車種：勁戰四代\n價格：40000\n實車在店",
            low_rule,
            listing_title="勁戰四代",
            listing_price="NT$400",
        )
        self.assertFalse(d3_low["matched"], d3_low)
        self.assertEqual(d3_low["price"], 40000)

        # 4. 寫「非 AB 車」不應觸發 AB車 排除詞
        d4 = analyze_detail(
            "【售車】SYM JET SL+ 158 #9851\n出廠：2024.04\n里程：約 222XX km\n售價：78000\n無事故、無泡水、非 AB 車",
            self.rule,
        )
        self.assertTrue(d4["matched"], d4)
        self.assertEqual(d4["price"], 78000)

    def test_false_positive_scooter_parts_wtb_and_salvage_rejected(self):
        # 1. 無正文純商品卡標題徵求文
        d_wtb = analyze_detail("", self.rule, listing_title="收 三代240用合格管", listing_price="免費")
        self.assertFalse(d_wtb["matched"], d_wtb)
        self.assertEqual(d_wtb["reason"], "收購/徵求文")

        # 2. 賣全車原廠車殼 $35,000（即使落在機車預算內，主體為車殼必須排除）
        d_shell = analyze_detail(
            "售 四代全車原廠車殼（不含內裝） 沒摔過 25000台中自取",
            self.rule,
            listing_title="售 四代全車原廠車殼",
            listing_price="NT$25,000",
        )
        self.assertFalse(d_shell["matched"], d_shell)

        # 3. 跨行條列「適用車種：DRG / MMBCU / SL」的改裝襯套與排氣管
        d_pipe = analyze_detail(
            "合格排氣管 優惠出清！\n《章魚280黑金合格砲管》\n金額：$19000\n對應：FK16WC\n車種：JET SL 158",
            self.rule,
        )
        self.assertFalse(d_pipe["matched"], d_pipe)

        d_mount = analyze_detail(
            "萬泓 MMBCU 軸承式引擎襯套組________18000元\n適用車種\nDRG158\nMMBCU 黑曼巴\nJET SL",
            self.rule,
        )
        self.assertFalse(d_mount["matched"], d_mount)

        # 4. 全車殺肉場與佔位價 $666,666
        d_salvage = analyze_detail("一代全車殺肉，需求部位請私訊 四代零件最低$100起", self.rule)
        self.assertFalse(d_salvage["matched"], d_salvage)

        d_666 = analyze_detail(
            "惜售不急售 整車售不拆 勁戰六代 出廠2022 騎不5000",
            self.rule,
            listing_title="自售勁戰六代",
            listing_price="NT$666,666",
        )
        self.assertFalse(d_666["matched"], d_666)


class CarCorpusTest(unittest.TestCase):
    def setUp(self):
        self.rule = make_car_rule()

    def test_true_positive_cars_and_abbreviated_card_recovery(self):
        # 1. 文案含行銷問句「想用十幾萬的預算買一台代步車嗎？」不應誤殺為徵求文
        d1 = analyze_detail(
            "2011 MAZDA 2 1.5 頂級型｜僅跑8.8萬公里\n"
            "想用十幾萬的預算買一台日本原裝進口的代步車嗎？\n"
            "• 行駛里程：僅跑 8.8 萬公里\n• 預售價格：15.8 萬（誠意購買可談）\n• 無重大事故、無泡水、非營業車",
            self.rule,
            listing_title="2011 MAZDA 2 1.5 頂級型",
            listing_price="NT$158,000",
        )
        self.assertTrue(d1["matched"], d1)
        self.assertEqual(d1["price"], 158000)

        # 2. 商品卡填縮水價 NT$298，內文寫「開價29.8萬 如有需換車斗可以協助處理」，應精準抓 298,000
        d2 = analyze_detail(
            "2022年 菱利 A190\n里程3萬公里 車輛正常\n開價29.8萬 如有需換車斗可以協助處理",
            self.rule,
            listing_title="2022年 菱利",
            listing_price="NT$298",
        )
        self.assertTrue(d2["matched"], d2)
        self.assertEqual(d2["price"], 298000)

        # 3. 第二行車況寫「除前保桿更換過，其餘原鈑件」且末段寫「可加價4500增加橫桿」，不應誤判為賣保桿或抓 4500
        d3 = analyze_detail(
            "「自售」油電四驅 RAV4\n除前保桿更換過，其餘原鈑件\n"
            "2020 年式 Toyota RAV4 2.5 Hybrid\n售價｜65萬\n里程｜約9萬7千公里\n或可加價4500增加橫桿",
            self.rule,
        )
        self.assertTrue(d3["matched"], d3)
        self.assertEqual(d3["price"], 650000)

    def test_false_positive_cars_bait_rights_car_taxi_and_wheels_rejected(self):
        # 1. 商品卡標 NT$23（省略萬字逼私訊，即使 min_price=0 亦必須識破攔截）
        zero_min_rule = make_car_rule(min_price=0, max_price=650000)
        d_bait23 = analyze_detail(
            "「出售」2024 GLC300 SUV 4-Matic\n年份：2024\n里程：41,xxx公里\n賞車地點：新北泰山",
            zero_min_rule,
            listing_title="2024 Benz GLC300 SUV",
            listing_price="NT$23",
        )
        self.assertFalse(d_bait23["matched"], d_bait23)

        # 2. 商品卡標 NT$3,500 且標題寫「月繳免3500」（月付誘餌卡）
        d_monthly = analyze_detail(
            "月繳免3500！協助全額貸款 實車實價 里程每年跑不到5000km",
            zero_min_rule,
            listing_title="「月繳免3500」2014 Focus 2.0",
            listing_price="NT$3,500",
        )
        self.assertFalse(d_monthly["matched"], d_monthly)

        # 3. 商品卡標 NT$268、正文開價 273 萬（超出上限 65 萬，絕不可退回採用卡片 NT$268）
        d_e300 = analyze_detail(
            "2024年Benz W214 E300 AMG\n里程僅1萬km 全車原鈑件\n內外如新 配備滿滿 開價273萬(誠可議)",
            zero_min_rule,
            listing_title="2024 Mercedes-Benz e300 amg",
            listing_price="NT$268",
        )
        self.assertFalse(d_e300["matched"], d_e300)
        self.assertEqual(d_e300["price"], 2730000)

        # 4. 權利車（市價 3 折假便宜）、黃復銀（計程車轉自用）、原廠鋁圈輪胎組、尋車文
        d_rights = analyze_detail("售 權利車\n豐田.阿提斯. 灰. 2023年. $23萬\n原鈑件 里程2萬公里", self.rule)
        self.assertFalse(d_rights["matched"], d_rights)

        d_taxi = analyze_detail(
            "售 2017 ALTIS 經典版 公里數5490km 原鈑件 (不在乎黃復銀的再約看車) 售價.$268000",
            self.rule,
        )
        self.assertFalse(d_taxi["matched"], d_taxi)

        d_wheel = analyze_detail(
            "刊登期間：售出為止\n品牌名稱：GR ALTIS 原廠鋁圈\n26年新車5000公里換下\n交易價格：四顆$一萬2000",
            zero_min_rule,
        )
        self.assertFalse(d_wheel["matched"], d_wheel)

        d_seek = analyze_detail("尋13~17福斯 Focus 2.0 里程10萬內 預算15至20萬", self.rule)
        self.assertFalse(d_seek["matched"], d_seek)
        self.assertEqual(d_seek["reason"], "收購/徵求文")


class PcPartsCorpusTest(unittest.TestCase):
    def test_gpu_excludes_gaming_laptops_full_rig_and_faulty_cards(self):
        gpu_rule = make_gpu_rule()

        # 1. 電競筆電搭載 RTX 4060 / 4070（價格 $19,900 落在桌機 4070 區間內，必須精準識別主體為電競筆電排除）
        d_laptop = analyze_detail(
            "【出售】高效能 RTX 4060 電競筆電\n【價格】NT$ 19900\n• 獨立顯卡：NVIDIA GeForce RTX 4060 Laptop GPU 8GB",
            gpu_rule,
            listing_title="【出售】高效能 RTX 4060 電競筆電 acer",
            listing_price="NT$19,900",
        )
        self.assertFalse(d_laptop["matched"], d_laptop)
        self.assertIn("電競筆電", d_laptop["reason"])

        # 2. 「換新機 整機出售不拆賣」不應被升級動機遮蔽吞掉排除詞（且寫「沒有挖礦」不應誤觸挖礦排除，而是被整機不拆賣擋下）
        d_rig = analyze_detail(
            "換新機 整機出售不拆賣\n沒有保固但沒有挖礦\nCPU: I7-12700\n顯示卡: EVGA RTX FTW3 Ultra 3080-12G",
            gpu_rule,
            listing_title="I7-12700 +3080",
            listing_price="NT$21,500",
        )
        self.assertFalse(d_rig["matched"], d_rig)
        self.assertIn("整機出售不拆", d_rig["reason"])

        # 3. 故障壞卡（含「售出後不保固、不退換貨」）應被「壞卡／故障」排除
        d_dead = analyze_detail(
            "【售／壞卡】技嘉 GeForce RTX 3060 GAMING OC 12G 顯示卡\n此為故障壞卡（讀不到卡）售出後不保固、不退換貨 售價：NT$ 8000",
            gpu_rule,
        )
        self.assertFalse(d_dead["matched"], d_dead)

        # 4. 正常單賣顯卡（寫「無挖礦、無故障」受否定語境保護，且內文「2K 順跑」不誤判為 $2,000）
        d_ok = analyze_detail(
            "顯卡型號：GIGABYTE RTX 4060 Ti eagle OC 8G\n售價：11000元\n狀況：功能正常，無挖礦、無故障，2K 順跑神卡",
            gpu_rule,
        )
        self.assertTrue(d_ok["matched"], d_ok)
        self.assertEqual(d_ok["price"], 11000)

    def test_multi_item_partial_sold_block_fields_and_numbered_pairs(self):
        cpu_rule = make_cpu_mb_rule()
        gpu_rule = make_gpu_rule()

        # 1. 半套電腦貼文：處理器+主機板+記憶體合售 10500（在售），顯示卡 5060 10500（售出）
        partial_post = (
            "售半套電腦\n"
            "處理器i5 14400f 使用不到半年\n"
            "主機版 Msi b760m d4\n"
            "電供 Msi銅牌 650w 未註冊900元\n"
            "顯卡 Msi RTX 5060 8G 未註冊\n"
            "台南面交 處理器主機板記憶體合售10500\n"
            "顯示卡 10500（售出） 可以賣貨便"
        )
        # 查 CPU 半套 -> 應隔離已售出的顯卡行，精準命中 10500！
        d_cpu = analyze_detail(partial_post, cpu_rule)
        self.assertTrue(d_cpu["matched"], d_cpu)
        self.assertEqual(d_cpu["price"], 10500)
        # 查 RTX 5060 顯卡 -> 因為顯卡價格行標了（售出），不可誤抓電供 900 元或 CPU 合售 10500 元！
        d_gpu = analyze_detail(partial_post, gpu_rule)
        self.assertFalse(d_gpu["matched"], d_gpu)

        # 2. 多品項「品名行 + 獨立價格行」分段清單：1. B650 主機板 $4500 / 2. 9950X CPU $20350
        block_post = (
            "售\n"
            "1.主機板ASUS ROG Strix B650-A Gaming WiFi\n"
            "價格：4500元\n"
            "2.AMD Ryzen 9-9950X 4.3GHz 16核心CPU\n"
            "價格：20350元(全新未拆封)\n"
            "3.威剛64GB D5-5600\n"
            "價格：32000元"
        )
        # 若只找 9950X（預算上限 18000），絕不可跨段誤抓第 1 段 B650 主機板的 4500 元！
        only_9950_rule = Rule(
            name="9950X",
            keywords=["9950X"],
            require=["AMD", "Ryzen", "CPU"],
            min_price=8000,
            max_price=18000,
        )
        d_9950 = analyze_detail(block_post, only_9950_rule)
        self.assertFalse(d_9950["matched"], d_9950)
        self.assertEqual(d_9950["price"], 20350)

        # 3. 價目表導引線「......7500」與同篇其他項目「暫售」隔離
        leader_post = (
            "出清多餘零件\n"
            "R5 3600+散熱器.......暫售\n"
            "R9-7900x(原盒還在)....................7500\n"
            "威剛 DDR5 6000 16gb*2.......暫售"
        )
        d_7900 = analyze_detail(leader_post, cpu_rule)
        self.assertTrue(d_7900["matched"], d_7900)
        self.assertEqual(d_7900["price"], 7500)

        # 4. PTT (1)(2)(3) 編號平行對照 + 8gx2 容量詞界
        numbered_post = (
            "◎硬體型號：(1)SanDisk Extreme PRO 480GB\n"
            "            (2)Intel SSD 545s 1TB\n"
            "            (3)金士頓 DDR4 3200 8gx2\n"
            "◎欲售價格：(1)1400\n"
            "            (2)2500\n"
            "            (3)1100"
        )
        ram_only_rule = Rule(
            name="DDR4 8Gx2",
            keywords=["DDR4"],
            require=["8G"],
            min_price=900,
            max_price=1300,
        )
        d_num = analyze_detail(numbered_post, ram_only_rule)
        self.assertTrue(d_num["matched"], d_num)
        self.assertEqual(d_num["price"], 11000 if False else 1100)
        self.assertEqual(d_num["price_source"], "numbered_pair")


if __name__ == "__main__":
    unittest.main()
