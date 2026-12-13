#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kurakaji Bluesky auto poster (2026-12-14 社長指示で改善).

Rules:
- 1日最大3回、JST 07:00-21:30 のみ（cron は 07:17 / 12:17 / 20:17 JST）。
  深夜ガード・1日上限・最低3時間間隔をスクリプト側でも強制する。
- 誘導先は本体記事（kurakaji.vercel.app）と自社BASEショップ
  （rakukaji.base.shop）の2本だけ。楽天リンクは投稿にもプロフィールにも入れない。
  便利グッズ店への誘導もしない。
- 対象選定: 朝枠は未投稿の最新記事を最優先。全体の誘導比率は記事7:BASE3に
  自己調整し、BASE枠はショップ直行とBASE受け皿記事を交互に出す。
  それ以外は季節適合の未投稿記事を優先する。
- 文面はお金の結論型（対象の呼び止め→具体額で得→損の理由→言い切り）。
  記事内の実数値だけを使い、偽の体験表現は生成・フォールバックとも禁止。
  アフィリエイト記事・自社ショップへの誘導には #PR を付ける。
- いいね巡回は夜枠のみ最大3件。フォロー巡回は停止（凍結リスクと見栄え）。
- 認証情報は環境変数（GitHubシークレット）経由のみ。未設定ならエラー停止。
  値のデフォルト・フォールバックは持たない。
"""

import argparse
import difflib
import glob
import hashlib
import io
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))

for var in ("no_proxy", "NO_PROXY"):
    val = os.environ.get(var)
    if val and "[::1]" in val:
        os.environ[var] = val.replace(",[::1]", "").replace("[::1]", "")

POST_HISTORY_FILE = os.path.join(SCRIPT_DIR, "bluesky_post_history.txt")
POST_TEXTS_FILE = os.path.join(SCRIPT_DIR, "bluesky_post_texts.jsonl")
ENGAGEMENT_HISTORY_FILE = os.path.join(SCRIPT_DIR, "bluesky_engagement_history.txt")
USED_IMAGES_FILE = os.path.join(SCRIPT_DIR, "used_bsky_images.txt")
SITEMAP_FILE = os.path.join(BASE_DIR, "public", "sitemap.xml")

SITE_BASE_URL = "https://kurakaji.vercel.app"
BASE_SHOP_URL = "https://rakukaji.base.shop"
JST = timezone(timedelta(hours=9))

MAX_POSTS_PER_DAY = 3
MIN_INTERVAL_HOURS = 3.0
POST_WINDOW_START = (7, 0)    # JST
POST_WINDOW_END = (21, 30)    # JST
BASE_RATIO = 0.3              # 記事7 : BASE3
ENGAGEMENT_MAX_LIKES = 3      # 夜枠のみ。フォローはしない

GEMINI_MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
]

# 偽の体験・検証を装う表現。生成文にもフォールバックにも入れない。
BANNED_PHRASES = [
    "実機検証", "実際に使って", "使ってみた", "使ってみました", "購入して",
    "自腹", "検証しました", "測定しました", "体験談", "愛用", "我が家では",
    "買ってよかった", "もっと早く買えば",
]
BANNED_LINK_WORDS = ["rakuten", "楽天ROOM", "room.rakuten"]

ENGAGEMENT_QUERIES = [
    "家電 買い替え", "暖房器具 寒い", "電気代 高い", "一人暮らし 家電",
    "部屋干し 生乾き", "加湿器 おすすめ", "布団乾燥機", "冬支度 寒い",
]

SEASON_KEYWORDS = {
    1: ["暖房", "ヒーター", "こたつ", "毛布", "乾燥", "加湿", "冬", "電気代", "結露"],
    2: ["暖房", "ヒーター", "こたつ", "毛布", "乾燥", "加湿", "冬", "花粉", "電気代"],
    3: ["花粉", "空気清浄", "新生活", "一人暮らし", "掃除", "引っ越し"],
    4: ["花粉", "新生活", "一人暮らし", "掃除", "除湿", "部屋干し"],
    5: ["除湿", "部屋干し", "サーキュレーター", "掃除", "梅雨"],
    6: ["除湿", "部屋干し", "梅雨", "エアコン", "サーキュレーター", "カビ"],
    7: ["エアコン", "冷風", "サーキュレーター", "除湿", "夏", "扇風機"],
    8: ["エアコン", "冷風", "サーキュレーター", "夏", "扇風機", "電気代"],
    9: ["除湿", "部屋干し", "掃除", "エアコン", "秋", "乾燥"],
    10: ["暖房", "ヒーター", "こたつ", "乾燥", "加湿", "秋", "毛布"],
    11: ["暖房", "ヒーター", "こたつ", "毛布", "乾燥", "加湿", "冬", "電気代"],
    12: ["暖房", "ヒーター", "こたつ", "毛布", "乾燥", "加湿", "冬", "電気代", "大掃除", "結露"],
}


def jst_now():
    return datetime.now(JST)


def in_post_window(dt_jst):
    """JST 07:00-21:30 の範囲内か（深夜投稿ガード）。"""
    minutes = dt_jst.hour * 60 + dt_jst.minute
    start = POST_WINDOW_START[0] * 60 + POST_WINDOW_START[1]
    end = POST_WINDOW_END[0] * 60 + POST_WINDOW_END[1]
    return start <= minutes <= end


def require_env():
    handle = os.environ.get("BSKY_HANDLE", "")
    password = os.environ.get("BSKY_APP_PASSWORD", "")
    gemini = os.environ.get("GEMINI_API_KEY", "")
    missing = [n for n, v in (("BSKY_HANDLE", handle),
                              ("BSKY_APP_PASSWORD", password),
                              ("GEMINI_API_KEY", gemini)) if not v]
    if missing:
        raise SystemExit(
            "環境変数が未設定です: " + ", ".join(missing) +
            "（GitHubシークレット経由で設定すること。デフォルト値は使わない）")
    return handle, password, gemini


# ---------------------------------------------------------------- 履歴
def load_post_history():
    history = set()
    if os.path.exists(POST_HISTORY_FILE):
        with open(POST_HISTORY_FILE, encoding="utf-8") as f:
            for line in f:
                item = line.strip()
                if item:
                    history.add(item)
    return history


def record_post_history(identifier):
    with open(POST_HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(identifier + "\n")


def load_post_records():
    records = []
    if os.path.exists(POST_TEXTS_FILE):
        with open(POST_TEXTS_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                if isinstance(data, dict):
                    records.append(data)
    return records


def save_post_record(text, metadata):
    record = {"text": text, "created_at": datetime.now(timezone.utc).isoformat()}
    record.update(metadata)
    with open(POST_TEXTS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_engagement_history():
    if os.path.exists(ENGAGEMENT_HISTORY_FILE):
        with open(ENGAGEMENT_HISTORY_FILE, encoding="utf-8") as f:
            return set(l.strip() for l in f if l.strip())
    return set()


def record_engagement_history(identifier):
    with open(ENGAGEMENT_HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(identifier + "\n")


def save_used_image(img_url):
    with open(USED_IMAGES_FILE, "a", encoding="utf-8") as f:
        f.write(img_url + "\n")


# ---------------------------------------------------------------- 記事解析
def git_added_dates():
    """git履歴から記事ファイルの初回追加日時（ISO文字列）を取得する。
    checkout の mtime は全ファイル同時刻になるため使わない。"""
    dates = {}
    try:
        out = subprocess.run(
            ["git", "-C", BASE_DIR, "log", "--diff-filter=A",
             "--format=%cI", "--name-only", "--", "articles"],
            capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            return dates
        current = None
        # git log は新しい順。古い順に上書きせず、最後に見た（最古の）追加日を残す
        for line in out.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            if re.match(r"^\d{4}-\d{2}-\d{2}T", line):
                current = line
            elif current and line.endswith(".html"):
                dates[line] = current
    except Exception as e:
        print(f"[WARN] git added dates unavailable: {e}")
    return dates


def sitemap_lastmods():
    mods = {}
    if os.path.exists(SITEMAP_FILE):
        with open(SITEMAP_FILE, encoding="utf-8") as f:
            xml = f.read()
        for loc, mod in re.findall(
                r"<loc>(.*?)</loc>\s*<lastmod>(.*?)</lastmod>", xml, re.S):
            mods[loc.strip()] = mod.strip()
    return mods


def extract_numbers(text):
    """記事本文から実数値を拾う（価格・電気代・容量など）。"""
    plain = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S)
    plain = re.sub(r"<[^>]+>", " ", plain)
    prices = []
    for m in re.findall(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{4,6})\s*円", plain):
        value = int(m.replace(",", ""))
        if 500 <= value <= 500000:
            prices.append(value)
    elec = []
    for m in re.findall(r"電気代[^0-9]{0,12}([0-9,]+)\s*円", plain):
        elec.append(int(m.replace(",", "")))
    others = re.findall(r"[0-9,]+(?:W|kWh|畳|cm|kg|L|時間|分|%)", plain)
    return {
        "prices": sorted(set(prices)),
        "electricity": sorted(set(elec)),
        "others": list(dict.fromkeys(others))[:12],
    }


def parse_article(html_path, added_dates, lastmods):
    with open(html_path, encoding="utf-8") as f:
        content = f.read()
    title_m = re.search(r"<title>(.*?)</title>", content, re.S)
    title = title_m.group(1).replace(" | クラカジ", "").strip() if title_m else ""
    desc_m = re.search(r'<meta name="description" content="(.*?)"', content, re.S)
    desc = desc_m.group(1).strip() if desc_m else ""
    img_m = re.search(r'<meta property="og:image" content="(.*?)"', content)
    image = img_m.group(1).strip() if img_m else ""
    if "rakuten" in image.lower():
        image = ""  # 楽天CDN画像は使わない
    h2 = [re.sub(r"<.*?>", "", h) for h in re.findall(r"<h2[^>]*>(.*?)</h2>", content, re.S)]
    rel_path = os.path.relpath(html_path, BASE_DIR).replace("\\", "/")
    url = f"{SITE_BASE_URL}/{rel_path}"
    base_links = len(re.findall(r"rakukaji\.base\.shop", content))
    affiliate_links = len(re.findall(
        r"(?:hb\.afl\.rakuten|a\.r10\.to|amazon\.co\.jp|px\.a8\.net|af\.moshimo)",
        content))
    added = added_dates.get(rel_path) or lastmods.get(url) or ""
    return {
        "kind": "article",
        "path": html_path,
        "rel_path": rel_path,
        "title": title,
        "desc": desc,
        "summary": "、".join(h2[:3]),
        "image": image,
        "url": url,
        "added": added,
        "numbers": extract_numbers(content),
        "is_base_article": base_links > 0 and affiliate_links == 0,
        "is_affiliate": affiliate_links > 0,
    }


def load_articles():
    added_dates = git_added_dates()
    lastmods = sitemap_lastmods()
    articles = []
    for path in sorted(glob.glob(os.path.join(BASE_DIR, "articles/**/*.html"),
                                 recursive=True)):
        try:
            articles.append(parse_article(path, added_dates, lastmods))
        except Exception as e:
            print(f"[WARN] parse failed {path}: {e}")
    return articles


def season_score(article, month):
    score = 0
    for kw in SEASON_KEYWORDS.get(month, []):
        if kw in article["title"]:
            score += 3
        if kw in article["desc"]:
            score += 1
    return score


def select_target(articles, history, live_urls, records, now_jst):
    """投稿対象を選ぶ。戻り値は article dict または BASEショップ dict。"""
    posted_urls = set(history) | set(live_urls)
    unposted = [a for a in articles if a["url"] not in posted_urls]
    # 最新記事順（追加日時降順、同日はパス順で安定化）
    unposted_by_new = sorted(unposted, key=lambda a: (a["added"], a["rel_path"]),
                             reverse=True)

    total = len([r for r in records if r.get("kind")])
    base_done = len([r for r in records if r.get("kind") in ("base_shop", "base_article")])
    base_due = total == 0 or (base_done / max(total, 1)) < BASE_RATIO

    # 朝枠（07時台）は未投稿の最新記事を最優先で入れる
    if now_jst.hour < 10 and unposted_by_new:
        target = dict(unposted_by_new[0])
        if target.get("is_base_article"):
            target["kind"] = "base_article"
        target["select_reason"] = "latest_unposted_morning"
        return target

    # BASE枠（全体で3割に自己調整）
    if base_due:
        base_articles = [a for a in unposted_by_new if a["is_base_article"]]
        if base_done % 2 == 1 and base_articles:
            target = dict(base_articles[0])
            target["kind"] = "base_article"
            target["select_reason"] = "base_article_newest"
            return target
        return {
            "kind": "base_shop",
            "title": "クラカジ公式ショップ（BASE）",
            "desc": "暮らしの便利グッズ・収納雑貨の自社ショップ。全品送料無料。",
            "summary": "",
            "image": "",
            "url": BASE_SHOP_URL,
            "numbers": {"prices": [], "electricity": [], "others": []},
            "is_affiliate": False,
            "select_reason": "base_shop",
        }

    # 通常枠: 季節適合の未投稿記事（同点は新しい順）
    if unposted:
        scored = sorted(
            unposted,
            key=lambda a: (season_score(a, now_jst.month), a["added"], a["rel_path"]),
            reverse=True)
        target = dict(scored[0])
        target["select_reason"] = "seasonal_unposted"
        return target

    # 全記事投稿済み: 季節適合で最も古く投稿した記事から再掲
    if articles:
        scored = sorted(
            articles,
            key=lambda a: (-season_score(a, now_jst.month), a["added"]))
        target = dict(scored[0])
        target["select_reason"] = "seasonal_recycle"
        return target
    return None


# ---------------------------------------------------------------- 文面生成
def clean_title(title):
    title = re.sub(r"【\d+月最新】|【\d{4}年最新】|【最新】", "", title)
    return title.strip(" 　|")


def validate_copy(text, target):
    """偽体験・楽天誘導・数値捏造の簡易検証。問題があれば理由を返す。"""
    if not text or len(text) < 40:
        return "too_short"
    if len(text) > 220:
        return "too_long"
    for phrase in BANNED_PHRASES:
        if phrase in text:
            return f"banned:{phrase}"
    for word in BANNED_LINK_WORDS:
        if word.lower() in text.lower():
            return f"banned_link:{word}"
    if "http" in text:
        return "url_in_body"  # URLはシステムが独立行で付ける
    numbers = target.get("numbers", {})
    known = set()
    for v in numbers.get("prices", []) + numbers.get("electricity", []):
        known.add(str(v))
        known.add(f"{v:,}")
    for o in numbers.get("others", []):
        known.add(re.sub(r"[^0-9,]", "", o))
    found = re.findall(r"[0-9][0-9,]*", text)
    if known and not any(f in known for f in found):
        return "no_real_number"
    # 記事に無い大きな金額の捏造を弾く
    for f in found:
        value = int(f.replace(",", ""))
        if value >= 1000 and f not in known and str(value) not in known:
            return f"invented_number:{f}"
    return None


def fallback_copy(target):
    """記事データから組み立てるフォールバック文面（テンプレ回しはしない）。"""
    if target["kind"] == "base_shop":
        variants = [
            ("小さい雑貨ほど、送料で割高になる。\n"
             "クラカジ公式ショップは116商品すべて送料無料。\n"
             "収納・キッチン・デスク周りは、表示価格＝支払額で比べられます。\n"
             "安く見える順ではなく、総額が安い順で選ぶのが正解です。"),
            ("収納用品を買う前に、送料を足して計算してますか？\n"
             "クラカジ公式ショップは116商品すべて送料無料です。\n"
             "本体が安くても送料で逆転する買い物は、意外と多い。\n"
             "比べるなら、最後に払う総額で。"),
            ("キッチン雑貨の「安い」は、送料込みで見ないと嘘になります。\n"
             "クラカジ公式ショップは全116商品・送料無料。\n"
             "小さな買い物ほど、送料の比率が効いてきます。\n"
             "総額で比べる癖が、いちばんの節約です。"),
        ]
        seed = int(hashlib.md5((target["url"] + jst_now().strftime("%Y%m%d")).encode()).hexdigest(), 16)
        return variants[seed % len(variants)]
    title = clean_title(target["title"])
    numbers = target.get("numbers", {})
    prices = numbers.get("prices", [])
    elec = numbers.get("electricity", [])
    desc0 = re.sub(r"\s+", "", target.get("desc", ""))
    first0 = re.split(r"(?<=。)", desc0)[0] if desc0 else ""
    # 冒頭1行はタイトルではなく悩みで呼び止める（説明文の痛みの一文を優先）
    if first0 and len(first0) <= 60 and clean_title(first0.rstrip("。")) not in title:
        lines = [first0]
    elif "！" in title:
        # タイトル前半の悩み・場面だけを冒頭に使う（特集名は出さない）
        hook = re.sub(r"^【[^】]*】", "", title).split("！")[0].strip()
        lines = [hook + "。" if hook else title + "。"]
    else:
        lines = [title + "。"]
    if prices:
        lo, hi = prices[0], prices[-1]
        if lo == hi:
            lines.append(f"価格は{lo:,}円。")
        else:
            lines.append(f"価格帯は{lo:,}円〜{hi:,}円と幅があります。")
    if elec:
        lines.append(f"電気代の目安は{elec[0]:,}円から。")
    desc = re.sub(r"\s+", "", target.get("desc", ""))
    # 説明文の最初の1文を、損の理由として使う（タイトル重複は避ける）
    first = re.split(r"(?<=。)", desc)[0] if desc else ""
    if first and clean_title(first.rstrip("。")) not in title and len(first) <= 70 and first not in lines:
        lines.append(first)
    closings = [
        "安い順に買うと、買い直しで結局高くつきます。数字で比べてから選ぶのがいちばん安いです。",
        "本体価格だけで決めると、ランニングコストで損をします。総額で比べるのが正解です。",
        "比べる相手を間違えると、同じ予算でも満足度が変わります。条件をそろえて比べましょう。",
        "値段の差には理由があります。その理由が自分の暮らしに必要かで決めるのが失敗しない選び方です。",
    ]
    seed = int(hashlib.md5(target["url"].encode()).hexdigest(), 16)
    lines.append(closings[seed % len(closings)])
    follow_lines = [
        "家電と暮らし雑貨の「損しない選び方」を、毎日数字で出しています。",
        "買う前に数字で比べる癖がつく投稿を、毎日3回出しています。",
        "価格と総額で比べる選び方を、毎日ここで整理しています。",
        "暮らしの買い物で損しないための数字を、毎日拾って出しています。",
    ]
    lines.append(follow_lines[(seed // 7) % len(follow_lines)])
    return "\n".join(lines)


def generate_copy_with_gemini(target, api_key, temperature=0.8):
    import requests
    numbers = target.get("numbers", {})
    number_lines = []
    if numbers.get("prices"):
        number_lines.append("価格: " + "、".join(f"{p:,}円" for p in numbers["prices"][:8]))
    if numbers.get("electricity"):
        number_lines.append("電気代: " + "、".join(f"{e:,}円" for e in numbers["electricity"][:5]))
    if numbers.get("others"):
        number_lines.append("その他: " + "、".join(numbers["others"][:8]))
    prompt = f"""Bluesky投稿文を1つ、日本語で作成してください。家電・暮らし雑貨の比較サイト「クラカジ」の投稿です。

【対象】
- タイトル: {clean_title(target['title'])}
- 概要: {target.get('desc', '')}
- ポイント: {target.get('summary', '')}
- 使ってよい実数値（これ以外の数字は書かない）: {'; '.join(number_lines) if number_lines else 'なし（数字を書かない）'}

【構成: お金の結論型】
1. 冒頭1行で対象の悩みを呼び止める（「〜で困っている人へ」ではなく、痛い瞬間を具体的に言い切る。固有名詞・タイトルから入らない）
2. 具体額でどれくらい得か（上記の実数値を必ず1つ使う。価格帯の幅や電気代の差が損得になることを示す）
3. なぜ損するのかを具体的に（買い直し・電気代・送料・サイズ違いなど、因果を1つに絞る）
4. 注意喚起の言い切りで締める。最後に、フォローすると毎日得する情報が来る期待が伝わる一文を自然に入れる（「フォローしてね」等の直接の勧誘は禁止）

【禁止】
- 自分で買った・使った・試したように装う体験談風の表現（比較・整理した立場で書く）
- 他モールや外部ショップへの言及、URL、ハッシュタグ
- 上記に無い数字・価格・割引率の創作
- 「ご紹介します」「必見です」「いかがでしょうか」等の定型句

【形式】100〜160文字、改行で3〜4行。本文のみ出力。"""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 400},
    }
    for model in GEMINI_MODELS:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={api_key}")
        try:
            res = requests.post(url, json=payload, timeout=20)
            if res.status_code != 200:
                continue
            text = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            text = re.sub(r'^["「『]|["」』]$', "", text).strip()
            if text:
                return text
        except Exception:
            continue
    return None


def max_similarity(candidate, past_texts):
    clean_c = re.sub(r"[#\s\n\r【】「」『』・…]", "", candidate)
    best = 0.0
    for past in past_texts:
        clean_p = re.sub(r"[#\s\n\r【】「」『』・…]", "", past)
        if clean_c and (clean_c in clean_p or clean_p in clean_c):
            return 1.0
        best = max(best, difflib.SequenceMatcher(None, clean_c, clean_p).ratio())
    return best


def generate_copy(target, api_key, past_texts):
    for attempt in range(1, 5):
        candidate = generate_copy_with_gemini(
            target, api_key, temperature=min(0.7 + attempt * 0.08, 1.0))
        if not candidate:
            break
        problem = validate_copy(candidate, target)
        sim = max_similarity(candidate, past_texts)
        print(f"[COPY] attempt {attempt}: validate={problem or 'ok'} similarity={sim:.3f}")
        if problem is None and sim < 0.55:
            return candidate
    fallback = fallback_copy(target)
    problem = validate_copy(fallback, target)
    print(f"[COPY] fallback used (validate={problem or 'ok'})")
    return fallback


def build_post_text(body, target):
    """本文＋独立行URL＋タグ。URL直前は改行でリンク化を確実にする。"""
    tags = ["#PR", "#クラカジ"]
    if target["kind"] in ("base_shop", "base_article"):
        tags.append("#暮らしの雑貨")
    else:
        tags.append("#家電選び")
    return body.rstrip() + "\n\n" + target["url"] + "\n" + " ".join(tags)


# ---------------------------------------------------------------- Bluesky操作
def fetch_live_feed(client):
    live_texts, live_urls, post_times = [], set(), []
    try:
        feed = client.get_author_feed(actor=client.me.did, limit=50)
        for item in feed.feed:
            post = item.post
            text = getattr(post.record, "text", "") or ""
            if text:
                live_texts.append(text)
                for u in re.findall(r"https?://[^\s]+", text):
                    live_urls.add(u.rstrip("。、)）"))
            embed = getattr(post.record, "embed", None)
            ext = getattr(embed, "external", None) if embed else None
            if ext is not None and getattr(ext, "uri", None):
                live_urls.add(ext.uri)
            if post.indexed_at:
                post_times.append(
                    datetime.fromisoformat(post.indexed_at.replace("Z", "+00:00")))
    except Exception as e:
        print(f"[WARN] live feed fetch failed: {e}")
    return live_texts, live_urls, post_times


def cleanup_profile(client):
    """プロフィールから楽天ROOM等の楽天リンクを外す（リンクレコード＋説明文）。
    誘導先は本体サイトとBASEショップだけに絞る。"""
    did = client.me.did
    removed = 0
    try:
        res = client.com.atproto.repo.list_records(params={
            "repo": did, "collection": "app.bsky.actor.link", "limit": 50})
        for rec in getattr(res, "records", []) or []:
            value = rec.value
            url = getattr(value, "url", "") or ""
            title = getattr(value, "title", "") or ""
            if "rakuten" in url.lower() or "楽天" in title:
                rkey = rec.uri.rsplit("/", 1)[-1]
                client.com.atproto.repo.delete_record(data={
                    "repo": did, "collection": "app.bsky.actor.link",
                    "rkey": rkey})
                removed += 1
                print("[PROFILE] removed a Rakuten link record")
    except Exception as e:
        print(f"[WARN] profile link cleanup failed: {e}")
    try:
        res = client.com.atproto.repo.get_record(params={
            "repo": did, "collection": "app.bsky.actor.profile", "rkey": "self"})
        record = res.value
        data = record.model_dump(by_alias=True, exclude_none=True) \
            if hasattr(record, "model_dump") else dict(record)
        desc = data.get("description", "") or ""
        lines = [l for l in desc.splitlines()
                 if "rakuten" not in l.lower() and "楽天ROOM" not in l]
        new_desc = "\n".join(lines).strip()
        changed = new_desc != desc.strip()
        if "rakuten" in str(data.get("website", "")).lower():
            data["website"] = SITE_BASE_URL + "/"
            changed = True
        if changed:
            data["description"] = new_desc
            data["$type"] = "app.bsky.actor.profile"
            client.com.atproto.repo.put_record(data={
                "repo": did, "collection": "app.bsky.actor.profile",
                "rkey": "self", "record": data})
            print("[PROFILE] description/website cleaned")
    except Exception as e:
        print(f"[WARN] profile description cleanup failed: {e}")
    return removed


def run_engagement(client):
    """いいねのみ最大3件。フォロー巡回は停止済み。"""
    history = load_engagement_history()
    likes = 0
    queries = list(ENGAGEMENT_QUERIES)
    random.shuffle(queries)
    for q in queries[:3]:
        if likes >= ENGAGEMENT_MAX_LIKES:
            break
        try:
            res = client.app.bsky.feed.search_posts(
                params={"q": q, "limit": 25})
            posts = list(res.posts or [])
            random.shuffle(posts)
            for p in posts:
                if likes >= ENGAGEMENT_MAX_LIKES:
                    break
                if p.author.did == client.me.did or p.uri in history:
                    continue
                try:
                    time.sleep(random.uniform(2.0, 4.0))
                    client.like(uri=p.uri, cid=p.cid)
                    record_engagement_history(p.uri)
                    likes += 1
                    print(f"[ENGAGE] like {likes}/{ENGAGEMENT_MAX_LIKES}")
                except Exception as e:
                    print(f"[WARN] like failed: {e}")
        except Exception as e:
            print(f"[WARN] engagement search failed: {e}")
    print(f"[ENGAGE] done: {likes} likes, 0 follows")


def optimize_image(raw, max_bytes=900000):
    if len(raw) <= max_bytes:
        return raw
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(raw))
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        if max(img.size) > 1600:
            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        quality = 85
        while quality >= 40:
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            if len(buf.getvalue()) <= max_bytes:
                return buf.getvalue()
            quality -= 15
        return buf.getvalue()
    except Exception as e:
        print(f"[WARN] image optimize failed: {e}")
        return raw


def post_once(client, target, body):
    from atproto import client_utils
    import requests
    text = build_post_text(body, target)
    if len(text) > 300:
        body = body[:max(0, 300 - len(text) + len(body) - 1)].rstrip()
        text = build_post_text(body, target)
    tb = client_utils.TextBuilder()
    head, _, tail = text.partition(target["url"])
    tb.text(head)
    tb.link(target["url"], target["url"])
    for token in re.split(r"(#\S+)", tail):
        if token.startswith("#"):
            tb.tag(token, token[1:])
        elif token:
            tb.text(token)
    embed = None
    if target.get("image"):
        try:
            res = requests.get(target["image"],
                               headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
            if res.status_code == 200 and len(res.content) > 1000:
                blob = client.upload_blob(optimize_image(res.content)).blob
                embed = {"$type": "app.bsky.embed.external", "external": {
                    "uri": target["url"], "title": target["title"][:100],
                    "description": target.get("desc", "")[:200], "thumb": blob}}
                save_used_image(target["image"])
        except Exception as e:
            print(f"[WARN] thumb upload failed: {e}")
    if embed is None:
        embed = {"$type": "app.bsky.embed.external", "external": {
            "uri": target["url"], "title": target["title"][:100],
            "description": target.get("desc", "")[:200]}}
    resp = client.send_post(text=tb, embed=embed)
    print(f"[SUCCESS] posted kind={target['kind']} reason={target.get('select_reason')}")
    print(f"[SUCCESS] url={target['url']}")
    return resp, text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="投稿せず選定と文面サンプルだけ表示")
    parser.add_argument("--profile-only", action="store_true",
                        help="プロフィールの楽天リンク掃除だけ実行")
    args = parser.parse_args()
    profile_only = args.profile_only or os.environ.get("BSKY_PROFILE_ONLY") == "1"
    now = jst_now()
    print(f"[START] {now.strftime('%Y-%m-%d %H:%M JST')} dry_run={args.dry_run} "
          f"profile_only={profile_only}")

    articles = load_articles()
    history = load_post_history()
    records = load_post_records()
    print(f"[ARTICLES] {len(articles)} articles, history {len(history)} entries, "
          f"records {len(records)}")

    if args.dry_run:
        for hour in (3, 7, 12, 20, 22):
            sample = now.replace(hour=hour, minute=17)
            print(f"[GUARD] {hour:02d}:17 JST in_window={in_post_window(sample)}")
        for label, when in (("morning", now.replace(hour=7, minute=17)),
                            ("noon", now.replace(hour=12, minute=17)),
                            ("evening", now.replace(hour=20, minute=17))):
            target = select_target(articles, history, set(), records, when)
            if not target:
                print(f"[DRY-RUN:{label}] no target")
                continue
            body = fallback_copy(target)
            print(f"[DRY-RUN:{label}] kind={target['kind']} "
                  f"reason={target.get('select_reason')} url={target['url']}")
            print(build_post_text(body, target))
            print(f"[DRY-RUN:{label}] validate={validate_copy(body, target) or 'ok'}")
        return 0

    handle, password, gemini_key = require_env()
    from atproto import Client
    client = Client()
    client.login(handle, password)
    print("[AUTH OK] logged in (handle/password not printed)")

    cleanup_profile(client)
    if profile_only:
        print("[COMPLETE] profile cleanup only")
        return 0

    if not in_post_window(now):
        print(f"[GUARD] outside 07:00-21:30 JST ({now.strftime('%H:%M')}); skip post")
        return 0

    live_texts, live_urls, post_times = fetch_live_feed(client)
    today_jst = now.date()
    live_today = len([t for t in post_times
                      if t.astimezone(JST).date() == today_jst])
    record_today = 0
    for r in records:
        try:
            created = datetime.fromisoformat(r["created_at"])
        except Exception:
            continue
        if created.astimezone(JST).date() == today_jst and r.get("kind"):
            record_today += 1
    # 同じ投稿が両方に出るため合計せず大きい方を採る（反映遅れ対策）
    todays = max(live_today, record_today)
    print(f"[GUARD] posts today (JST): {todays}/{MAX_POSTS_PER_DAY} "
          f"(live={live_today}, records={record_today})")
    if todays >= MAX_POSTS_PER_DAY:
        print("[GUARD] daily cap reached; skip")
        return 0
    if post_times:
        latest = max(post_times)
        elapsed_h = (datetime.now(timezone.utc) - latest).total_seconds() / 3600
        print(f"[GUARD] hours since latest post: {elapsed_h:.2f}")
        if elapsed_h < MIN_INTERVAL_HOURS:
            print("[GUARD] interval too short; skip")
            return 0

    target = select_target(articles, history, live_urls, records, now)
    if not target:
        print("[ERROR] no target")
        return 1
    print(f"[SELECT] kind={target['kind']} reason={target.get('select_reason')} "
          f"title={target['title']}")
    past_texts = [r.get("text", "") for r in records] + live_texts
    body = generate_copy(target, gemini_key, past_texts)
    resp, text = post_once(client, target, body)
    record_post_history(target["url"])
    save_post_record(text, {"kind": target["kind"], "url": target["url"],
                            "title": target["title"],
                            "reason": target.get("select_reason"),
                            "uri": getattr(resp, "uri", "")})

    if now.hour >= 19:
        run_engagement(client)
    else:
        print("[ENGAGE] skipped (evening slot only)")
    print("[COMPLETE]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
