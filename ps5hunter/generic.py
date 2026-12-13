"""通用二手交易監控規則引擎 v3（跨品類終極版）：
五層嚴謹判定：
1. 結案狀態（支援單品全域結案 vs 多品項拆賣貼文局部售出隔離）与交易意圖（區分徵求標頭 vs 商家附帶收購簽名檔）
2. 通用否定語境保護（如「非事故車」「無泡水」「沒有挖礦」「非礦卡」不誤觸負面排除詞）與升級動機保護
3. 跨品類分區遮蔽（支援汽機車／電腦跨行適用車型、對應規格、商家服務簽名行與 hashtag 遮蔽）
4. 品項 ↔ 價格智慧綁定（斜線平行對照、編號平行對照、多品項分段欄位綁定、商品卡縮水誘餌假價剔除）
5. 主體配件／非目標載體（電競筆電、整機、鋁圈、車殼、避震、排氣管等）精準識別與區間距離檢查

適用遊戲主機（PS5/Switch）、二手機車、二手汽車、二手電腦零件（顯卡/CPU/主機板/RAM/SSD）、手機相機等任何二手商品。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .prices import PriceHit, find_prices, is_placeholder_amount

# ---------------------------------------------------------------- Layer 1: 狀態與意圖

# 合法「售出」免責／動機／刊登期限片語（避免誤殺「售出不退」「少玩售出」「售出為止」「售出即撤」）
_SAFE_SOLD_RE = re.compile(
    r"售出不退(?:換)?|售出概不退換|售出無保(?:固)?|售出後?不保固|售出後?不退(?:換貨?)?"
    r"|售出為止|賣出為止|售出即[撤刪]|賣出即[撤刪]|賣出後清空"
    r"|未售出|尚未售出|還沒售出"
    r"|(?:故|想|欲|便宜|少玩|換機|多買|閒置|搬家|退坑|出清|誠心|升級|沒在使用)\s*想?售出"
)

_SOLD_RE = re.compile(
    r"已售出?|已賣出?|暫售|售完|暫時售完|已保留|保留中|已預訂|已被預訂|預訂中"
    r"|已收訂金?|已成交|已下架|已匯款|先別私訊|感謝平台|感謝社團|暫時有人收了"
    r"|皆已收到|已收到|已徵得|已徵到|已買到|已收齊"
    r"|[（(【\[#]\s*售出\s*[）)】\]]?"
    r"|缺貨|(?<![A-Za-z])(?:sold|pending)(?![A-Za-z])|out\s+of\s+stock",
    re.IGNORECASE,
)

_AUTHOR_SOLD_RE = re.compile(
    r"已售出?|售出|售完|暫售|已保留|保留中|有人收了|已收訂|已預訂|已被預訂|先別私訊|已成交",
    re.IGNORECASE,
)

# 合法「收」白名單（避免誤殺「收納包」「收據」「收藏」「全收優先」「不收議價」「收到商品」）
_SAFE_SHOU_RE = re.compile(
    r"全收(?:優先)?|一起收|打包收|綁定一起收|收納[包盒箱袋架]?|收據|收藏|收現金"
    r"|不收(?:議價|訂金|信用卡|支票)|收件|收尋|收貨|收費|收折|接收器|收音"
    r"|回收(?:價|電子|舊機)?"
)

# 強徵求／收購標頭（出現在括號標籤或徵求專用欄位，不論有無價格一律判定為徵求文）
_STRONG_BUYING_TAG_RE = re.compile(
    r"[\[【(（［《「]\s*(?:徵|收|求|尋|徵求|誠徵|誠收|徵收|求購|急徵|急收|尋車|徵車|收到|皆已收到)"
    r"(?:\s*[/／|｜][^\n\]】)）］》」]{0,20})?\s*[\]】)）］》」]"
    r"|◎\s*徵求價格|徵求價格\s*[:：]|徵收文"
)

# 行首徵求動詞（僅檢查貼文前 3 個非空行，避免文末商家「順便高價收購二手車」簽名檔誤殺出售文）
_HEAD_LINE_BUYING_RE = re.compile(
    r"^\s*(?:急徵|急收|誠徵|誠收|尋車|徵車|收以下|徵以下|高價收購\s*您的)"
    r"|^\s*(?:台北|新北|雙北|桃園|新竹|苗栗|台中|彰化|南投|雲林|嘉義|台南|高雄|屏東|宜蘭|花蓮|台東|基隆|全台|全省|全國)?"
    r"\s*(?:[/／|｜]\s*)?(?:徵|收|尋)\s*(?=[A-Za-z0-9\u4e00-\u9fff])"
)

# 內文弱徵求字眼（僅在整篇貼文「沒有」明確出售宣告／售價欄位時才視為徵求文）
_BODY_BUYING_RE = re.compile(
    r"收購|誠收|徵收|想收|徵求|誠徵|求購|想買|想徵|尋求|收一台|收一組|收一隻|收一支|收一張|收一顆"
    r"|(?<![不無免])預算"
)

_SWAP_ONLY_RE = re.compile(
    r"(?:^|[\n\r])\s*[\[【(（［]\s*(?:換|交換|貼換)\s*[\]】)）］]|只換不賣|純換|求換|想換"
)
_EXPLICIT_SALE_RE = re.compile(
    r"[\[【(（［《「]\s*(?:售|賣|出售|自售|售車|賣車)(?:\s*[/／|｜][^\n\]】)）］》」]{0,18})?\s*[\]】)）］》」]"
    r"|預售價格|預售金額|欲售價格|二手優惠價|商品價格|銷售價格|交易價格|車輛價格|年終優惠"
    r"|售價|賣價|直購|直賣|出清|單售|拆售|拆賣|我要賣"
    r"|(?:^|[\s\n])(?:售|賣|開價|只售|就賣|降價賣)\s*[:：｜|.]?\s*(?:NT)?\$?\d"
)
_INQUIRY_RE = re.compile(
    r"(?:請問|想問|問一下|請教)(?:各位)?[^\n]{0,35}(?:多少|行情|值不值|能賣|可以賣|可以玩嗎|是可以玩的嗎|怎麼賣|\?|？)"
    r"|^\s*[\[【]\s*估價\s*[\]】]"
)
_COMMERCIAL_NON_SALE_RE = re.compile(
    r"代購|日本帶回|韓國帶回|出租|租借|承租|寄修|維修服務|改機服務|抽獎|一番賞"
    r"|^\s*[\[【]\s*公告\s*[\]】]|全車殺肉|報廢車零件車"
)
_OVERSEAS_RE = re.compile(
    r"只接受TNG|吉隆坡|馬來西亞|马来西亚|新加坡面交|香港面交|馬幣|马币|\bMYR\b|\bRM\s*\d|\bHKD\b|HK\$\s*\d|[¥￥]\s*\d",
    re.IGNORECASE,
)

# 通用否定語境前綴（保護「非事故車」「無重大事故」「無泡水」「沒有挖礦」「非礦卡」「非營業車」「非AB車」「無待修」）
_NEGATION_PREFIX_RE = re.compile(
    r"(?:絕非|並非|保證非|保證無|全車無|皆無|均無|並無|非|無|沒有|沒|未曾?|不曾|不是|零)"
    r"(?:任何|重大|嚴重|明顯|不良)?\s*$"
)
_NEGATION_START_CHARS = frozenset("無非不未沒零免")

# 汽機車整車貼文語境特徵（用於識破商品卡填 NT$23 / NT$135 / NT$298 省略「萬」字之極端假低價）
_VEHICLE_POST_RE = re.compile(
    r"(?:出廠|領牌|掛牌|原鈑件|原版件|實車|賞車|看車|試車|試騎|試駕|過戶|全額貸|車況)"
)
_VEHICLE_MILEAGE_RE = re.compile(r"(?:里程|實跑|僅跑|公里|km)\b", re.IGNORECASE)
_MONTHLY_BAIT_RE = re.compile(
    r"(?:月付|月繳|每期)(?:只要|僅需|免|低至|約)?\s*(?:NT\$?|\$)?\s*(\d[\d,]*)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------- Layer 2: 分區與遮蔽

# 相容性／適用車型／支援規格子句（支援同行與跨行短清單遮蔽，不作為販售主體依據）
_COMPAT_CLAUSE_RE = re.compile(
    r"適用(?:於|型號|機型|平台|車型|車種|車系|車款|腳位|規格|族群|對象)?\s*[:：]?\s*"
    r"(?:[（(]?[^。\n\r]{1,56}[）)]?(?:\r?\n\s*(?![【\[◎●◆▸•\d]+\s*[.、:：])[A-Za-z0-9\u4e00-\u9fff/／、,，\s\-+]{1,28}){0,7}"
    r"|(?:\r?\n\s*(?![【\[◎●◆▸•\d]+\s*[.、:：])[A-Za-z0-9\u4e00-\u9fff/／、,，\s\-+]{1,28}){1,8})"
    r"|(?:支援|可用於|用於|專用於|只用在|相容於?|對應)\s*[:：]?\s*[^。\n\r]{1,36}"
    r"|(?:PS5|PS4|Switch|Xbox|主機)[^。\n\r]{0,16}(?:亦?可|都能|皆可|支援)(?:向下相容)?遊?玩"
    r"|向下相容[^。\n\r]{0,24}"
    r"|[A-Za-z0-9\u4e00-\u9fff]{1,10}\s*[\d~～\-/]+代(?:車系)?(?:適用|使用|專用)(?![A-Za-z0-9\u4e00-\u9fff])"
    r"|[^\s，,。\n]{2,14}車系(?:適用|專用)",
    re.IGNORECASE,
)

# 升級／換購動機子句（避免「升級 PS5 Pro 故出售舊 PS5 Slim」被 Pro 排除詞誤殺，但遇到出售/整機不拆賣子句立即停住）
_UPGRADE_REASON_RE = re.compile(
    r"(?:因|因為|為了|想|剛|已|手癢)?(?:換購|升級|改買|改用|買了|購入|換成|換了)[ \t]*"
    r"(?:(?!(?:故|所以|因此|便宜|忍痛|割愛)?(?:售|賣|出售|整機|不拆))[^\n，,。；;]){1,18}"
)

# 雜訊欄位（交易方式、面交規則、文末附帶收購廣告、hashtag）不作主體依據
_HASHTAG_RE = re.compile(r"#[^\s#\n]+")
_META_LINE_RE = re.compile(
    r"^\s*(?:[【\[◎](?:交易方式|交易地點|交易地區|交易包裝|交易資訊|面交地點|聯絡方式|聯絡資訊|運費|備註規則|補充說明)[】\]]?"
    r"|[^\n]*(?:二手車收購|收購您(?:家|用不到)|賣場與收購資訊|高價收購2手車))[^\n]*$",
    re.MULTILINE,
)
_PLATFORM_LINE_RE = re.compile(
    r"^(\s*[【\[]平台[】\]]\s*[:：]?\s*)([^\n]*)$",
    re.MULTILINE,
)

# 跨品類結構化品名標頭（支援 3C、電腦硬體、機車、汽車常見格式）
_ITEM_HEADER_RE = re.compile(
    r"(?:[【\[《](?:品名|商品名稱|品名價格|品名與價格|品名/價格|商品|物品名稱|型號|硬體型號|車種|車款|車輛名稱|車輛型號|廠牌型號)[】\]》]"
    r"|(?:^|\n)\s*(?:◎\s*)?(?:\d{1,2}\s*[.、]\s*)?(?:商品名稱|商品型號|顯卡型號|硬體型號|品牌名稱|品名|車種|車款|車輛名稱|車輛型號|廠牌型號|年份車型)\s*[:：｜|])"
    r"\s*[:：]?\s*([^\n]*)"
)
_PRICE_ONLY_FIELD_RE = re.compile(
    r"^\s*(?:[●•▸◆◎*]|\d{1,2}\s*[.、])?\s*[【\[]?"
    r"(?:商品價格|預售價格|預售金額|欲售價格|二手優惠價|車輛價格|銷售價格|交易價格|年終優惠|優惠價"
    r"|價格|售價|賣價|金額|品名價格|開價|現在開價|現在只要|只要|只售|就賣|降價賣|不拆出售|整車售|單價|特價|直購價?|售|賣)"
    r"[】\]]?\s*[:：｜|.]?\s*",
    re.IGNORECASE,
)
_EXPLICIT_FIELD_HEAD_RE = re.compile(
    r"^\s*(?:[●•▸◆◎*]|\d{1,2}\s*[.、])?\s*(?:[【\[]"
    r"(?:商品價格|預售價格|預售金額|欲售價格|價格|售價|賣價|金額|開價|單價)[】\]]"
    r"|(?:商品價格|預售價格|預售金額|欲售價格|二手優惠價|車輛價格|銷售價格|交易價格|年終優惠"
    r"|價格|售價|賣價|金額|開價|現在開價|現在只要|只售)\s*[:：｜|])",
    re.IGNORECASE,
)

# 附贈／配件／改裝清單修飾（在單一品項描述裡，用來切出主體頭詞）
_ATTACHMENT_SPLIT_RE = re.compile(
    r"(?:附贈?|贈送?|送|含|搭配|加贈|內含|另外附|另附|再送"
    r"|配件\s*[:：｜|]?|改裝(?:項目|明細|列表|物品|升級)?\s*[:：｜|]?|升級(?:實用)?配備\s*[:：｜|]?|重點(?:配備|選配|配置)\s*[:：｜|]?)"
)
_NON_SUBJECT_LINE_START_RE = re.compile(
    r"^\s*(?:[【\[◎•▸◆\-*]|\d{1,2}\s*[.、])?\s*"
    r"(?:改裝|配備|重點配備|原廠重點選配|車輛配備|升級|配件|備註|說明|車況|保固|交易|聯絡|賞車|看車|地點|位置|地區|里程|行駛里程|目前里程|年份|出廠)"
)
_BUNDLE_ACCESSORY_COUNT_RE = re.compile(
    r"(?:單|雙|兩|二|三|四|\d+\s*[支隻個片張組顆條])\s*(?:原廠|副廠|全新|二手)?\s*(?:手把|控制器|搖桿|手掣|遊戲片?|光碟|鑰匙|輪胎)"
)

_ORIGINAL_PRICE_RE = re.compile(
    r"(?:原價|原价|原售價|原售|市價|定價|建議售價|原廠價|購入價|買入價|原購入|當初買|當初購入|當初花費"
    r"|新車牌價|新車價|牌價|新車加選配|總價值約?|價值約?|價值|銀行鑑價|鑑價|銀行可貸|可貸|超貸)\s*[:：]?\s*$"
)
_SPLIT_SALE_RE = re.compile(r"拆售|拆賣|單售|單買|單主機|單機|單卡|單顆|單條|單片")

DEFAULT_BUNDLE_WORDS = ["合售", "整組", "全套", "打包", "一起帶", "含運"]

DEFAULT_EXCLUDES = ["已售出", "暫售", "已保留", "已成交", "sold", "已下架", "缺貨"]

RISK_WORDS = [
    "預付", "先匯款", "貨到付款", "代購", "急售",
    "無卡分期", "零卡分期", "全額貸", "超額貸", "黃復銀", "營業車", "法拍車",
    "無盒無保", "礦卡", "個人保",
]


def _is_negated_at(text: str, pos: int) -> bool:
    nl = text.rfind("\n", max(0, pos - 12), pos)
    start = (nl + 1) if nl != -1 else max(0, pos - 12)
    before = text[start:pos]
    return bool(_NEGATION_PREFIX_RE.search(before))


def find_risk_words(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for word in RISK_WORDS:
        allow_neg = word[0] not in _NEGATION_START_CHARS
        for m in re.finditer(re.escape(word), text, re.IGNORECASE):
            if allow_neg and _is_negated_at(text, m.start()):
                continue
            found.append(word)
            break
    return found


def _mask_with_spaces(text: str, pattern: re.Pattern) -> str:
    """以等長空白遮蔽符合區段，確保字元偏移量完全不變。"""
    return pattern.sub(lambda m: " " * (m.end() - m.start()), text)


def _word_regex(word: str) -> re.Pattern:
    """純英數詞採用詞界比對（容量單位如 8G/16GB 允許後接 x2/x4 雙通道標記）；中文或混合詞維持精準子字串比對。"""
    escaped = re.escape(word)
    left = r"(?<![A-Za-z0-9])" if word and word[0].isascii() and word[0].isalnum() else ""
    if word and word[-1].isascii() and word[-1].isalnum():
        if re.search(r"\d[gGtT][bB]?$", word):
            right = r"(?!(?![xX]\d)[A-Za-z0-9])"
        else:
            right = r"(?![A-Za-z0-9])"
    else:
        right = ""
    return re.compile(left + escaped + right, re.IGNORECASE)


def _find_word_span(text: str, word: str, *, respect_negation: bool = False) -> tuple[int, int] | None:
    if not word:
        return None
    check_neg = respect_negation and (word[0] not in _NEGATION_START_CHARS)
    for m in _word_regex(word).finditer(text):
        if check_neg and _is_negated_at(text, m.start()):
            continue
        return m.span()
    return None


def _contains_any(text: str, words: list[str]) -> str | None:
    for w in words:
        if w and _find_word_span(text, w) is not None:
            return w
    return None


@dataclass
class Rule:
    name: str
    keywords: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    accessory_exclude: list[str] = field(default_factory=list)
    require: list[str] = field(default_factory=list)
    ignore_numbers: list[str] = field(default_factory=list)
    min_price: int = 0
    max_price: int = 100000
    price_near_keyword: bool = False
    near_distance: int = 60
    reject_multi_item: bool = False
    bundle_words: list[str] = field(default_factory=lambda: list(DEFAULT_BUNDLE_WORDS))
    exclude_non_sale: bool = True
    require_taiwan_currency: bool = True

    @property
    def label(self) -> str:
        return self.name or "物品"


@dataclass
class Match:
    matched: bool
    keyword: str | None = None
    price: int | None = None
    price_high: int | None = None
    risk_words: list[str] | None = None
    reason: str = ""
    price_source: str = ""
    is_split_sale: bool = False


@dataclass
class _Binding:
    item_text: str
    price: PriceHit
    source: str  # "slash_pair" | "numbered_pair" | "line" | "block_field" | "field" | "listing_card"
    is_split_sale: bool = False
    has_keyword: bool = False
    has_require: bool = False
    is_accessory: bool = False
    accessory_word: str | None = None
    is_target: bool = False
    in_range: bool = False
    distance: int | None = None


def rule_from_dict(raw: dict) -> Rule:
    bundle = [str(x).strip() for x in raw.get("bundle_words", []) if str(x).strip()]
    return Rule(
        name=str(raw.get("name") or "物品").strip(),
        keywords=[str(x).strip() for x in raw.get("keywords", []) if str(x).strip()],
        exclude=[str(x).strip() for x in raw.get("exclude", []) if str(x).strip()],
        accessory_exclude=[str(x).strip() for x in raw.get("accessory_exclude", []) if str(x).strip()],
        require=[str(x).strip() for x in raw.get("require", []) if str(x).strip()],
        ignore_numbers=[str(x).strip() for x in raw.get("ignore_numbers", []) if str(x).strip()],
        min_price=int(raw.get("min_price") or 0),
        max_price=int(raw.get("max_price") or 100000),
        price_near_keyword=bool(raw.get("price_near_keyword", False)),
        near_distance=int(raw.get("near_distance") or 60),
        reject_multi_item=bool(raw.get("reject_multi_item", False)),
        bundle_words=bundle or list(DEFAULT_BUNDLE_WORDS),
        exclude_non_sale=bool(raw.get("exclude_non_sale", True)),
        require_taiwan_currency=bool(raw.get("require_taiwan_currency", True)),
    )


def _min_distance(text: str, price: PriceHit, anchors: list[str]) -> int | None:
    """價格與最近產品字之間隔了幾個字。"""
    p_start = price.pos
    p_end = price.span[1] if price.span else (price.pos + len(price.raw))
    best: int | None = None
    for anchor in anchors:
        if not anchor:
            continue
        for m in _word_regex(anchor).finditer(text):
            s, e = m.span()
            if e <= p_start:
                dist = p_start - e
            elif p_end <= s:
                dist = s - p_end
            else:
                dist = 0
            if best is None or dist < best:
                best = dist
    return best


def _is_original_price(text: str, price: PriceHit) -> bool:
    if price.is_original:
        return True
    nl = text.rfind("\n", max(0, price.pos - 16), price.pos)
    start = (nl + 1) if nl != -1 else max(0, price.pos - 16)
    before = text[start: price.pos]
    return bool(_ORIGINAL_PRICE_RE.search(before))


def _is_in_range(price: PriceHit, rule: Rule) -> bool:
    return price.low <= rule.max_price and price.upper >= rule.min_price


def _extract_subject_head(seg_text: str, rule: Rule) -> str:
    """取出品項描述的主體頭詞，去掉「附贈／含／改裝明細／+ 配件」修飾。"""
    s = seg_text.strip()
    if not s:
        return ""
    # 先移除欄位前綴如 【品名】【售】【價格】或 1. 車種：
    s = re.sub(r"^(?:[【\[《「][^】\]》」]{1,10}[】\]》」]\s*[:：]?\s*)+", "", s).strip()
    s = re.sub(r"^(?:◎\s*)?(?:\d{1,2}\s*[.、]\s*)?(?:商品名稱|商品型號|顯卡型號|硬體型號|品名|車種|車款|車輛名稱|車輛型號|廠牌型號)\s*[:：｜|]\s*", "", s).strip()
    # 若有 附/贈/含/搭配/改裝項目/配備，取其左側為主體頭詞（前提是左側不為空）
    m_att = _ATTACHMENT_SPLIT_RE.search(s)
    if m_att and m_att.start() >= 2:
        left = s[:m_att.start()].strip()
        if left:
            s = left
    # 若有 + / ＋ 且左側已經包含關鍵字或必要詞，則右側視為附屬品（避免「SL+ 158」被切斷：要求 + 前後非緊貼車型數字）
    for m_plus in re.finditer(r"[+＋]", s):
        if m_plus.start() < 2:
            continue
        after_plus = s[m_plus.end():].lstrip()
        if re.match(r"^158\b", after_plus) and s[:m_plus.start()].upper().endswith("SL"):
            continue
        left = s[:m_plus.start()].strip()
        if _contains_any(left, rule.keywords) or _contains_any(left, rule.require):
            s = left
            break
    return s


def _check_accessory_subject(seg_text: str, rule: Rule) -> tuple[bool, str | None]:
    """判斷某段品項描述的主體本身是否為配件／周邊／非目標載體（如筆電、整機、鋁圈、車殼、避震）。"""
    if not rule.accessory_exclude:
        return False, None
    raw_lines = [ln.strip() for ln in seg_text.splitlines() if ln.strip()]
    head_lines: list[str] = []
    for idx, ln in enumerate(raw_lines):
        if idx > 0 and _NON_SUBJECT_LINE_START_RE.match(ln):
            break
        # 跳過整行皆為圓括號配備補充的行，如 "(前後雙碟煞+雙後避震器)"
        if idx > 0 and ((ln.startswith("(") and ln.endswith(")")) or (ln.startswith("（") and ln.endswith("）"))):
            continue
        h = _extract_subject_head(ln, rule)
        if not h:
            continue
        # 剝除品名後方的圓括號補充說明（若剝除後仍有實質主體字），避免括號內寫 "(含雙避震/附保護殼)" 誤判為主體
        h_no_paren = re.sub(r"[（(][^）)]{1,60}[）)]", " ", h).strip()
        if len(h_no_paren) >= 2:
            h = h_no_paren
        head_lines.append(h)
        # 一旦已抓到含產品關鍵字的主品名行，不再往下併入車況／外觀描述行（如「除前保桿更換過…」）
        if _contains_any(h, rule.keywords):
            break
        if len(head_lines) >= 2:
            break
    head = " ".join(head_lines) if head_lines else _extract_subject_head(seg_text, rule)
    if not head:
        return False, None
    has_req = bool(rule.require and _contains_any(head, rule.require))
    cleaned = _BUNDLE_ACCESSORY_COUNT_RE.sub(" ", head) if has_req else head
    acc = _contains_any(cleaned, rule.accessory_exclude)
    if not acc:
        return False, None
    return True, acc


def _primary_subject_text(subject_masked: str, listing_title: str) -> str:
    """抽出一篇貼文最核心的「主體品名區」（商品卡標題、首行實質主體、結構化品名欄）。"""
    parts: list[str] = []
    generic_titles = {"自售", "出售", "我要賣", "賣", "售", "便宜賣", "出清", "【售】", "《自售》", "【自售】", "「自售」", "「出售」"}
    clean_title = (listing_title or "").strip()
    if clean_title and clean_title not in generic_titles:
        t_lines = [ln.strip() for ln in clean_title.splitlines() if ln.strip()]
        if t_lines:
            parts.append(t_lines[0])
            if len(t_lines) > 1 and not t_lines[1].startswith(("(", "（")):
                parts.append(t_lines[1])
    else:
        # 無明確商品卡標題時，優先保留正文第 1 個非空實質品名行（防止改裝店第 1 行寫「合格排氣管」、後段寫「車種：JET SL」導致主體被覆蓋）
        for ln in subject_masked.splitlines():
            s_ln = ln.strip()
            if not s_ln or s_ln in generic_titles:
                continue
            if not _NON_SUBJECT_LINE_START_RE.match(s_ln) and not _PRICE_ONLY_FIELD_RE.match(s_ln) and not s_ln.startswith("作者"):
                parts.append(s_ln)
            break
    for m in _ITEM_HEADER_RE.finditer(subject_masked):
        val = (m.group(1) or "").strip()
        if val and not val.startswith("(禁止販售") and val not in parts:
            parts.append(val)
    if not parts:
        lines = [ln.strip() for ln in subject_masked.splitlines() if ln.strip()]
        for ln in lines[:4]:
            if parts and _NON_SUBJECT_LINE_START_RE.match(ln):
                break
            if ln in generic_titles:
                continue
            parts.append(ln)
            if len(parts) >= 2:
                break
    return "\n".join(parts)


def _strip_platform_if_redundant(subject_masked: str) -> str:
    """若【品名】/【品名價格】已有明確非純數字品名，則【平台】欄位僅屬分類雜訊，予以遮蔽。"""
    item_has_words = False
    for m in _ITEM_HEADER_RE.finditer(subject_masked):
        val = (m.group(1) or "").strip()
        alpha = re.sub(r"[\d,.\s/$＄元塊萬万千kKwW\-~～至到:：]", "", val)
        if len(alpha) >= 2:
            item_has_words = True
            break
    if not item_has_words:
        return subject_masked
    return _PLATFORM_LINE_RE.sub(lambda m: " " * (m.end() - m.start()), subject_masked)


def _isolate_partial_sold_lines(text_for_spans: str, sold_check_text: str) -> tuple[bool, str | None, tuple[int, int] | None, str]:
    """判斷結案字樣是「整篇已結案」還是「多品項清單中的局部已售出」。

    回傳 ``(is_whole_post_sold, sold_word, sold_span, masked_text)``：
    - 若整篇結案：``is_whole_post_sold=True``
    - 若屬多品項局部售出（如半套還在賣、僅顯卡標「（售出）」或某幾列標「暫售/#已售出」）：
      ``is_whole_post_sold=False``，並將已售出之單行以等長空白遮蔽於 ``masked_text`` 中。
    """
    m_first = _SOLD_RE.search(sold_check_text)
    if not m_first:
        return False, None, None, text_for_spans

    lines = text_for_spans.splitlines(keepends=True)
    check_lines = sold_check_text.splitlines(keepends=True)
    non_empty_indices = [i for i, ln in enumerate(lines) if ln.strip()]
    if not non_empty_indices:
        return True, m_first.group(0), m_first.span(), text_for_spans

    # 若第一個非空行本身即為全域結案宣告（如「【售】暫售」「（已售出）」「【皆已收到】感謝平台」），整篇直接結案
    first_idx = non_empty_indices[0]
    if _SOLD_RE.search(check_lines[first_idx]):
        return True, m_first.group(0), m_first.span(), text_for_spans

    # 遮蔽所有含結案字樣的行，檢查剩餘行是否還有獨立的未售出商品價格且總非空行數 >= 3（多品項清單特徵）
    masked_chars = list(text_for_spans)
    cur = 0
    sold_line_count = 0
    unsold_lines_text: list[str] = []
    for ln, cln in zip(lines, check_lines):
        s, e = cur, cur + len(ln)
        cur = e
        if _SOLD_RE.search(cln):
            sold_line_count += 1
            for k in range(s, e):
                if masked_chars[k] not in ("\n", "\r"):
                    masked_chars[k] = " "
        else:
            unsold_lines_text.append(ln)

    masked_text = "".join(masked_chars)
    remaining_prices = [
        p for p in find_prices(masked_text)
        if not p.is_original and not p.is_placeholder
    ]
    # 必須同時存在「已售出行」與「其他未售出且帶有效價格的商品行」，才認定為多品項局部售出
    if sold_line_count >= 1 and len(remaining_prices) >= 1 and len(non_empty_indices) >= 3:
        # 再確認第一個結案行並不是單品貼文的備註結尾（例如整篇只有 1 個價格卻在最後一行寫「已售出」）
        all_orig_prices = [
            p for p in find_prices(text_for_spans)
            if not p.is_original and not p.is_placeholder
        ]
        # 若遮蔽已售出行後仍有未售價格，且（原本有 >=2 個價格，或已售出行本身無價格如 "R5 3600...暫售"）
        has_other_item_cue = len(all_orig_prices) >= 2 or any(
            re.search(r"暫售|#已售出", check_lines[i]) for i in non_empty_indices[1:]
        )
        if has_other_item_cue:
            return False, m_first.group(0), m_first.span(), masked_text

    return True, m_first.group(0), m_first.span(), text_for_spans


def _detect_slash_bindings(
    raw_text: str,
    subject_masked: str,
    prices: list[PriceHit],
) -> tuple[list[_Binding], set[int]]:
    """偵測「A / B」對應「18000 / 6500」這類斜線平行對照，回傳綁定與已消耗價格位置集合。"""
    bindings: list[_Binding] = []
    consumed_pos: set[int] = set()

    lines = subject_masked.splitlines(keepends=True)
    offsets: list[tuple[int, int, str]] = []
    cur = 0
    for ln in lines:
        offsets.append((cur, cur + len(ln), ln))
        cur += len(ln)

    for idx, (s, e, ln) in enumerate(offsets):
        line_prices = [
            p for p in prices
            if s <= p.pos < e and not p.is_original and not p.is_placeholder
        ]
        if len(line_prices) < 2:
            continue
        line_prices.sort(key=lambda p: p.pos)
        sep_ok = True
        for i in range(len(line_prices) - 1):
            p1, p2 = line_prices[i], line_prices[i + 1]
            p1_end = p1.span[1] if p1.span else p1.pos + len(p1.raw)
            between = raw_text[p1_end: p2.pos]
            if not re.fullmatch(r"\s*[/／、|]\s*", between):
                sep_ok = False
                break
        if not sep_ok:
            continue

        n = len(line_prices)
        for back in range(1, 3):
            if idx - back < 0:
                break
            _, _, prev_ln = offsets[idx - back]
            prev_clean = re.sub(r"^\s*[【\[][^】\]]{1,10}[】\]]\s*[:：]?\s*", "", prev_ln).strip()
            if not prev_clean:
                continue
            parts = [x.strip() for x in re.split(r"[/／|]", prev_clean) if x.strip()]
            if len(parts) == n:
                for item_part, price_hit in zip(parts, line_prices):
                    bindings.append(
                        _Binding(
                            item_text=item_part,
                            price=price_hit,
                            source="slash_pair",
                            is_split_sale=bool(_SPLIT_SALE_RE.search(item_part)),
                        )
                    )
                    consumed_pos.add(price_hit.pos)
                break

    return bindings, consumed_pos


_NUMBERED_ITEM_RE = re.compile(r"(?:^|[\s:：])[(（](\d{1,2})[)）]\s*([^\n]+)")


def _detect_numbered_bindings(
    subject_masked: str,
    prices: list[PriceHit],
    consumed_pos: set[int],
) -> tuple[list[_Binding], set[int]]:
    """偵測 PTT/FB 常見「(1) 品項A (2) 品項B ... 欲售價格：(1) 1400 (2) 2500」編號平行對照。"""
    bindings: list[_Binding] = []
    new_consumed: set[int] = set()

    lines = subject_masked.splitlines(keepends=True)
    item_map: dict[str, str] = {}
    price_map: dict[str, PriceHit] = {}
    cur = 0
    for ln in lines:
        s, e = cur, cur + len(ln)
        cur = e
        m = _NUMBERED_ITEM_RE.search(ln)
        if not m:
            continue
        idx_str = m.group(1)
        content = m.group(2).strip()
        line_prices = [p for p in prices if s <= p.pos < e and p.pos not in consumed_pos]
        if line_prices and len(re.sub(r"[\d,.\s$＄NTnt元塊每顆條片組()（）:：◎欲售價格]", "", content)) < 3:
            if idx_str not in price_map:
                price_map[idx_str] = line_prices[0]
        elif not line_prices:
            if idx_str not in item_map:
                item_map[idx_str] = content

    matched_keys = set(item_map.keys()) & set(price_map.keys())
    if len(matched_keys) >= 2:
        for k in sorted(matched_keys):
            ph = price_map[k]
            it = item_map[k]
            bindings.append(
                _Binding(
                    item_text=it,
                    price=ph,
                    source="numbered_pair",
                    is_split_sale=bool(_SPLIT_SALE_RE.search(it)),
                )
            )
            new_consumed.add(ph.pos)
    return bindings, new_consumed


def _is_pure_price_line(before_in_line: str, after_in_line: str, price_strong: bool = True) -> bool:
    has_explicit_head = bool(_EXPLICIT_FIELD_HEAD_RE.match(before_in_line))
    has_any_head = bool(_PRICE_ONLY_FIELD_RE.match(before_in_line))
    if not has_any_head and not price_strong:
        return False
    stripped_before = _PRICE_ONLY_FIELD_RE.sub("", before_in_line).strip()
    stripped_before_alpha = re.sub(r"[\s:：｜|.$＄NTnt元塊,()（）\-—_*]", "", stripped_before)
    if len(stripped_before_alpha) >= 2:
        return False
    # 若行首已是明確「售價：／欲售價格：／預售金額：」欄位標頭，價格後方的括號版規提示或付款補充（如可全額貸、實車實價）皆屬備註
    if has_explicit_head:
        return True
    after_no_paren = re.sub(r"[（(][^）)]{0,80}[）)]", "", after_in_line)
    stripped_after_alpha = re.sub(
        r"(?:元|塊|圓|含運|免運|辦到好|過戶到好|實車實價|可全額貸款?|可車換車|可分期|可議|誠可議|誠可小議|可小議|小議可|看車可小議|價可談|誠意購買可談|可小刀|小刀|不議價|不二價"
        r"|全新未拆封|全新|二手|面交|自取|店到店|賣貨便|[每單一兩]?[顆條片支組台]|[\s,，。!！()（）/\-—_*]|"
        r"台北|新北|雙北|桃園|新竹|台中|彰化|台南|高雄|屏東)",
        "",
        after_no_paren,
    )
    return len(stripped_after_alpha) < 3


def _build_bindings(
    raw_text: str,
    subject_masked: str,
    prices: list[PriceHit],
    rule: Rule,
    listing_title: str = "",
    listing_price_hits: list[PriceHit] | None = None,
) -> tuple[list[_Binding], bool]:
    """將所有候選價格綁定到對應的品項描述。回傳 ``(bindings, card_was_bait)``。"""
    bindings: list[_Binding] = []
    usable_prices = [p for p in prices if not _is_original_price(raw_text, p) and not p.is_placeholder]
    primary_subj = _primary_subject_text(subject_masked, listing_title)

    # 1. 斜線平行對照（解決 PS5 / PS Portal <-> 18000 / 6500）
    slash_bindings, consumed = _detect_slash_bindings(raw_text, subject_masked, usable_prices)
    bindings.extend(slash_bindings)

    # 1b. 編號平行對照（解決 (1) SSD A (2) SSD B <-> (1) 1400 (2) 2500）
    num_bindings, num_consumed = _detect_numbered_bindings(subject_masked, usable_prices, consumed)
    bindings.extend(num_bindings)
    consumed |= num_consumed

    # 預掃描各行價格與是否為「純價格欄行」，以區分「單品全文價格欄」與「多品項分段價格欄（如 1.主板\n價格:4500\n2.CPU\n價格:20350）」
    lines = subject_masked.splitlines(keepends=True)
    line_records: list[dict] = []
    cur = 0
    pure_field_line_indices: list[int] = []
    for idx, ln in enumerate(lines):
        s, e = cur, cur + len(ln)
        cur = e
        lps = [p for p in usable_prices if s <= p.pos < e and p.pos not in consumed]
        lps.sort(key=lambda p: p.pos)
        is_pure = False
        if len(lps) == 1:
            p = lps[0]
            p_end = p.span[1] if p.span else p.pos + len(p.raw)
            is_pure = _is_pure_price_line(subject_masked[s: p.pos], subject_masked[p_end: e], p.strong)
            if is_pure:
                pure_field_line_indices.append(idx)
        line_records.append({"idx": idx, "s": s, "e": e, "ln": ln, "prices": lps, "is_pure": is_pure})

    # 若有 >=2 個不同金額的純價格欄行，代表此貼文為「分段多品項清單」而非單一商品重複報價
    pure_field_distinct_amounts = {
        (line_records[i]["prices"][0].low, line_records[i]["prices"][0].upper)
        for i in pure_field_line_indices
    }
    is_multi_block_fields = len(pure_field_distinct_amounts) >= 2

    # 2. 逐行、跨行段落與同行多價格分段綁定
    last_price_line_idx = -1
    for rec in line_records:
        idx = rec["idx"]
        s, e = rec["s"], rec["e"]
        line_prices: list[PriceHit] = rec["prices"]
        if not line_prices:
            continue

        if len(line_prices) == 1:
            p = line_prices[0]
            p_end = p.span[1] if p.span else p.pos + len(p.raw)
            before_in_line = subject_masked[s: p.pos]
            after_in_line = subject_masked[p_end: e]
            if rec["is_pure"]:
                if is_multi_block_fields:
                    # 分段多品項：只往回取上一個價格行之後的緊鄰品項行（最多 4 行）
                    ctx_lines: list[str] = []
                    for back_i in range(idx - 1, max(last_price_line_idx, idx - 5), -1):
                        if back_i < 0:
                            break
                        bln = lines[back_i].strip()
                        if bln:
                            ctx_lines.append(bln)
                    ctx_lines.reverse()
                    block_subj = "\n".join(ctx_lines) if ctx_lines else primary_subj
                    bindings.append(
                        _Binding(
                            item_text=block_subj,
                            price=p,
                            source="block_field",
                            is_split_sale=bool(_SPLIT_SALE_RE.search(block_subj + " " + before_in_line + after_in_line)),
                        )
                    )
                else:
                    bindings.append(
                        _Binding(
                            item_text=primary_subj,
                            price=p,
                            source="field",
                            is_split_sale=bool(_SPLIT_SALE_RE.search(before_in_line + after_in_line)),
                        )
                    )
            else:
                seg = (before_in_line + " " + after_in_line).strip()
                # 若本行價格前僅有括號規格（如 "（長度345mm） $15880"），自動往回合併上一行無價格之品名
                seg_no_paren = re.sub(r"[（(][^）)]{0,24}[）)]", "", before_in_line).strip()
                if len(re.sub(r"[\s:：.$＄NTnt元塊,\-]", "", seg_no_paren)) < 2 and idx - 1 > last_price_line_idx and idx >= 1:
                    prev_ln = lines[idx - 1].strip()
                    if prev_ln:
                        seg = f"{prev_ln} {seg}".strip()
                bindings.append(
                    _Binding(
                        item_text=seg,
                        price=p,
                        source="line",
                        is_split_sale=bool(_SPLIT_SALE_RE.search(seg)),
                    )
                )
            consumed.add(p.pos)
        else:
            prev_end = s
            for p in line_prices:
                seg = subject_masked[prev_end: p.pos].strip()
                p_end = p.span[1] if p.span else p.pos + len(p.raw)
                prev_end = p_end
                if not seg:
                    seg = primary_subj
                bindings.append(
                    _Binding(
                        item_text=seg,
                        price=p,
                        source="line",
                        is_split_sale=bool(_SPLIT_SALE_RE.search(seg)),
                    )
                )
                consumed.add(p.pos)

        last_price_line_idx = idx

    # 3. 補充 Marketplace 商品卡價格（先過濾月付誘餌價、汽機車省略萬字極端假價、以及與正文真實售價矛盾之縮水價）
    card_was_bait = False
    monthly_amounts = {
        int(m.group(1).replace(",", ""))
        for m in _MONTHLY_BAIT_RE.finditer(raw_text)
        if m.group(1).replace(",", "").isdigit()
    }
    is_vehicle_context = bool(_VEHICLE_POST_RE.search(raw_text) and _VEHICLE_MILEAGE_RE.search(raw_text))
    body_non_orig_amounts = [b.price.low for b in bindings if b.price.low > 0]

    if listing_price_hits:
        card_subj = (listing_title + "\n" + primary_subj).strip()
        for lp in listing_price_hits:
            if lp.is_placeholder or lp.is_original:
                continue
            # 3a. 商品卡標價剛好等於文內宣稱的「月付／月繳」金額（如「月繳免3500」+ NT$3,500）
            if lp.low in monthly_amounts:
                card_was_bait = True
                continue
            # 3b. 汽機車整車貼文卻在商品卡填三位數以下金額（如 NT$23 / NT$135 / NT$268 / NT$298 / NT$400 省略萬字或少兩零）
            if is_vehicle_context and lp.upper < 1000:
                card_was_bait = True
                continue
            # 3c. 正文已有明確售價，且商品卡價格為縮水百倍／十倍誘餌（如卡片 NT$6 vs 正文 $4980、卡片 NT$400 vs 正文 40000）
            if body_non_orig_amounts and lp.upper < min(body_non_orig_amounts) * 0.4:
                card_was_bait = True
                continue
            bindings.append(
                _Binding(
                    item_text=card_subj,
                    price=lp,
                    source="listing_card",
                    is_split_sale=False,
                )
            )

    # 4. 評估每一個綁定是否指向「目標商品」
    post_has_kw = bool(_contains_any(subject_masked, rule.keywords)) or bool(
        listing_title and _contains_any(listing_title, rule.keywords)
    )
    primary_has_kw = bool(_contains_any(primary_subj, rule.keywords))
    is_single_body_price = len(usable_prices) == 1 and not is_multi_block_fields
    post_has_req = (not rule.require) or bool(_contains_any(subject_masked, rule.require))
    post_primary_is_acc, post_primary_acc_word = _check_accessory_subject(primary_subj, rule)
    bundle_cue_re = re.compile(
        "|".join(re.escape(w) for w in (rule.bundle_words or []) if w) + r"|合售|整組|半套",
        re.IGNORECASE,
    )

    anchors = rule.require or rule.keywords
    for b in bindings:
        b.in_range = _is_in_range(b.price, rule)
        b.has_keyword = bool(_contains_any(b.item_text, rule.keywords))
        line_has_req = (not rule.require) or bool(_contains_any(b.item_text, rule.require))
        # 單品全文價格欄（field）、商品買賣卡（listing_card）、或主體明確為目標品且全篇僅唯一售價時，
        # 只要整篇有效主體區（subject_masked）已通過 require 檢查即成立
        is_sole_primary_price = bool(
            b.source == "line" and is_single_body_price and primary_has_kw and not post_primary_is_acc
        )
        if b.source in ("field", "listing_card") or is_sole_primary_price:
            b.has_require = post_has_req
        else:
            b.has_require = line_has_req

        is_acc, acc_w = _check_accessory_subject(b.item_text, rule)
        b.is_accessory = is_acc
        b.accessory_word = acc_w
        is_bundle_summary_line = bool(b.source == "line" and line_has_req and bundle_cue_re.search(b.item_text))

        # 僅在單品結構化純價格欄（field）、商品卡（listing_card）、全篇唯一售價且主體命中、明確拆售行、或半套/整組合售總結行才繼承主關鍵字；
        # 分段多品項（block_field / numbered_pair / slash_pair）各自獨立，絕不跨段借用別項的關鍵字！
        effective_kw = b.has_keyword or (
            post_has_kw
            and (
                b.source in ("field", "listing_card")
                or is_sole_primary_price
                or ((b.is_split_sale or is_bundle_summary_line) and bool(rule.require))
            )
            and b.has_require
            and not is_acc
        )
        if (b.source in ("field", "listing_card") or is_sole_primary_price) and post_primary_is_acc:
            b.is_accessory = True
            b.accessory_word = post_primary_acc_word

        b.is_target = bool(effective_kw and b.has_require and not b.is_accessory)
        if b.source == "listing_card":
            b.distance = 0
        elif b.source in ("slash_pair", "numbered_pair", "block_field", "field") or is_sole_primary_price:
            d = _min_distance(subject_masked, b.price, anchors)
            b.distance = d if d is not None else 0
        else:
            b.distance = _min_distance(subject_masked, b.price, anchors)

    # 5. 若正文已經有明確的目標商品售價（field / block_field / line），而商品卡也有一個不一致的舊價（如卡片 14000 vs 正文售價：15000），
    #    且該貼文並非多品項清單，應以賣家在正文明確寫出的售價為權威，避免正文超預算時退回誤抓商品卡未同步之標價。
    body_targets = [b for b in bindings if b.is_target and b.source != "listing_card"]
    if body_targets and not is_multi_block_fields:
        bindings = [b for b in bindings if not (b.source == "listing_card" and b.is_target)]

    return bindings, card_was_bait


def analyze_detail(
    text: str,
    rule: Rule,
    *,
    listing_title: str = "",
    listing_price: str = "",
    listing_original_price: str = "",
    listing_status: str = "",
    author_comments: list[str] | None = None,
) -> dict:
    """五層完整分析，回傳可顯示在「規則測試器」與監控引擎的詳細結果。"""
    detail = {
        "matched": False,
        "reason": "",
        "keyword": None,
        "require_hit": None,
        "excluded_word": None,
        "price": None,
        "price_high": None,
        "price_raw": None,
        "price_source": "",
        "is_split_sale": False,
        "price_is_range": False,
        "price_includes_shipping": False,
        "price_confidence": None,
        "price_count": 0,
        "price_distance": None,
        "near_limit": rule.near_distance,
        "multi_item": False,
        "spans": {},
        "gates": [],
        "price_candidates": [],
        "bindings": [],
        "risk_words": [],
    }

    def gate(name: str, ok: bool, info: str = "") -> None:
        detail["gates"].append({"name": name, "ok": bool(ok), "detail": info})

    raw_body = text or ""
    title_str = (listing_title or "").strip()
    combined = (f"{title_str}\n{raw_body}".strip()) if title_str else raw_body
    text_for_spans = raw_body if not title_str else combined

    if not text_for_spans.strip():
        gate("內容", False, "空白")
        detail["reason"] = "空白內容"
        return detail

    detail["risk_words"] = find_risk_words(text_for_spans)

    # ---------------- Layer 1A: 結案狀態（商品卡狀態、正文全域 vs 多品項局部售出隔離、作者留言）
    if listing_status and _SOLD_RE.search(listing_status):
        gate("結案狀態", False, f"商品卡：{listing_status.strip()}")
        detail["reason"] = f"已結案（{listing_status.strip()}）"
        return detail

    sold_check_text = _mask_with_spaces(text_for_spans, _SAFE_SOLD_RE)
    whole_sold, sold_word, sold_span, active_text = _isolate_partial_sold_lines(text_for_spans, sold_check_text)
    if whole_sold and sold_word:
        detail["excluded_word"] = sold_word
        if sold_span:
            detail["spans"]["exclude"] = list(sold_span)
        gate("結案狀態", False, sold_word)
        detail["reason"] = f"已售出／暫售／缺貨（{sold_word}）"
        return detail

    if author_comments:
        for ac in author_comments:
            ac_clean = _mask_with_spaces(ac or "", _SAFE_SOLD_RE)
            m_ac = _AUTHOR_SOLD_RE.search(ac_clean)
            if m_ac:
                gate("結案狀態", False, f"作者留言：{m_ac.group(0)}")
                detail["reason"] = f"作者於留言更新已售出（{m_ac.group(0)}）"
                return detail

    if active_text != text_for_spans:
        gate("結案狀態", True, f"局部品項已售（已自動隔離含「{sold_word}」之行）")
    else:
        gate("結案狀態", True, "販售中")

    # ---------------- Layer 1B: 交易意圖（徵求／收購／換物／詢問／代購／殺肉場）
    buy_check_text = _mask_with_spaces(active_text, _SAFE_SHOU_RE)
    has_explicit_sale = bool(_EXPLICIT_SALE_RE.search(active_text))

    m_buy = _STRONG_BUYING_TAG_RE.search(buy_check_text)
    if not m_buy:
        # 檢查前 3 個非空行是否有行首「徵 / 收 / 尋 / 急收」（若該行或更前面已有明確出售宣告則不誤判）
        checked_non_empty = 0
        cur_off = 0
        seen_sale_before = False
        for ln in buy_check_text.splitlines(keepends=True):
            ln_end = cur_off + len(ln)
            if ln.strip():
                checked_non_empty += 1
                if _EXPLICIT_SALE_RE.search(ln):
                    seen_sale_before = True
                elif not seen_sale_before:
                    mh = _HEAD_LINE_BUYING_RE.search(ln)
                    if mh:
                        m_buy = mh
                        buy_span = (cur_off + mh.start(), cur_off + mh.end())
                        detail["excluded_word"] = mh.group(0).strip()
                        detail["spans"]["exclude"] = list(buy_span)
                        gate("收購/徵求", False, mh.group(0).strip())
                        detail["reason"] = "收購/徵求文"
                        return detail
                if checked_non_empty >= 3:
                    break
            cur_off = ln_end

    if not m_buy and not has_explicit_sale:
        m_buy = _BODY_BUYING_RE.search(buy_check_text)

    if m_buy:
        detail["excluded_word"] = m_buy.group(0).strip()
        detail["spans"]["exclude"] = list(m_buy.span())
        gate("收購/徵求", False, m_buy.group(0).strip())
        detail["reason"] = "收購/徵求文"
        return detail
    gate("收購/徵求", True)

    if rule.exclude_non_sale:
        if _SWAP_ONLY_RE.search(active_text) and not has_explicit_sale:
            gate("交易意圖", False, "純換物／貼換")
            detail["reason"] = "純換物／貼換文"
            return detail
        if _INQUIRY_RE.search(active_text) and not has_explicit_sale:
            gate("交易意圖", False, "詢問／估價")
            detail["reason"] = "詢問／估價文"
            return detail
        m_comm = _COMMERCIAL_NON_SALE_RE.search(active_text)
        if m_comm:
            gate("交易意圖", False, m_comm.group(0).strip())
            detail["reason"] = f"非一般二手出售（{m_comm.group(0).strip()}）"
            return detail
        gate("交易意圖", True, "一般出售")

    # ---------------- Layer 1C: 全域硬排除詞（含詞界、通用否定語境保護與升級動機保護）
    exclude_check_base = _mask_with_spaces(active_text, _UPGRADE_REASON_RE)
    for word in rule.exclude:
        if not word:
            continue
        target_str = exclude_check_base
        if word == "售出":
            target_str = _mask_with_spaces(target_str, _SAFE_SOLD_RE)
        elif word == "收":
            target_str = _mask_with_spaces(target_str, _SAFE_SHOU_RE)
        span = _find_word_span(target_str, word, respect_negation=True)
        if span is not None:
            detail["excluded_word"] = word
            detail["spans"]["exclude"] = list(span)
            gate("排除詞", False, word)
            detail["reason"] = f"含排除詞「{word}」"
            return detail
    gate("排除詞", True)

    # ---------------- Layer 2: 分區與相容性／雜訊遮蔽
    subject_masked = _mask_with_spaces(active_text, _COMPAT_CLAUSE_RE)
    subject_masked = _mask_with_spaces(subject_masked, _HASHTAG_RE)
    subject_masked = _mask_with_spaces(subject_masked, _META_LINE_RE)
    subject_masked = _strip_platform_if_redundant(subject_masked)

    # 必須包含（只在有效主體／說明區生效，不含被遮蔽的已售出行、相容性與雜訊區）
    if rule.require:
        req_hit = _contains_any(subject_masked, rule.require)
        if not req_hit:
            gate("必須包含", False, "缺少（已排除相容性與雜訊區）")
            detail["reason"] = "缺少必要關鍵字（可能只是平台/周邊/相容性敘述）"
            return detail
        detail["require_hit"] = req_hit
        req_span = _find_word_span(subject_masked, req_hit)
        if req_span:
            detail["spans"]["require"] = list(req_span)
        gate("必須包含", True, req_hit)
    else:
        gate("必須包含", True, "未設定")

    # 關鍵字（詞界感知）
    keyword = _contains_any(subject_masked, rule.keywords)
    if not keyword:
        if active_text != text_for_spans and _contains_any(text_for_spans, rule.keywords):
            gate("關鍵字", False, "目標品項位於已售出／暫售行")
            detail["reason"] = "目標品項已售出／暫售"
            return detail
        gate("關鍵字", False, "缺少")
        detail["reason"] = "沒有產品關鍵字"
        return detail
    detail["keyword"] = keyword
    kw_span = _find_word_span(subject_masked, keyword)
    if kw_span:
        detail["spans"]["keyword"] = list(kw_span)
    gate("關鍵字", True, keyword)

    # ---------------- Layer 3: 價格解析與「品項 ↔ 價格」綁定
    prices = find_prices(
        active_text,
        ignore_numbers=rule.ignore_numbers,
        allow_foreign=not rule.require_taiwan_currency,
    )
    listing_price_hits: list[PriceHit] = []
    if listing_price:
        lp_clean = listing_price.strip()
        if lp_clean and lp_clean != "免費":
            listing_price_hits = find_prices(
                lp_clean,
                ignore_numbers=rule.ignore_numbers,
                allow_foreign=not rule.require_taiwan_currency,
            )

    all_candidates = list(prices) + [
        lp for lp in listing_price_hits
        if not any(p.amount == lp.amount and p.upper == lp.upper for p in prices)
    ]
    detail["price_count"] = len(all_candidates)
    detail["price_candidates"] = [
        {
            "low": p.low,
            "high": p.upper,
            "raw": p.raw,
            "span": list(p.span) if p.span else None,
            "strong": p.strong,
            "confidence": p.confidence,
            "is_placeholder": p.is_placeholder,
            "is_original": p.is_original,
        }
        for p in all_candidates
    ]

    if not all_candidates:
        if rule.require_taiwan_currency and _OVERSEAS_RE.search(active_text):
            gate("幣別/價格", False, "僅偵測到外幣或海外交易")
            detail["reason"] = "非台幣／海外貼文"
            return detail
        if _MONTHLY_BAIT_RE.search(active_text):
            gate("價格", False, "僅分期月付誘餌，無實際總售價")
            detail["reason"] = "僅分期月付資訊，未標示總售價"
            return detail
        gate("價格", False, "找不到")
        detail["reason"] = "找不到價格"
        return detail

    if rule.require_taiwan_currency and _OVERSEAS_RE.search(active_text) and not any(
        not p.is_foreign and not p.is_placeholder for p in all_candidates
    ):
        gate("幣別/價格", False, "非台幣標價")
        detail["reason"] = "非台幣／海外貼文"
        return detail

    non_placeholder = [
        p for p in all_candidates
        if not p.is_placeholder and not _is_original_price(active_text, p)
    ]
    if not non_placeholder:
        only_orig = any(_is_original_price(active_text, p) for p in all_candidates)
        if only_orig and not any(p.is_placeholder for p in all_candidates):
            gate("價格", False, "僅原價／新車牌價／改裝價值，無實際售價")
            detail["reason"] = "未標示實際售價（僅原價或參考價值）"
        else:
            gate("價格", False, "僅佔位假價格")
            detail["reason"] = "僅佔位假價格（如 $1 / $9999 / $12345 / $666666）"
        return detail
    gate("價格", True, f"{len(non_placeholder)} 個有效候選")

    # 進行「品項 ↔ 價格」綁定（先綁定，再判區間！）
    bindings, card_was_bait = _build_bindings(
        active_text,
        subject_masked,
        prices,
        rule,
        listing_title=title_str,
        listing_price_hits=listing_price_hits,
    )
    detail["bindings"] = [
        {
            "item": b.item_text[:60],
            "low": b.price.low,
            "high": b.price.upper,
            "source": b.source,
            "is_target": b.is_target,
            "is_accessory": b.is_accessory,
            "accessory_word": b.accessory_word,
            "is_split_sale": b.is_split_sale,
            "in_range": b.in_range,
        }
        for b in bindings
    ]

    if not bindings and card_was_bait:
        gate("品項綁定", False, "商品卡為省略萬字或分期月付誘餌假價，且內文無總售價")
        detail["reason"] = "疑似省略「萬」字或分期月付誘餌標價"
        return detail

    target_bindings = [b for b in bindings if b.is_target]
    if not target_bindings:
        acc_hits = [b.accessory_word for b in bindings if b.is_accessory and b.accessory_word]
        if acc_hits:
            gate("品項綁定", False, f"主體為周邊／非目標載體（{acc_hits[0]}）")
            detail["reason"] = f"主體為周邊／配件／非目標載體（{acc_hits[0]}）"
        elif active_text != text_for_spans:
            gate("品項綁定", False, "目標品項已售出或價格未對應")
            detail["reason"] = "目標品項已售出／暫售，或價格屬其他品項"
        else:
            gate("品項綁定", False, "所有價格皆非目標商品")
            detail["reason"] = "價格未對應到目標商品"
        return detail
    gate("品項綁定", True, f"{len(target_bindings)} 筆目標價")

    # ---------------- Layer 4: 價格區間（只用目標商品的綁定價格！）
    in_range_bindings = [b for b in target_bindings if b.in_range]
    if not in_range_bindings:
        best_target = min(target_bindings, key=lambda b: (b.price.low, b.price.upper))
        detail["price"] = best_target.price.low
        detail["price_high"] = best_target.price.upper if best_target.price.is_range else None
        if best_target.source != "listing_card" and best_target.price.span:
            detail["spans"]["price"] = list(best_target.price.span)
        gate("價格區間", False, f"目標價 {best_target.price.low:,} 不在 {rule.min_price:,}–{rule.max_price:,}")
        detail["reason"] = "價格不在設定區間"
        return detail
    gate("價格區間", True, f"{rule.min_price:,}–{rule.max_price:,}")

    # 多項商品清單檢查（以「不重複金額數」計算，避免單一汽車/商品在標題與內文重複寫 3 次同價被誤殺）
    distinct_plausible = {
        (p.low, p.upper)
        for p in prices
        if p.upper >= 100 and not _is_original_price(active_text, p) and not p.is_placeholder
    }
    if rule.reject_multi_item and len(distinct_plausible) >= 3 and not any(
        word.lower() in active_text.lower() for word in rule.bundle_words
    ):
        detail["multi_item"] = True
        detail["price"] = max(in_range_bindings, key=lambda b: (b.price.upper, b.price.low)).price.low
        gate("多項商品", False, f"{len(distinct_plausible)} 種不同價格")
        detail["reason"] = f"多項商品清單（{len(distinct_plausible)} 種不同價格）"
        return detail
    gate("多項商品", True, "未觸發" if rule.reject_multi_item else "未啟用")

    # 挑選最佳目標綁定：優先正文/拆售/明確綁定價，再優先強訊號；若同時有整組價與拆售價都在區間內，取較低者
    non_card = [b for b in in_range_bindings if b.source != "listing_card"]
    pool_bindings = non_card or in_range_bindings
    strong_bindings = [b for b in pool_bindings if b.price.strong]
    pool_bindings = strong_bindings or pool_bindings

    split_bindings = [b for b in pool_bindings if b.is_split_sale]
    if split_bindings:
        chosen = min(split_bindings, key=lambda b: (b.price.low, b.price.upper))
    else:
        chosen = min(pool_bindings, key=lambda b: (b.price.low, b.price.upper))

    best = chosen.price
    detail["price"] = best.low
    detail["price_high"] = best.upper if best.is_range else None
    detail["price_raw"] = best.raw
    detail["price_source"] = chosen.source
    detail["is_split_sale"] = chosen.is_split_sale
    detail["price_is_range"] = best.is_range
    detail["price_includes_shipping"] = best.includes_shipping
    detail["price_confidence"] = best.confidence
    if chosen.source != "listing_card":
        detail["spans"]["price"] = (
            list(best.span) if best.span else [best.pos, best.pos + len(best.raw)]
        )

    # 距離檢查（結構化欄位、分段欄位、編號配對、斜線配對、商品卡已具語意綁定，直接通過）
    distance = chosen.distance
    detail["price_distance"] = distance
    if rule.price_near_keyword:
        structured = chosen.source in ("slash_pair", "numbered_pair", "block_field", "field", "listing_card")
        ok = structured or (distance is not None and distance <= rule.near_distance)
        info = (
            f"結構化綁定（{chosen.source}）"
            if structured
            else f"距 {distance} 字（上限 {rule.near_distance}）"
        )
        gate("價格靠近", ok, info)
        if not ok:
            shown = distance if distance is not None else "?"
            detail["reason"] = f"價格離產品字太遠（{shown} 字）"
            return detail
    else:
        gate("價格靠近", True, "未啟用")

    detail["matched"] = True
    detail["reason"] = "符合" + ("（拆售單品）" if chosen.is_split_sale else "")
    gate("結果", True, detail["reason"])
    return detail


def analyze_post(post, rule: Rule) -> Match:
    """分析結構化的 Post 物件（支援商品卡標題／標價／狀態與作者留言）。"""
    detail = analyze_detail(
        getattr(post, "text", "") or "",
        rule,
        listing_title=getattr(post, "listing_title", "") or "",
        listing_price=getattr(post, "listing_price", "") or "",
        listing_original_price=getattr(post, "listing_original_price", "") or "",
        listing_status=getattr(post, "listing_status", "") or "",
        author_comments=getattr(post, "author_comments", None),
    )
    return Match(
        matched=bool(detail["matched"]),
        keyword=detail["keyword"],
        price=detail["price"],
        price_high=detail.get("price_high"),
        risk_words=detail.get("risk_words") or [],
        reason=str(detail["reason"]),
        price_source=str(detail.get("price_source") or ""),
        is_split_sale=bool(detail.get("is_split_sale")),
    )


def analyze_text(text: str, rule: Rule) -> Match:
    detail = analyze_detail(text, rule)
    return Match(
        matched=bool(detail["matched"]),
        keyword=detail["keyword"],
        price=detail["price"],
        price_high=detail.get("price_high"),
        risk_words=detail.get("risk_words") or [],
        reason=str(detail["reason"]),
        price_source=str(detail.get("price_source") or ""),
        is_split_sale=bool(detail.get("is_split_sale")),
    )
