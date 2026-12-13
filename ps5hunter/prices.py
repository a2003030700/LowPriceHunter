"""價格解析 v3（跨品類通用終極版）：
支援貨幣前後綴、元/塊、萬/千/k/w、中文混合數詞（如 $一萬2000）、跨單位區間價（如 15至20萬）、
箭頭降價、外幣與佔位假價偵測；並針對汽機車（里程數、排氣量、馬力、新車牌價、銀行鑑價、月付/交車誘餌）
及電腦硬體（2K/4K 解析度、DDR 頻率、腳位、GPU/CPU 裸型號、賣貨便運費、扣訂金尾款）做精準防誤判。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# 1:1 等長全形轉半形映射表（絕不改變字串長度，確保 pos 與 span 與原始文字 100% 對齊）
_FULLWIDTH_TRANSLATION = str.maketrans(
    "０１２３４５６７８９＄＋－～．／（）：，",
    "0123456789$+-~./():,",
)

_CN_NUM_MAP = {
    "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

# 支援標準千分位、4 位錯位逗號（如 3,6000，但不吃 1,2,3 單碼清單）、小數，以及後接萬/千的中文數詞
_AMOUNT = r"(?:\d{1,4}(?:,\d{3,4})+|\d+(?:\.\d+)?|[一二兩三四五六七八九十]{1,2}(?=\s*[萬万千]))"
_UNIT = r"(?:萬|万|千|[kKwW])"
_CUR = r"(?:NT\s*\$|NTD|TWD|台幣|新台幣|\$)"
_SUB = r"(?:\d{1,4}|[一二兩三四五六七八九])"

_SINGLE_RE = re.compile(
    r"(?:(?P<cur>" + _CUR + r")\s*)?"
    r"(?P<num>" + _AMOUNT + r")"
    r"(?:\s*(?P<unit>" + _UNIT + r")(?P<sub>" + _SUB + r")?)?"
    r"(?:\s*(?P<suffix>元|塊|圓|台幣|新台幣|TWD|NTD|NT\$|\$(?!\s*\d)))?",
    re.IGNORECASE,
)

# 預先佔位排除區間（電話號碼、7-11 超商、日期、時間、記憶體時序、解析度乘號、輪胎規格、物件編號、條列序號）
_PRE_OCCUPIED_PATTERNS = [
    re.compile(r"(?<!\d)09\d{2}[-\s一─—]?\d{3}[-\s一─—]?\d{3}(?!\d)"),
    re.compile(r"(?<!\d)0(?:[-\s]\d){8,9}(?!\d)"),
    re.compile(r"(?<!\d)0[2-8]-\d{3,4}-?\d{4}(?!\d)"),
    re.compile(r"(?<!\d)7-11(?!\d)"),
    re.compile(r"(?<!\d)(?:19|20)\d{2}\s*[-/.]\s*\d{1,2}(?:\s*[-/.]\s*\d{1,2})?(?!\d)"),
    re.compile(r"(?<!\d)\d{1,2}:\d{2}(?:\s*[-~–—]\s*\d{1,2}:\d{2})?(?!\d)"),
    re.compile(r"(?<![A-Za-z0-9])CL\d{2}(?:-\d{2,3}){2,4}(?![A-Za-z0-9])", re.IGNORECASE),
    re.compile(r"(?<!\d)\d{3,4}\s*[xX×*]\s*\d{3,4}(?!\d)"),
    re.compile(r"(?<!\d)\d{3}/\d{2}\s*[rR]\d{2}(?!\d)"),
    re.compile(r"(?:#|NO\.)\s*\d{3,6}(?!\d)", re.IGNORECASE),
    # 引擎改裝缸徑×行程（如 67-1000引擎、63/560）
    re.compile(r"(?<!\d)[567]\d\s*[-/]\s*(?:\d{3,4})\s*(?=引擎|直噴|套件|單噴|雙噴|smrt|SMRT|TTMRC)"),
    # 行首條列項次（如 "1. 車種"、"13. 已做全車鍍膜"，排除 "15.8 萬" 這類小數）
    re.compile(r"(?:^|\n)[ \t]*\d{1,2}[ \t]*[、.](?=[ \t]*[^\d\s])"),
]

# 區間符號（注意 - 不能接 >，否則會吃到箭頭降價 ->）
_RANGE_SEP_RE = re.compile(r"[ \t]*(?:-(?!>)|–|—|~|至|到)[ \t]*")
# 箭頭或降價符號：15000 -> 11500、15000→11500、15000 降售 11500
_ARROW_DROP_RE = re.compile(r"[ \t]*(?:->|-->|→|➡|⇒|降為|降至|降價為|降售|改售|特價)[ \t]*")

# 緊貼英文字母或明確非貨幣物理／規格單位
# 注意：絕不可用 ^\s*[A-Za-z]，否則會把 "$15000 iPhone" / "11000 PS5" 誤殺
_HARD_SUFFIX_BLOCK_RE = re.compile(
    r"^(?:[A-Za-z]"
    r"|\s*(?:年|月|日|號|型|吋|寸|瓦|公分|代|版|成新?|新|%|％|:|期|個月|小時|分鐘|秒|年保"
    r"|公里|公裡|英里|轉|匹馬力|匹|馬力|速|缸|門|人座|孔|目|度|核心|核|執行緒|緒|相|槽|位元)"
    r"|\s*(?:GB|TB|MB|KB|Gb|Tb|Hz|MHz|GHz|MT/s|FPS|fps|cm|mm|kg|hr|km|KM|Km|miles?"
    r"|cc|CC|c\.c\.|hp|HP|ps|rpm|RPM|kgm|Nm|pin|PIN|Pin|bit)(?![A-Za-z])"
    r"|\s*-\s*bit(?![A-Za-z])"
    r"|\s*[xX×]{2,5}(?![A-Za-z]))"
)

# 量詞後綴：排除 台北/台中/台南/台東/台灣、雙北/雙手把，且僅在無幣別/無元塊且數值 < 1000 時視為數量
_QUANTIFIER_SUFFIX_RE = re.compile(
    r"^\s*(?:台(?![北中南東灣湾])|雙(?![北手])|樓|人|個|組|顆|片|次"
    r"|支|張|套|件|隻|條|瓶|盒|包|罐|捲|對|杯|本|份|間|棟|輛|部|艘|架|款)"
)
_SLASH_DATE_RE = re.compile(r"^/\d{1,2}(?!\d)")

# 里程數前綴（同一行內緊接於數字前，如 "里程21811"、"跑9萬"、"實跑35000"、"里程3萬7"、"里程1W"、"公里數17745"）
_MILEAGE_PREFIX_RE = re.compile(
    r"(?:里程數?|公里數|行駛里程|使用里程|目前里程|總里程|實跑|僅跑|目前跑|里程跑|只跑|約跑|才跑"
    r"|跑了?|騎了?|騎不到?|騎不|落地約?)"
    r"(?:[ \t]*[:｜|]|[ \t]|約|僅|只|不到|跑)*$"
)

# 螢幕／行車紀錄器解析度 2K / 2.5K / 4K / 8K 語境
_RES_K_AFTER_RE = re.compile(
    r"^[ \t]*(?:螢幕|顯示器|解析度|畫質|高畫質|順跑|暢玩|遊戲|OLED|IPS|VA|面板"
    r"|\d{2,3}[ \t]*Hz|\([ \t]*\d{3,4}|[+/][ \t]*[124][kK]|行車[記紀]錄|錄影|鏡頭)",
    re.IGNORECASE,
)
_RES_K_BEFORE_RE = re.compile(
    r"(?:\d{1,2}(?:\.\d)?[ \t]*[吋寸]|前後|畫質|解析度|支援)[ \t]*$"
)

_MODEL_PREFIX_RE = re.compile(
    r"(?:CFI|CUH|ILCE|RTX|GTX|RX|SN|型號|型号|MODEL|系統|系统|版本|序號|序号|尾數|尾数|編號|编号)[ \t]*[-:]?[ \t]*$",
    re.IGNORECASE,
)

# 電腦硬體／記憶體裸規格前綴（僅在無貨幣符號、無萬千單位、無元塊後綴時生效）
_MEM_FREQ_PREFIX_RE = re.compile(
    r"(?:LPDDR\s*\dX?|DDR\s*[345]X?|(?:^|[^A-Za-z0-9])D[345]|\b\d{1,3}\s*G(?:B)?)(?:[ \t]*[-_/~ ][ \t]*\d{4})*[ \t]*[-_/~ ][ \t]*$",
    re.IGNORECASE,
)
_HW_BARE_MODEL_PREFIX_RE = re.compile(
    r"(?:ROG|TUF|STRIX|AORUS|AUROS|VENTUS|EAGLE|GAMING|DUAL|WINDFORCE|PROART|PULSE|NITRO"
    r"|LGA|SOCKET|腳位|晶片組|i[3579](?:-\d{4,5})?|R[3579]|Ryzen\s*[3579]|Ultra\s*[579]|Core"
    r"|BX|MX|GIGABYTE|ASUS|MSI|EVGA|ZOTAC|INNO3D|PNY|ASROCK|微星|華碩|技嘉|華擎)\s*[-+:/\s]+\s*$",
    re.IGNORECASE,
)
_HW_BARE_MODEL_AFTER_RE = re.compile(
    r"^[ \t]*[-/]?[ \t]*(?:\d{1,2}[ \t]*G(?:B)?|Ti|SUPER|XT|XTX|X3D|KF?|F|HX?|U|腳位|SATA|NVMe|SSD|M\.2|(?:過保|全新)?水冷)",
    re.IGNORECASE,
)
_KNOWN_BARE_GPU_CPU_NUMS = frozenset({
    240, 360, 500, 750, 775, 960, 970, 980, 1050, 1060, 1070, 1080, 1150, 1151, 1155, 1200, 1700, 1851,
    1650, 1660, 2060, 2070, 2080, 3050, 3060, 3070, 3080, 3090,
    3600, 4060, 4070, 4080, 4090, 5060, 5070, 5080, 5090,
    5500, 5600, 5700, 5800, 7500, 7600, 7700, 7800, 7900, 7950,
    9600, 9700, 9800, 9900, 9950,
    12400, 12500, 12600, 12700, 12900, 13400, 13600, 13700, 13900, 14400, 14500, 14600, 14700, 14900,
})
_VEHICLE_DISPLACEMENT_NUMS = frozenset({
    50, 100, 110, 115, 125, 150, 155, 158, 160, 180, 200, 240, 250, 300, 330, 350, 400,
})
_VEHICLE_MODEL_PREFIX_RE = re.compile(
    r"(?:JET\s*(?:S|SR|SL\+?|SL)?|DRG|MMBCU|曼巴|勁戰|BWS|KRV(?:\s*TCS)?|ROMA\s*GT|GT|GP|V2"
    r"|LIKE|Laddi|Tini|Many|魅力|迪爵|DUKE|大地名流|飆虎|俏麗|T-?ROC|CLA|CLS|GLC|GLE|[CEG]|\d孔)\s*[+]?\s*$",
    re.IGNORECASE,
)

# 品牌／產品代號後面接小數字（無貨幣符號時，如 iPhone 15、Switch 2、PS 5、Pixel 9）不是價格
_BRAND_MODEL_PREFIX_RE = re.compile(
    r"(?:iPhone|iPad|MacBook|Switch|PlayStation|PS|Pixel|Galaxy|Watch|Series|Gen|Mark|Mk|Pro|Air|Ultra|Plus|Note|Fold|Flip|Tab|S|M)[ \t]*[-]?$",
    re.IGNORECASE,
)

# 非商品總售價前綴（訂金、分期月付、運費、現折優惠、加價購、賞車補貼、扣訂金後尾款等）
_NON_PRICE_PREFIX_RE = re.compile(
    r"(?:訂金|定金|押金"
    r"|月付(?:只要|僅需|免|低至|約)?|月繳(?:只要|僅需|免|低至|約)?|每期(?:只要)?|頭期款?|头期|零頭期|免頭期"
    r"|運費(?:依大小計價)?|运费|(?:店到店|宅配|超商|郵寄|寄送|賣貨便|好賣\+?|交貨便|黑貓)(?:貨到付款)?[ \t]*[+]"
    r"|加購|加购|加價"
    r"|現折|再折|折抵|立折|減價|折扣|直接折|認親再折|憑[^:\n]{1,10}折|(?:面交|自取|下單)[ \t]*再?[ \t]*[-折]|再[ \t]*-"
    r"|保固至|保固到|到期|滿額折|現省"
    r"|補貼|補償|尾款|貨到付款就是)[ \t]*[:+]?[ \t]*$",
    re.IGNORECASE,
)
# 非商品總售價後綴（如 "3500元可交車"、"3500元交車方案"、"0元交車"、"+50運費"、"不到10萬入手"）
_NON_PRICE_AFTER_RE = re.compile(
    r"^[ \t]*(?:(?:可|即可|就能)?交車(?:方案)?|運費|手續費|過戶費|(?:輕鬆)?(?:入手|入主))"
)

_LEADER_DOTS_RE = re.compile(r"(?:[.。_＿─—]{3,}|-{3,})[ \t]*$")
_NUMBERED_PRICE_LINE_RE = re.compile(r"^[ \t]*[(（]\d{1,2}[)）][ \t]*(?:每[顆條片支組台][ \t]*)?$")
_EXPLICIT_PRICE_LABEL_RE = re.compile(r"(?:售價|賣價|價格|開價|直購|金額|欲售價格|預售價格|預售金額)[ \t]*[:]?[ \t]*$")

_WATT_PREFIX_RE = re.compile(r"(?:電源|電供|充電|快充|瓦數|功率|輸出|PD|GaN|變壓器|銅牌|金牌|白金|鈦金)[ \t]*$", re.IGNORECASE)
_YEAR_PREFIX_RE = re.compile(r"(?:於|在|西元|保固到|保固至|購買於|購入於|出廠於?|年份[ \t]*[:]?)[ \t]*$")
_YEAR_CONTEXT_RE = re.compile(r"^[ \t]*(?:年|出廠|領牌|掛牌|購入|購買|買入|購自|製造|公司貨|保固)")
_DATE_RE = re.compile(r"^(?:19|20)\d{2}[ \t]*[-/.][ \t]*\d{1,2}")

_FOREIGN_CUR_BEFORE_RE = re.compile(
    r"(?:馬幣|马币|RM|MYR|港幣|港币|HKD|HK\$|日幣|日圓|日元|JPY|[¥￥]"
    r"|人民幣|人民币|RMB|CNY|美金|美元|USD|US\$|新幣|SGD|S\$)[ \t]*$",
    re.IGNORECASE,
)
_FOREIGN_CUR_AFTER_RE = re.compile(
    r"^[ \t]*(?:馬幣|马币|RM|MYR|港幣|港币|HKD|日幣|日圓|日元|JPY|人民幣|人民币|RMB|CNY|美金|美元|USD|SGD)(?![A-Za-z])",
    re.IGNORECASE,
)

# 原價／新車牌價／改裝保養價值／銀行鑑價與可貸額度（標記 is_original=True，不當成實際售價）
_ORIGINAL_PRICE_RE = re.compile(
    r"(?:原價|原价|原售價|原售|市價|定價|建議售價|原廠價|購入價|買入價|原購入|當初買|當初購入|當初花費"
    r"|新車牌價|新車價|牌價|新車加選配|總價值約?|價值約?|價值|銀行鑑價|鑑價|銀行可貸|可貸|超貸)[ \t]*[:]?[ \t]*$"
)

_CONTEXT_RE = re.compile(
    r"售|賣|卖|價|价|降|出清|出價|面交|自取|含運|運費|可議|開價|折|便宜|收購|預算|費用|金額|優惠|元|塊"
    r"|直購|拆售|拆賣|合售|整組|全套|割愛|釋出|轉讓|甜甜價|單主機|單機|單買|單條|單片|單顆|每條|每顆|一顆|一組|兩條|打包|辦到好"
)
_STRONG_SALE_NEAR_RE = re.compile(r"(?:售|賣|價|金額|優惠|只要|直購|拆售|合售)[ \t]*[:]?[ \t]*$")
_AFTER_LOC_CONTEXT_RE = re.compile(
    r"^[ \t]*(?:台北|新北|雙北|桃園|新竹|苗栗|台中|彰化|南投|雲林|嘉義|台南|高雄|屏東|宜蘭|花蓮|台東|基隆)"
)
_SHIP_RE = re.compile(r"含運|含運費|運費內含|免運|辦到好|過戶到好")

# 常見買賣社團／Marketplace 佔位假價格
_PLACEHOLDER_AMOUNTS = frozenset({
    0, 1, 10, 99, 111, 123, 666, 999,
    1111, 1234, 6666, 9999,
    11111, 12345, 66666, 88888, 99999,
    111111, 123456, 666666, 888888, 999999, 1234567,
})


@dataclass(frozen=True)
class PriceHit:
    amount: int
    raw: str
    strong: bool
    pos: int
    span: tuple[int, int] | None = None
    high: int | None = None
    currency: str = "TWD"
    is_range: bool = False
    includes_shipping: bool = False
    confidence: float = 1.0
    is_placeholder: bool = False
    is_original: bool = False
    is_foreign: bool = False

    @property
    def low(self) -> int:
        return self.amount

    @property
    def upper(self) -> int:
        return self.high if self.high is not None else self.amount


def is_placeholder_amount(amount: int) -> bool:
    return amount in _PLACEHOLDER_AMOUNTS


def _parse_num_token(raw_num: str) -> float | None:
    s = raw_num.replace(",", "").strip()
    if not s:
        return None
    if s in _CN_NUM_MAP:
        return float(_CN_NUM_MAP[s])
    if len(s) == 2 and s[0] == "十" and s[1] in _CN_NUM_MAP:
        return float(10 + _CN_NUM_MAP[s[1]])
    if len(s) == 2 and s[0] in _CN_NUM_MAP and s[1] == "十":
        return float(_CN_NUM_MAP[s[0]] * 10)
    try:
        return float(s)
    except ValueError:
        return None


def _parse_sub_token(sub: str) -> tuple[int, int] | None:
    """回傳 (數值, 位數長度)，支援阿拉伯數字與單字中文數字（如 '一萬二' -> (2, 1)）。"""
    if sub in _CN_NUM_MAP and _CN_NUM_MAP[sub] < 10:
        return _CN_NUM_MAP[sub], 1
    try:
        return int(sub), len(sub)
    except ValueError:
        return None


def _convert(num: str, unit: str | None, sub: str | None, before: str = "") -> int | None:
    # 台幣無「幾元幾角」二手標價：若無萬/千/w/k單位卻帶小數點（如 2.0 排氣量、13.2 系統、9.99新、239.8 漏字），必非元數
    if not unit and "." in num:
        return None
    value = _parse_num_token(num)
    if value is None:
        return None
    if unit in ("萬", "万", "w", "W"):
        # 避免把 65W / 100W / 850W 功率瓦數誤判成「萬」
        if unit in ("w", "W") and (value >= 50 or _WATT_PREFIX_RE.search(before)):
            return None
        value *= 10_000
        if sub:
            parsed_sub = _parse_sub_token(sub)
            if parsed_sub:
                sub_value, sub_len = parsed_sub
                if sub_len == 1:
                    value += sub_value * 1_000
                elif sub_len == 2:
                    value += sub_value * 100
                elif sub_len == 3:
                    value += sub_value * 10
                else:
                    value += sub_value
    elif unit in ("千", "k", "K"):
        value *= 1_000
        if sub:
            parsed_sub = _parse_sub_token(sub)
            if parsed_sub:
                sub_value, sub_len = parsed_sub
                if sub_len == 1:
                    value += sub_value * 100
                elif sub_len == 2:
                    value += sub_value * 10
                elif sub_len == 3:
                    value += sub_value
    if value <= 0:
        return None
    return int(round(value))


def _line_before(text: str, pos: int, max_len: int = 24) -> str:
    nl = text.rfind("\n", max(0, pos - max_len), pos)
    start = (nl + 1) if nl != -1 else max(0, pos - max_len)
    return text[start:pos]


def _line_after(text: str, pos: int, max_len: int = 24) -> str:
    nl = text.find("\n", pos, pos + max_len)
    end = nl if nl != -1 else min(len(text), pos + max_len)
    return text[pos:end]


def _is_foreign_at(text: str, start: int, end: int, cur: str | None) -> bool:
    if cur and re.search(r"NT|TWD|台幣", cur, re.IGNORECASE):
        return False
    before = _line_before(text, start, 12)
    after = _line_after(text, end, 12)
    if _FOREIGN_CUR_BEFORE_RE.search(before):
        return True
    if _FOREIGN_CUR_AFTER_RE.match(after):
        return True
    return False


def _is_resolution_k(text: str, m: re.Match) -> bool:
    """識別 2K / 2.5K / 4K / 8K 螢幕或行車紀錄器解析度，避免誤當 $2,000 / $4,000。"""
    unit = m.group("unit")
    if unit not in ("k", "K") or m.group("cur") or m.group("suffix") or m.group("sub"):
        return False
    raw_num = m.group("num").replace(",", "").strip()
    if raw_num not in ("2", "2.5", "2.8", "4", "5", "8"):
        return False
    before_ln = _line_before(text, m.start(), 16)
    after_ln = _line_after(text, m.end(), 18)
    return bool(_RES_K_AFTER_RE.match(after_ln) or _RES_K_BEFORE_RE.search(before_ln))


def _is_blocked_number(
    text: str,
    m: re.Match,
    amount: int,
    ignore_set: set[str],
) -> bool:
    start, end = m.start(), m.end()
    before_ln = _line_before(text, start, 22)
    before_short = before_ln[-14:]
    after = text[end:]
    after_ln = _line_after(text, end, 18)

    if _MODEL_PREFIX_RE.search(before_short):
        return True
    if _NON_PRICE_PREFIX_RE.search(before_ln):
        return True
    if _NON_PRICE_AFTER_RE.match(after_ln):
        return True
    if _is_resolution_k(text, m):
        return True

    has_currency_mark = bool(m.group("cur") or m.group("suffix"))
    # 里程數前綴（如 里程22000、跑9萬、里程3萬7、里程1W、公里數17745）
    if not has_currency_mark and _MILEAGE_PREFIX_RE.search(before_ln):
        return True

    if 1990 <= amount <= 2100 and not has_currency_mark and (
        _YEAR_CONTEXT_RE.match(after) or _YEAR_PREFIX_RE.search(before_ln)
    ):
        return True
    # 裸西元年份（如 "自售 2021 RAV4"、"2016 Maserati"、"售（2017 ALTIS"）：非整百/整五十且前面無明確「售價/價格：」標記
    if (
        1995 <= amount <= 2030
        and amount % 50 != 0
        and not has_currency_mark
        and not m.group("unit")
        and not _EXPLICIT_PRICE_LABEL_RE.search(before_ln)
    ):
        return True

    # 以下針對「無貨幣符號、無萬千單位、無元塊後綴」的裸數字做跨品類規格防呆
    has_explicit_money = bool(m.group("cur") or m.group("unit") or m.group("suffix"))
    if not has_explicit_money:
        if amount < 100 and _BRAND_MODEL_PREFIX_RE.search(before_short):
            return True
        # 記憶體頻率（DDR4 3200 / DDR5-6400 / 16G-5600 / D5-4800）
        if 1333 <= amount <= 9600 and _MEM_FREQ_PREFIX_RE.search(before_ln):
            return True
        # 電腦 GPU / CPU / 腳位裸型號（如 ROG 4070 12G / Msi 5060 8g / LGA 775 / I7-12700 +3080）
        if _HW_BARE_MODEL_PREFIX_RE.search(before_ln):
            if _HW_BARE_MODEL_AFTER_RE.match(after_ln) or amount in _KNOWN_BARE_GPU_CPU_NUMS:
                return True
        if amount in _KNOWN_BARE_GPU_CPU_NUMS and _HW_BARE_MODEL_AFTER_RE.match(after_ln):
            return True
        # 汽機車排氣量與車型尾數（如 Jet SR 125 / KRV TCS 180 / SL+ 158 / 曼巴158 / 5孔100）
        if (
            amount in _VEHICLE_DISPLACEMENT_NUMS
            and _VEHICLE_MODEL_PREFIX_RE.search(before_ln)
            and not _STRONG_SALE_NEAR_RE.search(before_short)
        ):
            return True
        if ignore_set and not _EXPLICIT_PRICE_LABEL_RE.search(before_ln) and not _LEADER_DOTS_RE.search(before_ln):
            raw_num = m.group("num").replace(",", "").strip()
            if raw_num in ignore_set or str(amount) in ignore_set:
                return True
    return False


def _has_blocked_suffix(text: str, m: re.Match, amount: int) -> bool:
    # 若本身已帶「元/塊/圓/台幣/$」明確貨幣後綴，後面緊跟「台北面交」「雙北」等絕非量詞
    if m.group("suffix"):
        return False
    after = text[m.end():]
    if _HARD_SUFFIX_BLOCK_RE.match(after):
        return True
    if _SLASH_DATE_RE.match(after) and (amount <= 31 or 1990 <= amount <= 2100):
        return True
    has_money_mark = bool(m.group("cur") or m.group("unit"))
    if not has_money_mark and amount < 1000 and _QUANTIFIER_SUFFIX_RE.match(after):
        return True
    return False


def _parse_at(text: str, start: int, ignore_set: set[str], occupied: list[tuple[int, int]]):
    if any(s <= start < e for s, e in occupied):
        return None
    m = _SINGLE_RE.match(text, start)
    if not m:
        return None
    before_short = _line_before(text, m.start(), 14)
    amount = _convert(m.group("num"), m.group("unit"), m.group("sub"), before_short)
    if amount is None:
        return None
    if _has_blocked_suffix(text, m, amount):
        return None
    if _is_blocked_number(text, m, amount, ignore_set):
        return None
    return m, amount


def find_prices(
    text: str,
    min_amount: int = 1,
    max_amount: int = 10_000_000,
    ignore_numbers: Iterable[str] | None = None,
    allow_foreign: bool = False,
) -> list[PriceHit]:
    """回傳所有像價格的片段，支援區間價、箭頭降價、含運、外幣與佔位假價標記。"""
    if not text:
        return []
    orig_text = text
    text = text.translate(_FULLWIDTH_TRANSLATION)
    ignore_set = {str(x).strip().replace(",", "") for x in (ignore_numbers or []) if str(x).strip()}
    hits: list[PriceHit] = []
    occupied: list[tuple[int, int]] = []

    for pat in _PRE_OCCUPIED_PATTERNS:
        for pm in pat.finditer(text):
            occupied.append(pm.span())

    for m in _SINGLE_RE.finditer(text):
        if any(s <= m.start() < e for s, e in occupied):
            continue
        if m.start() > 0:
            prev = text[m.start() - 1]
            if prev.isascii() and prev.isalnum():
                continue
        if _DATE_RE.match(text[m.start():]):
            continue

        before_ln = _line_before(text, m.start(), 22)
        before_short = before_ln[-14:]

        # 先檢查是否為跨單位區間價左端（如 "15至20萬"、"1.2~1.5萬"，左端未寫單位但右端有萬/千/k/w）
        range_match_early = _RANGE_SEP_RE.match(text, m.end())
        if range_match_early and not m.group("unit") and not m.group("suffix"):
            second_early = _parse_at(text, range_match_early.end(), ignore_set, occupied)
            if second_early:
                m2_e, amount2_e = second_early
                unit2 = m2_e.group("unit")
                if unit2 and not _has_blocked_suffix(text, m, 1000):
                    scaled_left = _convert(m.group("num"), unit2, None, before_short)
                    if (
                        scaled_left is not None
                        and min_amount <= scaled_left <= amount2_e <= max_amount
                        and not _is_blocked_number(text, m, scaled_left, ignore_set)
                    ):
                        is_foreign = _is_foreign_at(text, m.start(), m2_e.end(), m.group("cur") or m2_e.group("cur"))
                        if not (is_foreign and not allow_foreign):
                            is_orig = bool(_ORIGINAL_PRICE_RE.search(before_ln))
                            includes = bool(_SHIP_RE.search(_line_after(text, m2_e.end(), 10)))
                            raw = orig_text[m.start(): m2_e.end()].strip()
                            hits.append(
                                PriceHit(
                                    amount=scaled_left,
                                    raw=raw,
                                    strong=True,
                                    pos=m.start(),
                                    span=(m.start(), m2_e.end()),
                                    high=amount2_e,
                                    is_range=True,
                                    includes_shipping=includes,
                                    confidence=0.9,
                                    is_placeholder=False,
                                    is_original=is_orig,
                                    is_foreign=is_foreign,
                                )
                            )
                            occupied.append((m.start(), m2_e.end()))
                            continue

        amount = _convert(m.group("num"), m.group("unit"), m.group("sub"), before_short)
        if amount is None or not (min_amount <= amount <= max_amount):
            continue
        if _has_blocked_suffix(text, m, amount):
            continue
        if _is_blocked_number(text, m, amount, ignore_set):
            continue

        is_foreign = _is_foreign_at(text, m.start(), m.end(), m.group("cur"))
        if is_foreign and not allow_foreign:
            occupied.append(m.span())
            continue

        strong = bool(m.group("cur") or m.group("unit") or m.group("suffix"))
        before = text[max(0, m.start() - 30): m.start()]
        after = text[m.end(): m.end() + 10]
        is_orig = bool(_ORIGINAL_PRICE_RE.search(before_ln))

        # 箭頭降價：15000 -> 11500、15000→11500、15000降售11500
        drop_match = _ARROW_DROP_RE.match(text, m.end())
        if drop_match:
            second = _parse_at(text, drop_match.end(), ignore_set, occupied)
            if second:
                m2, amount2 = second
                if min_amount <= amount2 <= max_amount:
                    if not (_is_foreign_at(text, m2.start(), m2.end(), m2.group("cur")) and not allow_foreign):
                        hits.append(
                            PriceHit(
                                amount=amount,
                                raw=orig_text[m.start(): m.end()].strip(),
                                strong=strong,
                                pos=m.start(),
                                span=(m.start(), m.end()),
                                high=amount,
                                includes_shipping=False,
                                confidence=0.4,
                                is_placeholder=is_placeholder_amount(amount),
                                is_original=True,
                                is_foreign=is_foreign,
                            )
                        )
                        includes2 = bool(_SHIP_RE.search(_line_after(text, m2.end(), 10)))
                        hits.append(
                            PriceHit(
                                amount=amount2,
                                raw=orig_text[m2.start(): m2.end()].strip(),
                                strong=True,
                                pos=m2.start(),
                                span=(m2.start(), m2.end()),
                                high=amount2,
                                includes_shipping=includes2,
                                confidence=1.0,
                                is_placeholder=is_placeholder_amount(amount2),
                                is_original=False,
                                is_foreign=is_foreign,
                            )
                        )
                        occupied.append((m.start(), m2.end()))
                        continue

        # 區間價：5000-6000、5000~6000、5000至6000
        range_match = _RANGE_SEP_RE.match(text, m.end())
        if range_match:
            second = _parse_at(text, range_match.end(), ignore_set, occupied)
            if second:
                m2, amount2 = second
                if min_amount <= amount2 <= max_amount:
                    low, high = sorted((amount, amount2))
                    raw = orig_text[m.start(): m2.end()].strip()
                    includes = bool(_SHIP_RE.search(_line_after(text, m2.end(), 10)))
                    hits.append(
                        PriceHit(
                            amount=low,
                            raw=raw,
                            strong=True,
                            pos=m.start(),
                            span=(m.start(), m2.end()),
                            high=high,
                            is_range=True,
                            includes_shipping=includes,
                            confidence=0.85,
                            is_placeholder=False,
                            is_original=is_orig,
                            is_foreign=is_foreign,
                        )
                    )
                    occupied.append((m.start(), m2.end()))
                    continue

        # 弱訊號（無幣別／單位／元塊）額外嚴格過濾：小於 50 的裸數字或整行孤立無標頭裸暗號（如車商編號 "\n 6339\n"）不當價格
        if not strong:
            if amount < 50 and not _STRONG_SALE_NEAR_RE.search(before_short):
                continue
            after_ln_full = _line_after(text, m.end(), 30)
            if not before_ln.strip() and not after_ln_full.strip():
                continue
            has_leader = bool(_LEADER_DOTS_RE.search(before_ln) and re.match(r"^[ \t]*(?:$|\n|\()", text[m.end():]))
            has_numbered_list_ctx = bool(
                _NUMBERED_PRICE_LINE_RE.match(before_ln)
                and _CONTEXT_RE.search(text[max(0, m.start() - 160): m.start()])
            )
            if not has_leader and not has_numbered_list_ctx and not _CONTEXT_RE.search(before) and not _CONTEXT_RE.search(after):
                if not (amount >= 500 and _AFTER_LOC_CONTEXT_RE.match(after)):
                    continue

        includes = bool(_SHIP_RE.search(_line_after(text, m.end(), 10)))
        hits.append(
            PriceHit(
                amount=amount,
                raw=orig_text[m.start(): m.end()].strip(),
                strong=strong,
                pos=m.start(),
                span=(m.start(), m.end()),
                high=amount,
                includes_shipping=includes,
                confidence=1.0 if strong else 0.6,
                is_placeholder=is_placeholder_amount(amount),
                is_original=is_orig,
                is_foreign=is_foreign,
            )
        )
        occupied.append(m.span())

    hits.sort(key=lambda h: (h.amount, h.upper, h.pos))
    # 注意：多品項貼文可能出現兩件不同商品同價（如 CPU $1200、顯卡 $1200，或合售 $10500、顯卡 $10500），
    # 但單品貼文也可能在標題與內文重複寫同價（如 "FOCUS|26.8萬 ... 售價 26.8萬"）。
    # 這裡保留「不同行且不同品項段落」的同金額價格，僅對同一位置重疊去重；若同金額同為 is_original 則合併。
    seen_pos: set[int] = set()
    seen_orig: set[tuple[int, int]] = set()
    unique: list[PriceHit] = []
    for hit in hits:
        if hit.pos in seen_pos:
            continue
        if hit.is_original:
            okey = (hit.amount, hit.upper)
            if okey in seen_orig:
                continue
            seen_orig.add(okey)
        seen_pos.add(hit.pos)
        unique.append(hit)
    return unique
