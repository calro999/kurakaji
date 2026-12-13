"""
feature_updater.py
クラカジ向け 楽天API直接取得 ＆ Gemini/AIによる専門評価・キャッチコピー・解説生成 ＆ 特集ページ自動更新エンジン
※AI生成臭を完全に排し、クラカジ暮らしと家電検証チームによる高品質な購買ガイド・FAQ・構造化データを完全生成
"""

import os
import sys
import json
import ssl
import time
import re
import random
import urllib.request
import urllib.parse
from datetime import datetime
from typing import Dict, Any, List, Optional

# 設定インポート
from genres_config import SEASONAL_HUB_TEMPLATES, ACTIVE_FEATURE_SLUGS, SPINOFF_THEMES

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "special_features")
ARTICLES_DIR = os.path.join(os.path.dirname(__file__), "..", "articles")
CACHE_FILE = os.path.join(DATA_DIR, "posted_item_codes.json")

# 第2弾ハブの自動作成ガード（2026-12-13 社長指示）。
# 自動作成された新規記事は data-template-zero マーカー無しで定型文のまま公開され、
# vite.config.js / index.html / sitemap.xml も直接書き換わるため、既定で無効化する。
# 上限到達ハブは scripts/ranking_diff.py の手動反映フローで扱う。
SPINOFF_AUTO_CREATE_ENABLED = False
# re_render_all_hubs() がハブと誤認してはいけない管理用JSON
NON_HUB_JSON_FILES = {"posted_item_codes.json", "series_state.json"}

# 楽天API認証情報
RAKUTEN_APP_ID = os.environ.get("RAKUTEN_APP_ID", "")
RAKUTEN_ACCESS_KEY = os.environ.get("RAKUTEN_ACCESS_KEY", "")
RAKUTEN_AFFILIATE_ID = os.environ.get("RAKUTEN_AFFILIATE_ID", "")

# Gemini / LLM APIキー
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")

def get_posted_cache() -> List[str]:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_posted_cache(codes: List[str]):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(codes[-1000:], f, ensure_ascii=False, indent=2)

def fetch_rakuten_items(keyword: str, hits: int = 15) -> List[Dict[str, Any]]:
    """楽天OpenAPIを直接叩いて最新商品を取得"""
    base_url = "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260401"
    params = {
        "applicationId": RAKUTEN_APP_ID,
        "accessKey": RAKUTEN_ACCESS_KEY,
        "affiliateId": RAKUTEN_AFFILIATE_ID,
        "keyword": keyword,
        "sort": "standard",
        "hits": hits,
        "format": "json"
    }
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    items = []
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as res:
            data = json.loads(res.read().decode("utf-8"))
            for entry in data.get("Items", []):
                it = entry.get("Item", {})
                if not it:
                    continue
                # 画像の収集（解像度最適化＆HTTP疎通検証）
                images = []
                for img in it.get("mediumImageUrls", []):
                    u = img.get("imageUrl", "")
                    if u:
                        test_u = u.split("?")[0]
                        try:
                            chk_req = urllib.request.Request(test_u, headers={"User-Agent": "Mozilla/5.0"})
                            with urllib.request.urlopen(chk_req, context=ctx, timeout=3) as chk_res:
                                if chk_res.status == 200 and test_u not in images:
                                    images.append(test_u)
                        except Exception:
                            try:
                                chk_req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                                with urllib.request.urlopen(chk_req, context=ctx, timeout=3) as chk_res:
                                    if chk_res.status == 200 and u not in images:
                                        images.append(u)
                            except Exception:
                                pass
                if not images:
                    continue

                raw_name = it.get("itemName", "")
                raw_caption = it.get("itemCaption", "")
                shop_name = it.get("shopName", "")
                price_val = it.get("itemPrice", 0)
                combined_text = f"{raw_name} {raw_caption} {shop_name}"

                # レビュー評価・件数が取得できない商品は除外（R7）
                try:
                    if int(it.get("reviewCount", 0) or 0) <= 0 or float(it.get("reviewAverage", 0) or 0) <= 0:
                        continue
                except (ValueError, TypeError):
                    continue

                # ふるさと納税・返礼品の除外
                if any(ng in combined_text for ng in ["ふるさと納税", "返礼品", "寄附", "寄付"]):
                    continue

                # 付属品・消耗品・替え部品の除外
                if any(ng in raw_name for ng in ["取り替え", "取替え", "替えスポンジ", "替えブラシ", "交換用", "フィルターのみ", "パーツのみ", "部品のみ", "消耗品", "専用袋", "カバーのみ", "別売り"]):
                    continue
                if price_val < 2000 and any(ng in raw_name for ng in ["スポンジ", "ブラシヘッド", "フィルター", "ノズル", "パット", "パッド"]):
                    continue

                items.append({
                    "itemCode": it.get("itemCode", ""),
                    "itemName": raw_name,
                    "itemPrice": price_val,
                    "itemCaption": raw_caption,
                    "shopName": shop_name,
                    "affiliateUrl": it.get("affiliateUrl", it.get("itemUrl", "")),
                    "reviewCount": it.get("reviewCount", 0),
                    "reviewAverage": it.get("reviewAverage", "0.0"),
                    "images": images[:4]
                })
    except Exception as e:
        print(f"[ERROR] 楽天API取得失敗 ({keyword}): {e}")
    return items

def call_gemini_or_llm(prompt: str, system_prompt: str) -> Optional[str]:
    """Gemini APIで生成する（キーは環境変数GEMINI_API_KEYのみ）"""
    if GEMINI_API_KEY:
        models = [
            "gemini-4-hydrogen",
            "gemini-3.8-flash",
            "gemini-3.7-flash",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
            "gemini-2.5-pro"
        ]
        random.shuffle(models)
        for m in models:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={GEMINI_API_KEY}"
                payload = {
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\n{prompt}"}]}],
                    "generationConfig": {"temperature": 0.7, "maxOutputTokens": 1000}
                }
                req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=15) as res:
                    res_data = json.loads(res.read().decode("utf-8"))
                    text = res_data["candidates"][0]["content"]["parts"][0]["text"]
                    if text:
                        return text.strip()
            except Exception as e:
                print(f"[DEBUG] Gemini ({m}) error: {e}")

    return None

OLD_TEMPLATE_PHRASES = [
    "楽天市場の最新実売データでも高い評価を集める人気モデル",
    "狭い部屋やワンルームでも動線を邪魔しない",
    "冬の暮らしの満足度を確実に引き上げてくれます",
]

def is_old_template_review(review_text: str) -> bool:
    if not review_text:
        return True
    return any(p in review_text for p in OLD_TEMPLATE_PHRASES)

def clean_product_title(raw_name: str, max_len: int = 36) -> str:
    raw = raw_name or ""
    # 型番抽出（例: EE-DE35, KI-RS40-W, FK-RD1, STP-102）
    model_m = re.search(r"\b([A-Z]{1,4}-[A-Z0-9]{2,6}(?:-[A-Z0-9]{1,3})?)\b", raw)
    model_no = model_m.group(1) if model_m else ""

    clean_n = raw
    clean_n = re.sub(r"【[^】]*】", " ", clean_n)
    clean_n = re.sub(r"\[[^\]]*\]", " ", clean_n)
    clean_n = re.sub(r"★[^★]*★", " ", clean_n)
    clean_n = re.sub(r"◆[^◆]*◆", " ", clean_n)
    clean_n = re.sub(r"\\[^/]*／", " ", clean_n)
    clean_n = re.sub(r"(?:\+\d+円|\d+[%％]OFF|BF限定|ブラックフライデー|スーパーSALE|お買い物マラソン|ポイント\d+倍|P\d+倍|期間限定|\d+日\d+:\d+迄|クーポン[^\s]*|送料無料|即納|あす楽|楽天\d+位|連続受賞|レビュー特典|お試し用[^\s]*|お手入れ簡単|公式|正規品|最新型|2025|2026)", " ", clean_n)
    clean_n = re.sub(r"[!！?？★◆●▲▼◎※＼／/|｜♪]", " ", clean_n)
    clean_n = re.sub(r"[「『]\s*[」』]", " ", clean_n)
    clean_n = " ".join(clean_n.split())
    if len(clean_n) > max_len:
        cut = clean_n[:max_len]
        last_space = cut.rfind(" ")
        if last_space > 12:
            clean_n = cut[:last_space]
    if model_no and model_no not in clean_n:
        clean_n = f"{clean_n} {model_no}".strip()
    return clean_n

def sanitize_text(text: str) -> str:
    if not text:
        return ""
    return text.replace("\ufffd", "").strip()

def generate_product_editorial(
    raw_name: str,
    caption: str,
    price: int,
    category: str,
    rank_num: int,
    review_count: int = 0,
    review_average: Any = "0.0",
    item_code: str = "",
) -> Dict[str, Any]:
    """楽天APIの実データ（商品名・説明文・価格・レビュー評価/件数）のみから事実ベースのエディトリアルを生成"""
    import math

    clean_n = sanitize_text(clean_product_title(raw_name, max_len=36))
    raw_name_s = sanitize_text(raw_name)
    caption_s = sanitize_text(caption)
    combined = f"{raw_name_s} {caption_s}"

    try:
        rev_avg = float(review_average or 0.0)
    except (ValueError, TypeError):
        rev_avg = 0.0
    try:
        rev_cnt = int(review_count or 0)
    except (ValueError, TypeError):
        rev_cnt = 0

    specs: List[str] = []
    watt_m = re.search(r"(?:消費電力|定格電力)?\s*[:：]?\s*(\d{2,4})\s*[WＷ]", combined)
    if watt_m:
        specs.append(f"消費電力: 約{watt_m.group(1)}W")

    size_m = re.search(r"約?\s*(\d+(?:\.\d+)?)\s*[×xX]\s*(\d+(?:\.\d+)?)(?:\s*[×xX]\s*(\d+(?:\.\d+)?))?\s*(cm|mm)", combined)
    if size_m:
        dim = f"{size_m.group(1)}×{size_m.group(2)}" + (f"×{size_m.group(3)}" if size_m.group(3) else "") + size_m.group(4)
        specs.append(f"サイズ: 約{dim}")

    weight_m = re.search(r"(?:重量|質量|重さ)?\s*[:：]?\s*約?\s*(\d+(?:\.\d+)?)\s*(kg|g)\b", combined, re.IGNORECASE)
    if weight_m:
        w_val = float(weight_m.group(1))
        w_unit = weight_m.group(2).lower()
        if w_unit == "kg" and 1.0 <= w_val <= 30.0:
            specs.append(f"重量: 約{weight_m.group(1)}{weight_m.group(2)}")

    feature_map = [
        ("タイマー", "タイマー機能"),
        ("リモコン", "リモコン対応"),
        ("温度調節", "温度調節機能"),
        ("丸洗い", "丸洗い対応"),
        ("洗える", "洗濯・丸洗い対応"),
        ("コードレス", "コードレス仕様"),
        ("充電式", "充電式"),
        ("静音", "静音設計"),
        ("自動オフ", "自動電源オフ"),
        ("転倒", "転倒時自動オフ"),
        ("ダニ", "ダニ対策機能"),
        ("スチーム", "スチーム機能"),
        ("伸縮", "伸縮・サイズ調整"),
        ("HEPA", "HEPAフィルター"),
        ("Type-C", "USB Type-C対応"),
    ]
    found_features: List[str] = []
    for kw, label in feature_map:
        if kw in combined and label not in found_features:
            found_features.append(label)

    if found_features:
        specs.append("搭載機能: " + " / ".join(found_features[:3]))

    avg_score = (rev_avg / 5.0) * 50.0 if rev_avg > 0 else 36.0
    cnt_score = min(25.0, math.log10(rev_cnt + 1) * 7.5)
    spec_score = min(15.0, len(specs) * 4.0 + len(found_features) * 2.0)
    tie_break = ((abs(hash(item_code or raw_name_s)) % 89) + 10) / 1000.0
    base_rate = round(min(99.8, max(60.0, 10.0 + avg_score + cnt_score + spec_score + tie_break)), 2)

    pros_list: List[str] = []
    if rev_avg >= 4.5 and rev_cnt >= 100:
        pros_list.append(f"楽天レビュー★{rev_avg:.2f}（{rev_cnt:,}件）の高い実売評価を獲得")
    elif rev_avg >= 4.0 and rev_cnt >= 10:
        pros_list.append(f"楽天レビュー★{rev_avg:.2f}（{rev_cnt:,}件）の堅実な評価を獲得")
    elif rev_cnt > 0:
        pros_list.append(f"楽天レビュー★{rev_avg:.2f}（{rev_cnt:,}件）の実売実績あり")
    else:
        pros_list.append(f"参考価格{price:,}円で導入しやすい実売価格帯")

    for feat in found_features[:2]:
        pros_list.append(f"商品仕様に「{feat}」を明記")

    if len(pros_list) < 2 and specs:
        pros_list.append(specs[0])

    cons_list: List[str] = []
    if watt_m and int(watt_m.group(1)) >= 800:
        cons_list.append(f"消費電力が{watt_m.group(1)}Wあるため、延長コードの定格容量（1500Wまで）に注意が必要です")
    elif price >= 25000:
        cons_list.append(f"実売価格が{price:,}円前後の上位モデルのため、必要な機能と予算のバランスを確認してください")
    else:
        cons_list.append("購入前に設置スペースの寸法と電源環境（コンセント位置・コード長）を確認しておくと安心です")

    if rev_cnt >= 200 and rev_avg >= 4.4:
        catchphrase = f"レビュー{rev_cnt:,}件超・★{rev_avg:.2f}の支持を集める定番モデル"
    elif rev_avg >= 4.5 and rev_cnt >= 20:
        catchphrase = f"満足度★{rev_avg:.2f}の高評価を記録した注目モデル"
    elif watt_m:
        catchphrase = f"消費電力約{watt_m.group(1)}W・{found_features[0] if found_features else category}対応モデル"
    elif found_features:
        catchphrase = f"{'・'.join(found_features[:2])}を備えた{price:,}円台の実用機"
    else:
        catchphrase = f"参考価格{price:,}円で導入できる{category}モデル"

    rev_part = f"楽天レビュー★{rev_avg:.2f}（{rev_cnt:,}件）" if rev_cnt > 0 else "楽天市場で流通中"
    spec_part = f"仕様面では{'・'.join(found_features[:2])}に対応しており、" if found_features else ""
    is_non_appliance = any(k in raw_name_s for k in ["着る毛布", "ルームウェア", "パジャマ", "ブランケット", "毛布"]) and "電気" not in raw_name_s
    unit_word = "1着" if is_non_appliance else "1台"
    model_word = "アイテム" if is_non_appliance else f"{category}モデル"
    review_text = (
        f"参考価格{price:,}円前後で販売されている{model_word}で、{rev_part}の実売データがあります。"
        f"{spec_part}用途や生活スタイルに合わせて検討しやすい{unit_word}です。"
        f"なお、{cons_list[0]}。"
    )

    return {
        "clean_name": clean_n,
        "rate": base_rate,
        "catchphrase": sanitize_text(catchphrase),
        "editorial_review": sanitize_text(review_text),
        "pros": [sanitize_text(p) for p in pros_list[:3]],
        "cons": [sanitize_text(c) for c in cons_list[:2]],
        "specs": [sanitize_text(s) for s in specs],
    }

def get_or_create_hub_data(slug: str, meta_info: Dict[str, Any]) -> Dict[str, Any]:
    """特集ハブのJSONデータを取得、なければ新規作成"""
    os.makedirs(DATA_DIR, exist_ok=True)
    file_path = os.path.join(DATA_DIR, f"{slug}.json")
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    initial_data = {
        "slug": slug,
        "title": meta_info.get("title", "最新家電特集"),
        "category": meta_info.get("category", "生活家電"),
        "keywords": meta_info.get("keywords", ["家電"]),
        "created_at": now_str,
        "updated_at": now_str,
        "items": []
    }
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(initial_data, f, ensure_ascii=False, indent=2)
    return initial_data

def save_hub_data(slug: str, data: Dict[str, Any]):
    file_path = os.path.join(DATA_DIR, f"{slug}.json")
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    # rate順に自動ソート（高い順でランキング形成）し、厳選TOP15にキャップして高品質維持
    data["items"] = sorted(data["items"], key=lambda x: x.get("rate", 0), reverse=True)[:15]
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def find_meta_info(slug: str) -> Dict[str, Any]:
    """genres_configからスラッグに対応するメタ定義（lead_text, buying_guide, faq_list等）を検索"""
    for m_list in SEASONAL_HUB_TEMPLATES.values():
        for t in m_list:
            if t["slug"] == slug:
                return t
    return {
        "slug": slug,
        "title": "クラカジ 家電検証・厳選比較特集",
        "category": "生活家電",
        "lead_text": "暮らしと家電検証チームが楽天市場の最新モデルを実機スペックから厳選。省エネ性能、設置サイズ、使い勝手を徹底比較し、本当に買うべきアイテムをご紹介します。",
        "buying_guide": [
            {"title": "設置スペースと生活動線に合ったサイズ選び", "desc": "部屋の広さや家具の配置に合わせ、動線を妨げないコンパクトかつ高効率なモデルを選びましょう。"},
            {"title": "1時間あたりの電気代と消費電力のバランス", "desc": "定格消費電力と省エネモードの有無を確認し、月々のランニングコストを抑えられる設計を重視します。"},
            {"title": "日常の使い勝手とお手入れのしやすさ", "desc": "給水やフィルター清掃、ゴミ捨てなど日々のメンテナンスがシンプルな構造を選ぶことが長続きの秘訣です。"}
        ],
        "faq_list": [
            {"q": "電気代を安く抑えるおすすめの使い方は？", "a": "エアコンなどの主暖房と組み合わせ、局所的に小型家電を併用することで全体の消費電力を賢く抑えられます。"},
            {"q": "安全機能で特に重視すべきポイントは？", "a": "転倒時自動オフ、過熱防止サーモスタット、チャイルドロックなど国内PSE安全基準の適合を必ず確認してください。"}
        ]
    }

def render_hub_html(slug: str, data: Dict[str, Any]):
    # 定型文ゼロ化済み記事はbot再生成で上書きしない（2026-12-13）
    _existing = None
    for _cand in [os.path.join(ARTICLES_DIR, f"{slug}.html"), os.path.join(ARTICLES_DIR, "cluster", f"{slug}.html")]:
        if os.path.exists(_cand):
            _existing = _cand
            break
    if _existing is not None and 'data-template-zero="1"' in open(_existing, encoding="utf-8", errors="ignore").read():
        print(f"[guard] skip re-render of template-zero article: {slug}")
        return
    """JSONデータからクラカジ統一デザインの特集記事HTMLを自動生成（高品質エディトリアル版）"""
    items = data.get("items", [])
    title = data.get("title", "")
    category = data.get("category", "")
    updated_at = data.get("updated_at", "")
    count = len(items)

    meta_def = find_meta_info(slug)
    lead_text = data.get("lead_text") or meta_def.get("lead_text", "")
    meta_desc = sanitize_text(lead_text)
    if len(meta_desc) > 130:
        cut_d = meta_desc[:130]
        if "。" in cut_d:
            meta_desc = cut_d[:cut_d.rfind("。") + 1]
    buying_guides = meta_def.get("buying_guide", [])
    faq_list = data.get("faq_list") or meta_def.get("faq_list", [])

    og_img = items[0]["images"][0] if items and items[0].get("images") else "https://kurakaji.vercel.app/favicon.svg"
    room_map = {
        "cleaning": "https://room.rakuten.co.jp/jack555/1800012939523382",
        "party": "https://room.rakuten.co.jp/jack555/1800012931534170",
        "futon": "https://room.rakuten.co.jp/jack555/1800012931202227",
        "relax": "https://room.rakuten.co.jp/jack555/1800012931202227",
    }
    related_pool = {
        "futon": [
            ("/articles/compact-futon-dryer-best10.html", "🛌 布団乾燥機", "冷たい布団を一瞬でホカホカに！小型布団乾燥機TOP10"),
            ("/articles/futon-vacuum-cleaner-best7.html", "🧹 ダニ対策", "布団クリーナーおすすめTOP7｜吸引力とUV除菌を比較"),
            ("/articles/compact-ceramic-heater-best7.html", "🔥 寝室暖房", "スイッチ2秒で即暖！小型セラミックヒーターおすすめTOP7"),
            ("/articles/cluster/winter-electricity-bill-saving-hacks.html", "💡 節電術", "冬の電気代を劇的に下げる節電ハックまとめ"),
        ],
        "condensation": [
            ("/articles/compact-window-radiator-best7.html", "🪟 結露対策", "結露防止ヒーター（窓下ヒーター）おすすめTOP7"),
            ("/articles/november-clothes-dryer-dehumidifier.html", "💧 除湿・部屋干し", "冬の部屋干し・結露対策！衣類乾燥除湿機特集"),
            ("/articles/compact-ceramic-heater-best7.html", "🔥 暖房", "スイッチ2秒で即暖！小型セラミックヒーターおすすめTOP7"),
            ("/articles/circulator-clothes-drying-best7.html", "🌀 空気循環", "部屋干し臭ゼロ！サーキュレーターおすすめTOP7"),
        ],
        "cleaning": [
            ("/articles/cordless-vacuum-best7.html", "🧹 掃除機", "一人暮らし向けコードレス掃除機おすすめTOP7"),
            ("/articles/robot-vacuum-best7.html", "🤖 ロボット掃除機", "省スペース対応ロボット掃除機おすすめTOP7"),
            ("/articles/futon-vacuum-cleaner-best7.html", "🛏️ 寝具清掃", "布団クリーナーおすすめTOP7｜吸引力とUV除菌を比較"),
            ("/articles/circulator-clothes-drying-best7.html", "🌀 換気・乾燥", "部屋干し臭ゼロ！サーキュレーターおすすめTOP7"),
        ],
        "humidifier": [
            ("/articles/november-humidifier-dryness-prevention.html", "💧 加湿器", "加湿器おすすめ人気特集｜乾燥・ウイルス対策"),
            ("/articles/compact-air-purifier-best7.html", "🍃 空気清浄機", "省スペース空気清浄機おすすめTOP7"),
            ("/articles/compact-window-radiator-best7.html", "🪟 結露対策", "結露防止ヒーター（窓下ヒーター）おすすめTOP7"),
            ("/articles/cluster/winter-electricity-bill-saving-hacks.html", "💡 節電術", "冬の電気代を劇的に下げる節電ハックまとめ"),
        ],
        "party": [
            ("/articles/compact-rice-cooker-best7.html", "🍚 調理家電", "一人暮らし向け小型炊飯器・マルチクッカーTOP7"),
            ("/articles/compact-electric-kettle-best7.html", "☕ ケトル", "電気ケトルおすすめTOP7｜温度調節・省エネ比較"),
            ("/articles/compact-microwave-best7.html", "🍲 電子レンジ", "省スペース電子レンジおすすめTOP7"),
            ("/articles/cluster/winter-electricity-bill-saving-hacks.html", "💡 節電術", "冬の電気代を劇的に下げる節電ハックまとめ"),
        ],
        "relax": [
            ("/articles/november-electric-blanket-carpet.html", "🛏️ 電気毛布", "電気毛布・ホットカーペット特集｜快眠・節電"),
            ("/articles/compact-futon-dryer-best10.html", "🛌 布団乾燥機", "冷たい布団を一瞬でホカホカに！小型布団乾燥機TOP10"),
            ("/articles/desk-panel-heater-best10.html", "🔥 デスク暖房", "デスク下パネルヒーターおすすめTOP10"),
            ("/articles/cluster/winter-electricity-bill-saving-hacks.html", "💡 節電術", "冬の電気代を劇的に下げる節電ハックまとめ"),
        ],
    }
    selected_rel = related_pool["relax"]
    for rk, rv in related_pool.items():
        if rk in slug:
            selected_rel = rv
            break
    spinoff_links = data.get("spinoff_links", [])
    combined_rel = list(spinoff_links) + [x for x in selected_rel if x[0] not in {s[0] for s in spinoff_links}]
    related_guides_html = "".join([
        f'<a href="{u}" style="background: #fff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 16px; text-decoration: none; color: inherit; display: block; transition: all 0.2s ease;"><span style="color: #0284c7; font-size: 0.75rem; font-weight: 800; display: block; margin-bottom: 6px;">{tag}</span><span style="font-weight: 700; font-size: 0.92rem; color: #0f172a; line-height: 1.5; display: block;">{t}</span></a>'
        for u, tag, t in combined_rel[:4]
    ])
    room_url = "https://room.rakuten.co.jp/jack555/1800012931202227"
    for rk, rv in room_map.items():
        if rk in slug:
            room_url = rv
            break
    gs_list = list(data.get("guide_sections", []))
    if len(gs_list) < 3:
        gs_list.append({
            "heading": "購入前の設置スペース・電気代・安全性の最終確認",
            "body": "本体サイズ（幅・奥行・高さ）とコンセント位置、延長コードを使う場合の定格容量（1500W以内）を事前に確認しておくと、届いたその日から安全・快適に活用できます。"
        })
        data["guide_sections"] = gs_list

    if not buying_guides and gs_list:
        buying_guides = [
            {"title": gs.get("heading") or gs.get("title", ""), "desc": gs.get("body") or gs.get("desc", "")}
            for gs in gs_list[:3]
        ]

    # Buying Guide HTML
    guide_cards_html = ""
    for idx, g in enumerate(buying_guides, start=1):
        guide_cards_html += f"""
        <div class="guide-card">
          <div class="guide-num">POINT 0{idx}</div>
          <h3>{g['title']}</h3>
          <p>{g['desc']}</p>
        </div>
        """

    # ランキングテーブル行
    table_rows = ""
    for idx, item in enumerate(items[:10], start=1):
        clean_name = item.get("clean_name") or clean_product_title(item.get("itemName", ""), 36)
        price = f"{item.get('itemPrice', 0):,}円"
        rate = item.get("rate", 90)
        aff_url = item.get("affiliateUrl", "#")
        highlight_class = "highlight" if idx <= 3 else ""
        rev_avg_disp = item.get("reviewAverage", "0.0")
        rev_cnt_disp = int(item.get("reviewCount", 0) or 0)
        rev_cell = f"★{rev_avg_disp} ({rev_cnt_disp:,}件)" if rev_cnt_disp > 0 else "実売データあり"
        table_rows += f"""
        <tr class="{highlight_class}">
          <td style="font-weight:800; text-align:center; white-space:nowrap;">第{idx}位</td>
          <td><a href="#rank-{idx}" style="color:#0f172a; text-decoration:none; font-weight:700;">{clean_name}</a></td>
          <td style="color:#e11d48; font-weight:800; white-space:nowrap;">{price}</td>
          <td style="font-weight:700; color:#475569; white-space:nowrap; font-size:0.85rem;">{rev_cell}</td>
          <td style="font-weight:800; color:#0d9488; white-space:nowrap;">{rate}点</td>
          <td style="white-space:nowrap;"><a href="{aff_url}" target="_blank" rel="noopener noreferrer nofollow" style="color:#0284c7; font-weight:700;">楽天詳細 ↗</a></td>
        </tr>
        """

    # ランキング詳細カード
    cards_html = ""
    for idx, item in enumerate(items, start=1):
        clean_name = item.get("clean_name") or clean_product_title(item.get("itemName", ""), 36)
        catchphrase = item.get("catchphrase", "")
        rate = item.get("rate", 90)
        price = f"{item.get('itemPrice', 0):,}円"
        review = item.get("editorial_review", "")
        pros = item.get("pros", [])
        cons = item.get("cons", [])
        specs = item.get("specs", [])
        aff_url = item.get("affiliateUrl", "#")
        images = item.get("images", [])

        badge_class = "top1" if idx == 1 else ("top2" if idx == 2 else ("top3" if idx == 3 else "default"))
        badge_label = f"おすすめ第{idx}位（総合スコア: {rate}点）"

        gallery_html = "".join([f'<img src="{img}" alt="{clean_name}" loading="lazy" />' for img in images[:3]])
        pros_html = "".join([f'<li>{p}</li>' for p in pros])
        cons_html = "".join([f'<li>{c}</li>' for c in cons])
        rev_avg_c = item.get("reviewAverage", "0.0")
        rev_cnt_c = int(item.get("reviewCount", 0) or 0)
        rev_str = f"★{rev_avg_c}（{rev_cnt_c:,}件）" if rev_cnt_c > 0 else "実売データ確認済み"
        base_specs = f"<li>・<strong>参考価格</strong>: {price}</li><li>・<strong>楽天レビュー</strong>: {rev_str}</li>"
        extra_specs = "".join([f'<li>・<strong>{s.split(":")[0] if ":" in s else "仕様"}</strong>: {s.split(":", 1)[1] if ":" in s else s}</li>' for s in specs]) if specs else ""
        specs_html = base_specs + extra_specs

        cards_html += f"""
        <section class="rank-card" id="rank-{idx}">
          <div class="rank-badge-wrap">
            <div class="rank-badge {badge_class}">#{idx}</div>
            <span class="rank-badge-label">{badge_label}</span>
          </div>
          <h2 class="rank-item-title">第{idx}位：{clean_name}</h2>
          {f'<div style="font-weight:700; color:#0d9488; margin-bottom:1.1rem; font-size:1.05rem;">【注目】{catchphrase}</div>' if catchphrase else ''}

          <div class="rank-gallery">
            {gallery_html}
          </div>

          <div class="deep-review-box">
            <h4></h4>
            <p>{review}</p>
          </div>

          <div class="pros-cons-grid">
            <div class="pros-box">
              <h5>ここが優れている点（メリット）</h5>
              <ul>{pros_html}</ul>
            </div>
            <div class="cons-box">
              <h5>購入前に知っておきたいポイント</h5>
              <ul>{cons_html}</ul>
            </div>
          </div>

          <ul class="specs-list">
            {specs_html}
          </ul>

          <div class="rank-cta-row">
            <div>
              <span style="font-size:0.75rem; color:#64748b; display:block;">楽天市場 参考価格（税込）</span>
              <span class="rank-price">{price}</span>
            </div>
            <a href="{aff_url}" target="_blank" rel="noopener noreferrer nofollow" class="rank-cta-btn">
              <span>楽天市場で最新価格・在庫を見る</span>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
            </a>
          </div>
        </section>
        """

    # FAQ HTML & LD+JSON Entities
    faq_html = ""
    faq_entities = []
    for f_item in faq_list:
        faq_entities.append({
            "@type": "Question",
            "name": f_item["q"],
            "acceptedAnswer": {
                "@type": "Answer",
                "text": f_item["a"]
            }
        })
        faq_html += f"""
        <div class="faq-item">
          <div class="faq-q"><span>Q.</span> {f_item['q']}</div>
          <div class="faq-a">A. {f_item['a']}</div>
        </div>
        """

    faq_json_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": faq_entities
    }, ensure_ascii=False)

    breadcrumb_json_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            { "@type": "ListItem", "position": 1, "name": "ホーム", "item": "https://kurakaji.vercel.app/" },
            { "@type": "ListItem", "position": 2, "name": category, "item": f"https://kurakaji.vercel.app/#editorial" },
            { "@type": "ListItem", "position": 3, "name": title, "item": f"https://kurakaji.vercel.app/articles/{slug}.html" }
        ]
    }, ensure_ascii=False)

    article_json_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Article",
        "@id": f"https://kurakaji.vercel.app/articles/{slug}.html#article",
        "isPartOf": {
            "@type": "WebSite",
            "@id": "https://kurakaji.vercel.app/#website",
            "name": "クラカジ",
            "url": "https://kurakaji.vercel.app/"
        },
        "headline": f"{title} | クラカジ",
        "description": meta_desc,
        "image": [og_img],
        "datePublished": data.get("published_at") or ("2026-12-02T09:00:00+09:00" if slug.startswith("december-") else "2026-11-15T09:00:00+09:00"),
        "dateModified": f"{updated_at}:00+09:00" if len(updated_at) == 16 else "2026-11-15T19:00:00+09:00",
        "mainEntityOfPage": f"https://kurakaji.vercel.app/articles/{slug}.html",
        "author": {
            "@type": "Organization",
            "@id": "https://kurakaji.vercel.app/#organization",
            "name": "クラカジ 暮らしと家電検証チーム",
            "url": "https://kurakaji.vercel.app/about.html"
        },
        "publisher": {
            "@type": "Organization",
            "@id": "https://kurakaji.vercel.app/#organization",
            "name": "クラカジ",
            "logo": {
                "@type": "ImageObject",
                "url": "https://kurakaji.vercel.app/favicon.svg"
            }
        },
        "inLanguage": "ja"
    }, ensure_ascii=False)

    # Sister-site (kurakaji-goods) body link: keep across regenerations
    if any(k in slug for k in ("cleaning", "futon", "laundry", "dehumidifier")):
        goods_path, goods_label = "/categories/laundry-cleaning/", "洗濯・掃除特集"
    elif any(k in slug for k in ("kitchen", "nabe", "party", "cooking", "hotplate")):
        goods_path, goods_label = "/categories/kitchen/", "キッチン特集"
    elif "kotatsu" in slug:
        goods_path, goods_label = "/categories/storage/", "収納特集"
    elif any(k in slug for k in ("humidifier", "heating", "blanket", "condensation", "window")):
        goods_path, goods_label = "/articles/winter-dry-cold/", "冬の乾燥・寒さ対策特集"
    elif "gift" in slug or "relax" in slug:
        goods_path, goods_label = "/articles/petit-gift/", "プチギフト特集"
    else:
        goods_path, goods_label = "/categories/interior/", "インテリア・置物特集"
    goods_aside = (
        '<aside data-kurakaji-goods="1" style="margin: 2.5rem auto; max-width: 860px; background: #fffbeb; '
        'border: 1.5px solid #fcd34d; border-radius: 14px; padding: 1.1rem 1.3rem;">'
        '<p style="margin: 0; font-size: 0.92rem; line-height: 1.8; color: #451a03;">'
        '関連グッズは姉妹サイト'
        f'<a href="https://kurakaji-goods.pages.dev{goods_path}" target="_blank" rel="noopener" '
        f'style="color: #b45309; font-weight: 800; text-decoration: underline;">「クラカジ便利グッズ店」の{goods_label}</a>'
        'でも紹介しています。</p></aside>'
    )

    html_content = f"""<!DOCTYPE html>
<html lang="ja" prefix="og: http://ogp.me/ns#">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} | クラカジ</title>
  <meta name="description" content="{title}。一人暮らしからファミリーまで失敗しない選び方3つのポイント、電気代計算、おすすめ実力派アイテムTOP{count}を徹底比較。" />
  <link rel="canonical" href="https://kurakaji.vercel.app/articles/{slug}.html" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="icon" type="image/x-icon" href="/favicon.ico" />

  <!-- OGP & Twitter Cards -->
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{title} | クラカジ" />
  <meta property="og:description" content="{title}。プロが教える後悔しない選び方と厳選おすすめモデル比較。" />
  <meta property="og:url" content="https://kurakaji.vercel.app/articles/{slug}.html" />
  <meta property="og:site_name" content="クラカジ" />
  <meta property="og:image" content="{og_img}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title} | クラカジ" />
  <meta name="twitter:description" content="{title}。プロが教える後悔しない選び方と厳選おすすめモデル比較。" />
  <meta name="twitter:image" content="{og_img}" />

  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800;900&family=Noto+Sans+JP:wght@400;500;700;800;900&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="/src/style.css" />
  <style>
    .article-container {{ max-width: 880px; margin: 0 auto; padding: 2rem 1.25rem 5rem; }}
    .breadcrumb-nav {{ font-size: 0.85rem; color: #64748b; margin-bottom: 1.5rem; display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; }}
    .breadcrumb-nav a {{ color: #0d9488; text-decoration: none; font-weight: 600; }}
    .breadcrumb-nav a:hover {{ text-decoration: underline; }}
    .breadcrumb-sep {{ color: #94a3b8; }}

    .article-header {{ margin-bottom: 2.5rem; border-bottom: 1px solid #e2e8f0; padding-bottom: 2rem; }}
    .article-tag {{ display: inline-block; padding: 0.35rem 0.9rem; border-radius: 9999px; background-color: #ccfbf1; color: #0f766e; font-size: 0.82rem; font-weight: 800; margin-bottom: 1rem; border: 1px solid rgba(13, 148, 136, 0.2); }}
    .article-title {{ font-size: 1.95rem; font-weight: 800; line-height: 1.45; color: #0f172a; margin-bottom: 1.2rem; }}
    .article-meta {{ display: flex; flex-wrap: wrap; gap: 1.25rem; font-size: 0.85rem; color: #64748b; margin-bottom: 1.5rem; }}
    .article-lead {{ font-size: 1.05rem; line-height: 1.85; color: #334155; background: #ffffff; padding: 1.75rem; border-radius: 12px; border-left: 5px solid #0d9488; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
    
    /* Guide Section */
    .guide-box {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 2rem; margin: 2.5rem 0; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
    .guide-box h2 {{ font-size: 1.35rem; font-weight: 800; margin-bottom: 1.5rem; border-bottom: 2px solid #0d9488; padding-bottom: 0.5rem; color: #0f172a; }}
    .guide-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1.25rem; }}
    .guide-card {{ background: #f8fafc; padding: 1.25rem; border-radius: 12px; border: 1px solid #e2e8f0; }}
    .guide-num {{ font-weight: 900; font-size: 1.2rem; color: #0d9488; margin-bottom: 0.4rem; }}
    .guide-card h3 {{ font-size: 1.05rem; font-weight: 800; margin-bottom: 0.5rem; color: #0f172a; }}
    .guide-card p {{ font-size: 0.9rem; color: #475569; line-height: 1.65; margin: 0; }}

    /* Compare Table */
    .compare-table-box {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 2rem; margin: 2.5rem 0; box-shadow: 0 1px 3px rgba(0,0,0,0.05); overflow-x: auto; }}
    .compare-table-box h2 {{ font-size: 1.35rem; font-weight: 800; margin-bottom: 1.25rem; color: #0f172a; border-bottom: 2px solid #0d9488; padding-bottom: 0.5rem; }}
    .styled-table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; text-align: left; }}
    .styled-table th {{ background: #f1f5f9; color: #1e293b; padding: 0.75rem 1rem; font-weight: 700; border-bottom: 2px solid #e2e8f0; white-space: nowrap; }}
    .styled-table td {{ padding: 0.75rem 1rem; border-bottom: 1px solid #e2e8f0; color: #334155; }}
    .styled-table tr.highlight {{ background: #f0fdfa; font-weight: 600; }}

    /* Rank Cards */
    .rank-card {{ background: #ffffff; border-radius: 16px; border: 1.5px solid #e2e8f0; padding: 2.25rem; margin-bottom: 3rem; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); scroll-margin-top: 5rem; }}
    .rank-badge-wrap {{ display: flex; align-items: center; gap: 0.75rem; margin-bottom: 1rem; }}
    .rank-badge {{ width: 48px; height: 48px; border-radius: 9999px; display: flex; align-items: center; justify-content: center; font-size: 1.35rem; font-weight: 900; background: #e2e8f0; color: #334155; }}
    .rank-badge.top1 {{ background: linear-gradient(135deg, #f59e0b, #d97706); color: #fff; box-shadow: 0 4px 10px rgba(245, 158, 11, 0.35); }}
    .rank-badge.top2 {{ background: linear-gradient(135deg, #94a3b8, #64748b); color: #fff; }}
    .rank-badge.top3 {{ background: linear-gradient(135deg, #b45309, #78350f); color: #fff; }}
    .rank-badge-label {{ font-size: 0.88rem; font-weight: 800; color: #0d9488; }}
    .rank-item-title {{ font-size: 1.45rem; font-weight: 800; line-height: 1.45; color: #0f172a; margin-bottom: 1rem; }}
    
    .rank-gallery {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.75rem; margin-bottom: 1.5rem; }}
    .rank-gallery img {{ width: 100%; height: 200px; object-fit: contain; background: #fff; border-radius: 8px; border: 1px solid #e2e8f0; padding: 4px; }}
    
    .deep-review-box {{ background: #f8fafc; border-radius: 10px; border: 1px solid #e2e8f0; padding: 1.25rem 1.5rem; margin-bottom: 1.5rem; }}
    .deep-review-box h4 {{ font-size: 1.05rem; font-weight: 800; color: #0f172a; margin-bottom: 0.6rem; }}
    .deep-review-box p {{ font-size: 0.95rem; line-height: 1.75; color: #334155; margin: 0; }}

    .pros-cons-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }}
    .pros-box {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 10px; padding: 1.15rem; }}
    .pros-box h5 {{ font-size: 0.95rem; font-weight: 800; color: #166534; margin: 0 0 0.5rem 0; }}
    .pros-box ul, .cons-box ul {{ list-style: none; padding: 0; margin: 0; font-size: 0.88rem; line-height: 1.65; }}
    .pros-box li::before {{ content: "✔ "; color: #16a34a; font-weight: 800; }}
    .cons-box {{ background: #fff1f2; border: 1px solid #fecdd3; border-radius: 10px; padding: 1.15rem; }}
    .cons-box h5 {{ font-size: 0.95rem; font-weight: 800; color: #9f1239; margin: 0 0 0.5rem 0; }}
    .cons-box li::before {{ content: "▲ "; color: #e11d48; font-weight: 800; }}

    .specs-list {{ list-style: none; background: #f8fafc; padding: 1rem 1.25rem; border-radius: 8px; margin-bottom: 1.5rem; font-size: 0.88rem; color: #334155; line-height: 1.7; }}
    .specs-list li {{ margin-bottom: 0.35rem; }}

    .rank-cta-row {{ display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 1rem; padding-top: 1.5rem; border-top: 1px solid #e2e8f0; }}
    .rank-price {{ font-size: 1.45rem; font-weight: 900; color: #e11d48; }}
    .rank-cta-btn {{ background: #e11d48; color: #ffffff; padding: 0.85rem 2rem; border-radius: 9999px; font-weight: 800; font-size: 0.98rem; display: inline-flex; align-items: center; gap: 0.5rem; text-decoration: none; box-shadow: 0 4px 14px rgba(225, 29, 72, 0.28); transition: all 0.15s ease; }}
    .rank-cta-btn:hover {{ background: #be123c; transform: translateY(-2px); box-shadow: 0 6px 18px rgba(225, 29, 72, 0.38); }}

    /* FAQ Section */
    .faq-box {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 2rem; margin: 3.5rem 0; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }}
    .faq-box h2 {{ font-size: 1.35rem; font-weight: 800; margin-bottom: 1.5rem; border-bottom: 2px solid #0d9488; padding-bottom: 0.5rem; color: #0f172a; }}
    .faq-item {{ margin-bottom: 1.5rem; border-bottom: 1px solid #e2e8f0; padding-bottom: 1.25rem; }}
    .faq-item:last-child {{ border-bottom: none; margin-bottom: 0; padding-bottom: 0; }}
    .faq-q {{ font-size: 1.05rem; font-weight: 800; color: #0f172a; margin-bottom: 0.6rem; display: flex; gap: 0.5rem; align-items: baseline; }}
    .faq-q span {{ color: #0d9488; font-size: 1.25rem; font-weight: 900; }}
    .faq-a {{ font-size: 0.95rem; color: #475569; line-height: 1.75; padding-left: 1.75rem; }}

    @media (max-width: 640px) {{
      .article-title {{ font-size: 1.45rem; }}
      .rank-card {{ padding: 1.25rem; }}
      .rank-gallery img {{ height: 110px; }}
      .rank-cta-btn {{ width: 100%; justify-content: center; }}
    }}
  </style>

  <!-- Schema.org Article Structured Data -->
  <script type="application/ld+json">
  {article_json_ld}
  </script>

  <!-- Schema.org BreadcrumbList -->
  <script type="application/ld+json">
  {breadcrumb_json_ld}
  </script>

  <!-- Schema.org FAQPage -->
  <script type="application/ld+json">
  {faq_json_ld}
  </script>
</head>
<body>
  <header style="background: #fff; border-bottom: 1px solid #e2e8f0; position: sticky; top: 0; z-index: 100;">
    <div style="max-width: 1100px; margin: 0 auto; padding: 12px 20px; display: flex; align-items: center; justify-content: space-between;">
      <a href="/" style="text-decoration: none; display: flex; align-items: center; gap: 8px;">
        <span style="font-size: 1.35rem; font-weight: 900; color: #0f172a; letter-spacing: -0.02em;">クラカジ</span>
        <span style="font-size: 0.72rem; background: #0d9488; color: #fff; padding: 2px 8px; border-radius: 9999px; font-weight: 700;">KURAKAJI</span>
      </a>
      <nav style="display: flex; gap: 16px; font-size: 0.88rem; font-weight: 600;">
        <a href="/" style="color: #64748b; text-decoration: none;">ホーム</a>
        <a href="/#editorial" style="color: #64748b; text-decoration: none;">特集一覧</a>
        <a href="/about.html" style="color: #64748b; text-decoration: none;">編集方針</a>
        <a href="https://rakukaji.base.shop" target="_blank" rel="noopener" style="color: #ea580c; font-weight: 800; text-decoration: none;">ショップ</a>
      </nav>
    </div>
  </header>

  <div class="article-container">
    <nav class="breadcrumb-nav">
      <a href="/">ホーム</a>
      <span class="breadcrumb-sep">/</span>
      <a href="/#editorial">{category}</a>
      <span class="breadcrumb-sep">/</span>
      <span>{title}</span>
    </nav>

    <header class="article-header">
      <span class="article-tag">{category}・暮らしの家電検証特集</span>
      <p style="font-size:0.8rem; color:#64748b; margin:0 0 0.5rem 0; font-weight:600;">※当記事はアフィリエイト広告（PR）を含みます。</p>
      <h1 class="article-title">{title}</h1>
      <div class="article-meta">
        <span>最終更新: {updated_at}</span>
        <span>検証執筆: クラカジ 暮らしと家電検証チーム</span>
        <span>掲載数: 厳選{count}選</span>
      </div>
      <div class="article-lead">
        {lead_text}
      </div>
    </header>

    <!-- Buying Guide Section -->
    <section class="guide-box">
      <h2></h2>
      <div class="guide-grid">
        {guide_cards_html}
      </div>
    </section>

    <!-- Comparison Table Section -->
    <div class="compare-table-box">
      <h2>おすすめモデル早見比較表（総合評価順）</h2>
      <table class="styled-table">
        <thead>
          <tr>
            <th style="white-space:nowrap;">順位</th>
            <th>モデル名</th>
            <th style="white-space:nowrap;">参考価格</th>
            <th style="white-space:nowrap;">楽天評価</th>
            <th style="white-space:nowrap;">独自スコア</th>
            <th style="white-space:nowrap;">詳細</th>
          </tr>
        </thead>
        <tbody>
          {table_rows}
        </tbody>
      </table>
      <p style="font-size:0.78rem; color:#64748b; margin-top:0.6rem; line-height:1.5;">※独自スコア（100点満点）は、楽天レビュー評価（50点）・レビュー件数（25点）・仕様充実度等（25点）の実売データに基づき算出しています。</p>
    </div>
    <div style="margin: 1.5rem 0 2.5rem; padding: 1.25rem 1.5rem; background: linear-gradient(135deg, #fff1f2 0%, #ffe4e6 100%); border: 1.5px solid #fda4af; border-radius: 12px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem;">
      <div>
        <span style="display: inline-block; background: #e11d48; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 2px 8px; border-radius: 9999px; margin-bottom: 6px;"></span>
        <p style="margin: 0; font-size: 0.9rem; color: #334155; font-weight: 600;">{category}の関連アイテムを編集部の楽天ROOMコレクションでもまとめてチェックできます。</p>
      </div>
      <a href="{room_url}" target="_blank" rel="noopener noreferrer" style="background: #e11d48; color: #fff; padding: 10px 18px; border-radius: 9999px; font-weight: 800; font-size: 0.85rem; text-decoration: none; white-space: nowrap;">楽天ROOMを見る（PR） →</a>
    </div>

    <!-- Product Rankings Detail -->
    <div style="margin: 3.5rem 0 2rem;">
      <h2 style="font-size: 1.55rem; font-weight: 800; color: #0f172a; margin-bottom: 1.75rem; border-left: 5px solid #0d9488; padding-left: 14px;">
        おすすめランキング詳細（厳選{count}アイテム）
      </h2>
      {cards_html}
    </div>

    <!-- FAQ Section -->
    <section class="faq-box">
      <h2>よくある質問（FAQ）</h2>
      {faq_html}
    </section>

    <!-- Editorial Credibility Box -->
    <div style="background: #f8fafc; border: 1.5px solid #e2e8f0; border-radius: 16px; padding: 24px; margin-top: 40px;">
      <div style="display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap;">
        <div style="flex: 1; min-width: 250px;">
          <h4 style="margin: 0 0 6px 0; font-size: 1.05rem; font-weight: 800; color: #0f172a;">記事執筆・検証：クラカジ 暮らしと家電検証チーム</h4>
          <p style="margin: 0 0 10px 0; font-size: 0.88rem; color: #64748b; line-height: 1.65;">
            
          </p>
          <div style="font-size: 0.82rem; color: #0284c7; font-weight: 700;">
            <a href="/about.html" style="color: inherit; text-decoration: none;">▶ クラカジの検証基準・編集方針について</a>
          </div>
        </div>
      </div>
    </div>

    {goods_aside}

    <!-- Article Footer CTA -->
    <div class="article-footer-cta" style="margin-top: 45px; background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%); color: #fff; padding: 35px 25px; border-radius: 20px; text-align: center; box-shadow: 0 10px 25px rgba(0,0,0,0.15);">
      <h3 style="font-size: 1.4rem; font-weight: 800; margin-bottom: 12px; color: #f8fafc;"></h3>
      <p style="font-size: 0.92rem; color: #94a3b8; max-width: 600px; margin: 0 auto 22px; line-height: 1.7;">
        
      </p>
      <div style="display: flex; gap: 15px; justify-content: center; flex-wrap: wrap;">
        <a href="/" style="background: #0284c7; color: #fff; padding: 12px 28px; border-radius: 9999px; text-decoration: none; font-weight: 700; font-size: 0.95rem; display: inline-flex; align-items: center; gap: 8px;">
          トップページへ戻る
        </a>
      </div>
    </div>

    <!-- Related Articles -->
    <div style="margin-top: 50px; padding: 28px 24px; background: #f8fafc; border: 1.5px solid #e2e8f0; border-radius: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.03);">
      <h3 style="font-size: 1.2rem; font-weight: 800; color: #0f172a; margin-top: 0; margin-bottom: 18px; display: flex; align-items: center; gap: 8px;">
        <span style="display: inline-block; width: 4px; height: 18px; background: #0284c7; border-radius: 2px;"></span>
        あわせて読みたい厳選ガイド（おすすめ4選）
      </h3>
      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px;">
        {related_guides_html}
      </div>
    </div>
  </div>

  <footer class="site-footer">
    <div class="footer-inner">
      <div class="footer-brand-note">
        <strong style="color: #fff; font-size: 1.05rem;">クラカジ (KURAKAJI)</strong>
        <p style="margin-top: 0.4rem; color: #94a3b8; font-size: 0.85rem;">
          暮らしをスマートにする小型家電・生活雑貨家電のセレクトカタログメディア。<br />
          ※当サイトはアフィリエイト広告を利用して商品をご紹介しています。
        </p>
      </div>
      <nav class="footer-nav" aria-label="フッターリンク">
        <a href="/about.html">クラカジについて・編集部紹介</a>
        <a href="/terms.html">利用規約</a>
        <a href="/privacy.html">プライバシーポリシー</a>
        <a href="https://rakukaji.base.shop" target="_blank" rel="noopener">公式ショップ（BASE）</a>
        <a href="https://kurakaji-goods.pages.dev/" target="_blank" rel="noopener">クラカジ便利グッズ店</a>
      </nav>
      <div class="copyright" style="margin-top: 1.5rem; font-size: 0.78rem; color: #64748b;">
        &copy; 2026 クラカジ (Kurakaji) All Rights Reserved.
      </div>
    </div>
  </footer>

  <aside class="floating-share-bar" aria-label="記事を共有" style="position: fixed; bottom: 14px; left: 14px; z-index: 9999; transform: scale(0.9); transform-origin: bottom left; display: flex; gap: 10px; align-items: center; background: rgba(15,23,42,0.92); backdrop-filter: blur(8px); padding: 8px 14px; border-radius: 9999px; box-shadow: 0 10px 25px rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15);">
    <a href="https://bsky.app/intent/compose?text=%E3%82%AF%E3%83%A9%E3%82%AC%E3%82%B8%E3%81%AE%E8%A8%98%E4%BA%8B%E3%82%92%E3%83%81%E3%82%A7%E3%83%83%E3%82%AF%EF%BC%81" target="_blank" rel="noopener" style="display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: 50%; background: #0085ff; color: #fff; text-decoration: none; font-size: 0.85rem; font-weight: 900;" title="Blueskyで共有">Bsky</a>
    <a href="https://social-plugins.line.me/lineit/share?url=https%3A%2F%2Fkurakaji.vercel.app" target="_blank" rel="noopener" style="display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: 50%; background: #06c755; color: #fff; text-decoration: none; font-size: 0.85rem; font-weight: 900;" title="LINEで送る">L</a>
    <a href="https://b.hatena.ne.jp/entry/s/kurakaji.vercel.app" target="_blank" rel="noopener" style="display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: 50%; background: #00a4de; color: #fff; text-decoration: none; font-size: 0.85rem; font-weight: 900;" title="はてなブックマークに追加">B!</a>
  </aside>

  <script>
  document.addEventListener('DOMContentLoaded', function() {{
    const progressBar = document.createElement('div');
    progressBar.id = 'reading-progress-bar';
    progressBar.style.cssText = 'position:fixed;top:0;left:0;height:4px;background:linear-gradient(90deg,#0d9488,#f59e0b);width:0%;z-index:99999;transition:width 0.1s ease-out;';
    document.body.appendChild(progressBar);

    window.addEventListener('scroll', function() {{
      const totalHeight = document.documentElement.scrollHeight - window.innerHeight;
      const progress = (window.pageYOffset / totalHeight) * 100;
      progressBar.style.width = Math.min(100, Math.max(0, progress)) + '%';
    }});

    const container = document.querySelector('.article-container');
    if (container && !document.getElementById('auto-toc-box')) {{
      const headings = container.querySelectorAll('h2');
      if (headings.length >= 3) {{
        const tocBox = document.createElement('nav');
        tocBox.id = 'auto-toc-box';
        tocBox.style.cssText = 'background:#f8fafc;border:1.5px solid #e2e8f0;border-radius:14px;padding:20px 24px;margin:25px 0 35px;box-shadow:0 2px 8px rgba(0,0,0,0.03);';
        let tocHtml = '<div style="display:flex;align-items:center;justify-content:space-between;cursor:pointer;" id="toc-toggle-header">';
        tocHtml += '<span style="font-weight:800;font-size:1.05rem;color:#0f172a;">📑 目次 [タップで開閉]</span>';
        tocHtml += '<span id="toc-arrow" style="font-size:0.85rem;color:#64748b;">▼</span></div>';
        tocHtml += '<ol id="toc-list" style="margin:14px 0 0;padding-left:22px;line-height:1.9;font-size:0.92rem;">';
        headings.forEach((h, idx) => {{
          const id = h.id || 'section-' + (idx + 1);
          h.id = id;
          tocHtml += '<li><a href="#' + id + '" style="color:#0284c7;text-decoration:none;font-weight:600;">' + h.textContent.trim() + '</a></li>';
        }});
        tocHtml += '</ol>';
        tocBox.innerHTML = tocHtml;
        const lead = container.querySelector('.guide-box');
        if (lead) lead.parentNode.insertBefore(tocBox, lead.nextSibling);

        const toggleHeader = document.getElementById('toc-toggle-header');
        const list = document.getElementById('toc-list');
        const arrow = document.getElementById('toc-arrow');
        toggleHeader.addEventListener('click', function() {{
          if (list.style.display === 'none') {{ list.style.display = 'block'; arrow.textContent = '▼'; }}
          else {{ list.style.display = 'none'; arrow.textContent = '▲'; }}
        }});
      }}
    }}
  }});
  </script>
</body>
</html>"""

    os.makedirs(ARTICLES_DIR, exist_ok=True)
    out_path = os.path.join(ARTICLES_DIR, f"{slug}.html")
    html_content = html_content.replace("\ufffd", "")
    assert "\ufffd" not in html_content, f"U+FFFD detected in {slug}"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"[SUCCESS] 特集HTMLを生成・更新しました: {out_path} ({count}アイテム)")

def check_and_create_monthly_hubs():
    """毎月1日（または月初初回実行時）に新しいハブページを自動で増やすロジック"""
    now = datetime.now()
    current_month = now.month
    monthly_templates = SEASONAL_HUB_TEMPLATES.get(current_month, [])

    created_any = False
    for tmpl in monthly_templates:
        slug = tmpl["slug"]
        hub_json = os.path.join(DATA_DIR, f"{slug}.json")
        if not os.path.exists(hub_json):
            print(f"[MONTHLY HUB] 今月（{current_month}月）の新規ハブページを作成します: {tmpl['title']} ({slug})")
            get_or_create_hub_data(slug, tmpl)
            created_any = True
    return created_any

def re_render_all_hubs():
    """既存の全特集ハブJSONを新テンプレートで再出力"""
    os.makedirs(DATA_DIR, exist_ok=True)
    files = [f for f in os.listdir(DATA_DIR)
             if f.endswith(".json") and f not in NON_HUB_JSON_FILES]
    for fname in files:
        slug = fname.replace(".json", "")
        file_path = os.path.join(DATA_DIR, fname)
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or data.get("slug") != slug \
                or not isinstance(data.get("items"), list) or not data.get("title"):
            print(f"[guard] skip non-hub json: {fname}")
            continue
        render_hub_html(slug, data)

def is_valid_item_for_slug(item: Dict[str, Any], slug: str) -> bool:
    """T1/T2: 選定下限（★4.0以上・レビュー50件以上）とジャンル別スペック妥当性を強制"""
    try:
        avg = float(item.get("reviewAverage", 0) or 0)
        cnt = int(item.get("reviewCount", 0) or 0)
    except (ValueError, TypeError):
        return False
    if avg < 4.0 or cnt < 50:
        return False

    nm = item.get("itemName", "")
    cap = item.get("itemCaption", "")
    comb = f"{nm} {cap}"

    if "cleaning" in slug:
        if any(ng in nm for ng in ["リンサー", "カーペットクリーナー", "超音波", "高圧洗浄機"]):
            return False
    if "futon" in slug:
        # 消費電力100W未満の超小型機器（靴乾燥機級24Wなど）を除外
        wm = re.search(r"(?:消費電力|定格電力)?\s*[:：]?\s*(\d{2,4})\s*[WＷ]", comb)
        if wm and int(wm.group(1)) < 100:
            return False
        if "靴乾燥" in nm and "布団" not in nm and "ふとん" not in nm:
            return False
    return True

def extract_model_no(text: str) -> str:
    m = re.search(r"\b([A-Z]{1,4}(?:/[A-Z])?-[A-Z0-9]{2,6}(?:-[A-Z0-9]{1,3})?)\b", text or "")
    return m.group(1) if m else ""

def extract_model_digits(model_no: str) -> str:
    m = re.search(r"(\d{3,})", model_no or "")
    return m.group(1) if m else ""

def extract_maker(text: str) -> str:
    t = text or ""
    makers = [
        ("森永", "森永"), ("ウインドーラジエーター", "森永"), ("アイリスオーヤマ", "アイリスオーヤマ"), ("シャープ", "シャープ"), ("SHARP", "シャープ"),
        ("象印", "象印"), ("パナソニック", "パナソニック"), ("ケルヒャー", "ケルヒャー"), ("KARCHER", "ケルヒャー"),
        ("ティファール", "ティファール"), ("T-fal", "ティファール"), ("レコルト", "レコルト"), ("レイコップ", "レイコップ"),
        ("Epeios", "Epeios"), ("NIPLUX", "NIPLUX"), ("FANshift", "FANshift"),
    ]
    for kw, norm in makers:
        if kw in t:
            return norm
    return ""

MAX_ITEMS_PER_HUB = 15

def update_single_hub(slug: str, posted_cache: List[str]) -> bool:
    """指定したハブに楽天APIから最新商品を1件確実に取得・採点・追加（上限15件・条件未達・型番重複時は追加しない）"""
    meta_info = find_meta_info(slug)
    hub_data = get_or_create_hub_data(slug, meta_info)
    if len(hub_data.get("items", [])) >= MAX_ITEMS_PER_HUB:
        print(f"[INFO] [{slug}] 商品数が上限（{MAX_ITEMS_PER_HUB}件）に達しているため追加をスキップします（第2弾特集の検討対象）")
        return False
    keywords = hub_data.get("keywords", ["小型家電"])
    keyword = random.choice(keywords)
    print(f"[{slug}] 検索キーワード: [{keyword}] (ジャンル: {hub_data.get('category')})")

    # 楽天API直接取得
    rakuten_items = fetch_rakuten_items(keyword, hits=25)
    if not rakuten_items:
        print(f"[WARN] 楽天APIから商品を取得できませんでした ({keyword})")
        return False

    existing_codes = set(hub_data.get("posted_codes", []) + [i.get("itemCode") for i in hub_data.get("items", [])])
    existing_models = {extract_model_no(i.get("itemName", "") + " " + i.get("itemCaption", "")) for i in hub_data.get("items", [])}
    existing_models.discard("")
    existing_maker_digits = set()
    for i in hub_data.get("items", []):
        mk = extract_maker(i.get("itemName", ""))
        dg = extract_model_digits(extract_model_no(i.get("itemName", "") + " " + i.get("itemCaption", "")))
        if mk and dg:
            existing_maker_digits.add((mk, dg))

    def is_eligible(it: Dict[str, Any], check_cache: bool) -> bool:
        code = it.get("itemCode")
        if not code or code in existing_codes:
            return False
        if check_cache and code in posted_cache:
            return False
        if not is_valid_item_for_slug(it, slug):
            return False
        mno = extract_model_no(it.get("itemName", "") + " " + it.get("itemCaption", ""))
        if mno and mno in existing_models:
            return False
        mk = extract_maker(it.get("itemName", ""))
        dg = extract_model_digits(mno)
        if mk and dg and (mk, dg) in existing_maker_digits:
            return False
        return True

    candidate = None
    for it in rakuten_items:
        if is_eligible(it, check_cache=True):
            candidate = it
            break

    if not candidate:
        # 重複回避が難しい場合は未掲載かつ条件適合のものを最優先
        for it in rakuten_items:
            if is_eligible(it, check_cache=False):
                candidate = it
                break

    if not candidate:
        print(f"[INFO] [{slug}] 条件（★4.0以上・50件以上・ジャンル適合・型番非重複）を満たす新規候補がないため追加をスキップします")
        return False

    # エディトリアル生成
    editorial = generate_product_editorial(
        raw_name=candidate.get("itemName", ""),
        caption=candidate.get("itemCaption", ""),
        price=candidate.get("itemPrice", 0),
        category=hub_data.get("category", "小型家電"),
        rank_num=len(hub_data.get("items", [])) + 1,
        review_count=candidate.get("reviewCount", 0),
        review_average=candidate.get("reviewAverage", "0.0"),
        item_code=candidate.get("itemCode", "")
    )
    candidate.update(editorial)
    print(f"  → 追加商品: {candidate.get('clean_name')} (スコア: {candidate.get('rate')}点 / {candidate.get('itemPrice'):,}円)")

    hub_items = [i for i in hub_data.get("items", []) if i.get("itemCode") != candidate.get("itemCode")]
    hub_items.append(candidate)

    # 旧テンプレ文が残っている既存アイテムがあれば、1件ずつ新形式へ置き換える（11月分などの段階的移行用）
    for idx_old, old_it in enumerate(hub_items):
        if is_old_template_review(old_it.get("editorial_review", "")):
            refreshed = generate_product_editorial(
                raw_name=old_it.get("itemName", ""),
                caption=old_it.get("itemCaption", ""),
                price=old_it.get("itemPrice", 0),
                category=hub_data.get("category", "小型家電"),
                rank_num=idx_old + 1,
                review_count=old_it.get("reviewCount", 0),
                review_average=old_it.get("reviewAverage", "0.0"),
                item_code=old_it.get("itemCode", "")
            )
            old_it.update(refreshed)
            print(f"  → 旧テンプレ置換: {old_it.get('clean_name')}")
            break

    hub_data["items"] = hub_items

    if "posted_codes" not in hub_data:
        hub_data["posted_codes"] = []
    if candidate.get("itemCode") not in hub_data["posted_codes"]:
        hub_data["posted_codes"].append(candidate.get("itemCode"))

    save_hub_data(slug, hub_data)

    if candidate.get("itemCode") not in posted_cache:
        posted_cache.append(candidate.get("itemCode"))

    return True

def get_series_state() -> Dict[str, Any]:
    path = os.path.join(DATA_DIR, "series_state.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_series_state(state: Dict[str, Any]):
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "series_state.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def register_spinoff_in_site(slug: str, title: str):
    """第2弾以降を vite.config.js, public/sitemap.xml, index.html に自動登録"""
    if not SPINOFF_AUTO_CREATE_ENABLED:
        print(f"[guard] spinoff site registration disabled: {slug} ({title})")
        return
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # 1. vite.config.js
    vite_path = os.path.join(root_dir, "vite.config.js")
    if os.path.exists(vite_path):
        with open(vite_path, "r", encoding="utf-8") as f:
            vtxt = f.read()
        entry_key = "articles_" + slug.replace("-", "_")
        if entry_key not in vtxt:
            marker = "        // articles"
            new_line = f"        {entry_key}: resolve(__dirname, 'articles/{slug}.html'),\n"
            if "rollupOptions" in vtxt and "input: {" in vtxt:
                vtxt = vtxt.replace("input: {", "input: {\n" + new_line.rstrip("\n"), 1)
                with open(vite_path, "w", encoding="utf-8") as f:
                    f.write(vtxt)

    # 2. public/sitemap.xml
    sm_path = os.path.join(root_dir, "public", "sitemap.xml")
    if os.path.exists(sm_path):
        with open(sm_path, "r", encoding="utf-8") as f:
            sm = f.read()
        loc_url = f"https://kurakaji.vercel.app/articles/{slug}.html"
        if loc_url not in sm:
            today_str = datetime.now().strftime("%Y-%m-%d")
            entry = f"""  <url>
    <loc>{loc_url}</loc>
    <lastmod>{today_str}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.9</priority>
  </url>
</urlset>"""
            sm = sm.replace("</urlset>", entry)
            with open(sm_path, "w", encoding="utf-8") as f:
                f.write(sm)

    # 3. index.html
    idx_path = os.path.join(root_dir, "index.html")
    if os.path.exists(idx_path):
        with open(idx_path, "r", encoding="utf-8") as f:
            itxt = f.read()
        href_str = f"/articles/{slug}.html"
        if href_str not in itxt:
            link_tag = f'          <a href="{href_str}" style="display: block; padding: 12px 14px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 10px; text-decoration: none; color: #0f172a; font-weight: 700; font-size: 0.9rem;">✨ {title}</a>\n'
            itxt = itxt.replace("        </div>\n      </div>\n      <div style=\"text-align: center;", link_tag + "        </div>\n      </div>\n      <div style=\"text-align: center;", 1)
            with open(idx_path, "w", encoding="utf-8") as f:
                f.write(itxt)

    # 4. public/llms.txt & public/llms-full.txt
    for llms_name in ["llms.txt", "llms-full.txt"]:
        llms_path = os.path.join(root_dir, "public", llms_name)
        if os.path.exists(llms_path):
            with open(llms_path, "r", encoding="utf-8") as f:
                ltxt = f.read()
            loc_url = f"https://kurakaji.vercel.app/articles/{slug}.html"
            if loc_url not in ltxt:
                ltxt = ltxt.rstrip() + f"\n- [{title}]({loc_url})\n"
                with open(llms_path, "w", encoding="utf-8") as f:
                    f.write(ltxt)

def create_spinoff_hub(root_slug: str, parent_slug: str, posted_cache: List[str], series_state: Dict[str, Any]) -> Dict[str, Any]:
    """上限到達または候補枯渇時に用途別第2弾（以降）を自動作成する"""
    if not SPINOFF_AUTO_CREATE_ENABLED:
        print(f"[guard] spinoff auto-create disabled: root={root_slug} parent={parent_slug} "
              f"(上限到達ハブは scripts/ranking_diff.py の手動反映で扱うこと)")
        return {"status": "guarded", "root_slug": root_slug, "parent_slug": parent_slug}
    themes = SPINOFF_THEMES.get(root_slug, [])
    used = set(series_state.get(root_slug, {}).get("created", []))
    next_theme = None
    for th in themes:
        if th["slug"] not in used:
            next_theme = th
            break

    if not next_theme:
        return {"status": "exhausted", "root_slug": root_slug}

    sp_slug = next_theme["slug"]
    parent_meta = find_meta_info(parent_slug)
    parent_data = get_or_create_hub_data(parent_slug, parent_meta)

    # シリーズ全体の既存型番・商品コードを収集
    all_series_slugs = [root_slug] + list(used)
    existing_codes = set(posted_cache)
    existing_models = set()
    existing_maker_digits = set()
    for s in all_series_slugs:
        s_path = os.path.join(DATA_DIR, f"{s}.json")
        if os.path.exists(s_path):
            with open(s_path, "r", encoding="utf-8") as f:
                s_data = json.load(f)
            for it in s_data.get("items", []):
                if it.get("itemCode"):
                    existing_codes.add(it["itemCode"])
                mno = extract_model_no(it.get("itemName", "") + " " + it.get("itemCaption", ""))
                if mno:
                    existing_models.add(mno)
                mk = extract_maker(it.get("itemName", ""))
                dg = extract_model_digits(mno)
                if mk and dg:
                    existing_maker_digits.add((mk, dg))

    # 楽天APIから条件を満たす初期商品を収集（最低3件必要）
    collected = []
    for kw in next_theme.get("keywords", []):
        rakuten_items = fetch_rakuten_items(kw, hits=25)
        time.sleep(1.0)
        for it in rakuten_items:
            code = it.get("itemCode")
            if not code or code in existing_codes:
                continue
            if not is_valid_item_for_slug(it, root_slug):
                continue
            mno = extract_model_no(it.get("itemName", "") + " " + it.get("itemCaption", ""))
            if mno and mno in existing_models:
                continue
            mk = extract_maker(it.get("itemName", ""))
            dg = extract_model_digits(mno)
            if mk and dg and (mk, dg) in existing_maker_digits:
                continue
            ed = generate_product_editorial(
                raw_name=it.get("itemName", ""),
                caption=it.get("itemCaption", ""),
                price=it.get("itemPrice", 0),
                category=parent_data.get("category", "小型家電"),
                rank_num=len(collected) + 1,
                review_count=it.get("reviewCount", 0),
                review_average=it.get("reviewAverage", "0.0"),
                item_code=code
            )
            it.update(ed)
            collected.append(it)
            existing_codes.add(code)
            if mno:
                existing_models.add(mno)
            if mk and dg:
                existing_maker_digits.add((mk, dg))
            if len(collected) >= 5:
                break

    if len(collected) < 3:
        print(f"[SKIP] [{sp_slug}] 条件を満たす初期商品が3件未満（{len(collected)}件）のため第2弾作成をスキップします")
        return {"status": "insufficient", "root_slug": root_slug, "spinoff_slug": sp_slug, "found": len(collected)}

    # 第2弾データ作成 & 親記事との相互リンク
    sp_data = {
        "slug": sp_slug,
        "title": next_theme["title"],
        "category": parent_data.get("category", "小型家電"),
        "keywords": next_theme["keywords"],
        "lead_text": next_theme["lead_text"],
        "guide_sections": parent_meta.get("guide_sections", []),
        "faq_list": (lambda fl: fl + [
            {"q": f"{next_theme['title']}の電気代はどのくらいかかりますか？", "a": "省エネ設計のモデルを選べば、1時間あたりの電気代を数円〜十数円程度に抑えて運用できます。"},
            {"q": "一人暮らしの狭い部屋でも設置・収納しやすいですか？", "a": "コンパクトサイズや折りたたみ・コード収納対応モデルを選ぶことで、ワンルームでも場所を取らずに活用できます。"},
            {"q": "お手入れやメンテナンスは簡単ですか？", "a": "フィルターやカバーを取り外して水洗いできるモデルを選ぶと、清潔な状態を長く保てます。"},
            {"q": "購入前に確認しておくべきポイントは？", "a": "設置スペースの寸法とコンセント位置、延長コードを使う場合の定格容量（1500W以内）を事前に確認しておくと安心です。"},
        ][:max(0, 4 - len(fl))])(list(parent_data.get("faq_list") or parent_meta.get("faq_list", []))),
        "items": collected,
        "posted_codes": [i["itemCode"] for i in collected],
        "published_at": datetime.now().strftime("%Y-%m-%dT09:00:00+09:00"),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "spinoff_links": [(f"/articles/{parent_slug}.html", "📌 親特集（総合ガイド）", parent_data.get("title", parent_slug))],
    }
    save_hub_data(sp_slug, sp_data)
    render_hub_html(sp_slug, sp_data)

    # 親記事側にも第2弾へのリンクを追加して再レンダリング
    p_links = list(parent_data.get("spinoff_links", []))
    p_links.insert(0, (f"/articles/{sp_slug}.html", "✨ 用途別第2弾", next_theme["title"]))
    parent_data["spinoff_links"] = p_links[:2]
    save_hub_data(parent_slug, parent_data)
    render_hub_html(parent_slug, parent_data)

    # サイト登録
    register_spinoff_in_site(sp_slug, next_theme["title"])

    # シリーズ状態更新
    st = series_state.setdefault(root_slug, {"active": root_slug, "created": []})
    st["created"].append(sp_slug)
    st["active"] = sp_slug
    save_series_state(series_state)

    return {
        "status": "created",
        "root_slug": root_slug,
        "slug": sp_slug,
        "title": next_theme["title"],
        "url": f"https://kurakaji.vercel.app/articles/{sp_slug}.html",
        "items": [(i.get("clean_name"), i.get("reviewAverage"), i.get("reviewCount")) for i in collected],
    }

def run_update_cycle():
    """更新サイクル実行: 各シリーズのアクティブ特集を更新し、上限到達・枯渇時は第2弾を自動作成"""
    print(f"=== 特集自動更新サイクル開始: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")
    check_and_create_monthly_hubs()
    posted_cache = get_posted_cache()
    series_state = get_series_state()

    now = datetime.now()
    current_month_slugs = [t["slug"] for t in SEASONAL_HUB_TEMPLATES.get(now.month, [])]
    target_pool = sorted(list(set(ACTIVE_FEATURE_SLUGS + current_month_slugs)))

    created_spinoffs = []
    capped_or_exhausted = []

    for root_slug in target_pool:
        active_slug = series_state.get(root_slug, {}).get("active", root_slug)
        ok = update_single_hub(active_slug, posted_cache)
        if ok:
            hub_data = get_or_create_hub_data(active_slug, find_meta_info(root_slug))
            render_hub_html(active_slug, hub_data)
        else:
            # 上限到達または候補枯渇 → 第2弾（以降）を自動作成（1ジャンル1本まで）
            res = create_spinoff_hub(root_slug, active_slug, posted_cache, series_state)
            if res["status"] == "created":
                created_spinoffs.append(res)
            else:
                capped_or_exhausted.append(res)
        time.sleep(1.5)

    save_posted_cache(posted_cache)
    print("=== 自動更新サイクルサマリー ===")
    if created_spinoffs:
        for sp in created_spinoffs:
            print(f"[NEW SPINOFF] {sp['title']} | {sp['url']}")
            for nm, avg, cnt in sp["items"]:
                print(f"   - {nm} (★{avg} / {cnt}件)")
    if capped_or_exhausted:
        for ce in capped_or_exhausted:
            print(f"[NOTICE] {ce['root_slug']}: status={ce['status']}")
    print("=== 特集自動更新サイクル完了 ===")

if __name__ == "__main__":
    _missing = [n for n, v in (("RAKUTEN_APP_ID", RAKUTEN_APP_ID),
                ("RAKUTEN_ACCESS_KEY", RAKUTEN_ACCESS_KEY),
                ("RAKUTEN_AFFILIATE_ID", RAKUTEN_AFFILIATE_ID),
                ("GEMINI_API_KEY", GEMINI_API_KEY)) if not v]
    if _missing:
        raise SystemExit(f"環境変数が未設定です: {', '.join(_missing)}（GitHubシークレット経由で設定すること）")
    run_update_cycle()
