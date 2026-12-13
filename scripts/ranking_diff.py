#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ranking_diff.py - クラカジ botランキング手動反映ツール

前提配置: <repo>/scripts/ranking_diff.py
  bot JSON : <repo>/data/special_features/<slug>.json   (feature_updater.py が更新)
  記事HTML : <repo>/articles/<slug>.html (または articles/cluster/<slug>.html)
  個別原稿 : <repo>/scripts/ranking_overrides/<slug>.json (任意。新規商品カード用)

方針:
  - render_hub_html() のような全文再生成は絶対にしない。
    data-template-zero="1" 記事の本文(個別に書き直された文章)を壊さないため、
    既存カードは「並び替え + 順位/価格/スコア/レビューの事実同期」だけを行う。
  - JSONにあってHTMLに無い新規商品はカードを新規挿入するが、その文章
    (catchphrase / editorial_review / pros / cons) が定型文・汎用句・
    機械的一意化の検品を通らない場合は、その記事への適用を丸ごと止める。
    bot生成文は骨格が定型なので通常は落ちる。通すには ranking_overrides に
    商品ごとに書き下ろした個別原稿を用意すること。
  - HTMLにあってJSONに無いカードは自動削除しない(適用を止めて報告する)。

使い方:
  python3 scripts/ranking_diff.py                 # 差分一覧(書き込みなし)
  python3 scripts/ranking_diff.py --slug <slug>   # 1記事だけ
  python3 scripts/ranking_diff.py --json          # 機械可読出力
  python3 scripts/ranking_diff.py --apply         # 検品を通った記事だけ適用
  python3 scripts/ranking_diff.py --apply --slug <slug>

終了コード: 0=差分なし/適用成功, 1=差分あり(dry-run), 2=検品ブロック/エラー
"""
import argparse
import datetime
import html as html_mod
import json
import os
import re
import shutil
import sys

EXCLUDE_JSON = {"posted_item_codes.json", "series_state.json"}
MARKER = 'data-template-zero="1"'

# ---------------------------------------------------------------- 検品辞書
# feature_updater.py の OLD_TEMPLATE_PHRASES + generate_product_editorial() の骨格
TEMPLATE_PHRASES = [
    "楽天市場の最新実売データでも高い評価を集める人気モデル",
    "狭い部屋やワンルームでも動線を邪魔しない",
    "冬の暮らしの満足度を確実に引き上げてくれます",
    "の実売データがあります",
    "用途や生活スタイルに合わせて検討しやすい",
    "購入前に設置スペースの寸法と電源環境",
    "コンセント位置・コード長）を確認しておくと安心です",
    "の支持を集める定番モデル",
    "の高評価を記録した注目モデル",
    "堅実な評価を獲得",
    "高い実売評価を獲得",
    "の実売実績あり",
    "商品仕様に「",
    "仕様面では",
    "に対応しており、用途",
    "必要な機能と予算のバランスを確認してください",
    "延長コードの定格容量（1500Wまで）に注意が必要です",
]
TEMPLATE_REGEXES = [
    r"参考価格[\d,]+円前後で販売されている.+モデルで、楽天レビュー",
    r"参考価格[\d,]+円で導入できる.+モデル",
    r"レビュー[\d,]+件超・★[\d.]+の支持",
    r"満足度★[\d.]+の高評価",
]
# 汎用句(どの商品にも付く言い回し)
GENERIC_PHRASES = [
    "ぜひチェックしてみてください",
    "検討してみてはいかがでしょうか",
    "暮らしをより豊かに",
    "満足度を確実に引き上げ",
    "失敗しない選び方を徹底解説",
    "コスパ最強",
    "買って損なし",
    "間違いなしの一台",
]
# 読者に見せてはいけないメタ情報
FORBIDDEN_VISIBLE = [
    "プレースホルダー", "差替用", "差し替えます", "広告枠ID", "枠ID",
    "アフィリエイトリンク設置用", "TODO", "FIXME", "\ufffd",
]
# 機械的一意化の痕跡: タイトル/メリット末尾の「(〜向け)」接尾辞
SUFFIX_RE = re.compile(r"（[^）]{2,30}向け）")


def inspect_prose(text, label):
    """新規に持ち込む文章の定型文・汎用句検品。失敗理由のリストを返す。"""
    fails = []
    if not text:
        return [f"{label}: 空です"]
    for p in TEMPLATE_PHRASES:
        if p in text:
            fails.append(f"{label}: 定型文「{p}」")
    for pat in TEMPLATE_REGEXES:
        if re.search(pat, text):
            fails.append(f"{label}: 定型骨格 /{pat}/")
    for p in GENERIC_PHRASES:
        if p in text:
            fails.append(f"{label}: 汎用句「{p}」")
    for p in FORBIDDEN_VISIBLE:
        if p in text:
            fails.append(f"{label}: 禁止語「{p}」")
    if SUFFIX_RE.search(text):
        fails.append(f"{label}: 機械的一意化の接尾辞（〜向け）")
    return fails


def normalized_sentences(text):
    """数字・記号を潰した本文段落の文集合。骨格だけ同じ文の重複検出用。

    見出し・CTA・スペック行は全カード共通の定型で当然重複するので対象外。
    対象は <p> の中身だけ(レビュー本文・ガイド本文)。
    """
    plain = " ".join(re.findall(r"<p[^>]*>(.*?)</p>", text, re.S))
    plain = re.sub(r"<[^>]+>", " ", plain)
    plain = html_mod.unescape(plain)
    out = []
    for s in re.split(r"[。\n]", plain):
        s = re.sub(r"[\d,．.★円件点位%％\s]", "", s)
        if len(s) >= 25:
            out.append(s)
    return out


def html_metrics(page):
    """適用前後で悪化していないか比べるための指標。"""
    sents = normalized_sentences(page)
    dup = len(sents) - len(set(sents))
    return {
        "marker": MARKER in page,
        "pr_count": page.count("PR"),
        "base_links": page.count("rakukaji.base.shop"),
        "room_links": page.count("room.rakuten"),
        "suffix_count": len(SUFFIX_RE.findall(page)),
        "dup_sentences": dup,
        "forbidden": sum(page.count(p) for p in FORBIDDEN_VISIBLE),
        "placeholder_href": page.count('href="#"'),
        "title": (re.search(r"<title>([^<]*)</title>", page) or [None, ""])[1],
        "meta_desc": (re.search(r'<meta name="description" content="([^"]*)"', page)
                      or [None, ""])[1],
    }


def inspect_candidate(before, after, slug):
    """適用候補HTML全体の検品。beforeより悪化したら失敗。"""
    fails, warns = [], []
    b, a = html_metrics(before), html_metrics(after)
    if b["marker"] and not a["marker"]:
        fails.append("data-template-zero マーカーが消えた")
    if a["forbidden"] > b["forbidden"]:
        fails.append(f"禁止語が増えた {b['forbidden']}->{a['forbidden']}")
    if a["placeholder_href"] > b["placeholder_href"]:
        fails.append('href="#" プレースホルダーが増えた')
    if a["suffix_count"] > b["suffix_count"]:
        fails.append(f"機械的一意化（〜向け）が増えた {b['suffix_count']}->{a['suffix_count']}")
    if a["dup_sentences"] > b["dup_sentences"]:
        fails.append(f"骨格重複文が増えた {b['dup_sentences']}->{a['dup_sentences']}")
    if a["pr_count"] < b["pr_count"]:
        fails.append("PR表記の出現数が減った")
    if a["base_links"] < b["base_links"] or a["room_links"] < b["room_links"]:
        fails.append("BASE/ROOMリンクが減った")
    if a["title"] != b["title"]:
        fails.append("title が変わった(手動判断が必要)")
    if a["meta_desc"] != b["meta_desc"]:
        fails.append("meta description が変わった(手動判断が必要)")
    desc = a["meta_desc"]
    if desc and (desc.endswith("...") or desc.endswith("…")):
        warns.append("meta description が途中切断の疑い")
    # 順位カードが 1..N で連続し、表のアンカーが全部存在するか
    ranks = [int(x) for x in re.findall(r'id="rank-(\d+)"', after)]
    if ranks != list(range(1, len(ranks) + 1)):
        fails.append(f"rank id が連番でない: {ranks}")
    for n in ranks[:10]:
        if f'href="#rank-{n}"' not in after:
            warns.append(f"比較表に #rank-{n} アンカーが無い")
    return fails, warns


# ---------------------------------------------------------------- 解析
def code_from_href(href):
    """楽天アフィリエイトURLの m= パラメータから itemCode(shop:id) を復元。"""
    m = re.search(r"m\.rakuten\.co\.jp%2F([^%]+)%2Fi%2F(\d+)", href)
    if m:
        return f"{m.group(1)}:{m.group(2)}"
    m = re.search(r"m\.rakuten\.co\.jp/([^/]+)/i/(\d+)", href)
    return f"{m.group(1)}:{m.group(2)}" if m else None


CARD_RE = re.compile(r'<section class="rank-card" id="rank-(\d+)">.*?</section>', re.S)


def parse_cards(page):
    cards = []
    for m in CARD_RE.finditer(page):
        body = m.group(0)
        title = re.search(r"第\d+位[：:]([^<]+)", body)
        price = re.search(r'class="rank-price"[^>]*>([^<]+)', body)
        score = re.search(r"総合スコア[:：]\s*([\d.]+)点", body)
        rev = re.search(r"★([\d.]+)[（(]([\d,]+)件", body)
        code = None
        for href in re.findall(r'href="([^"]+)"', body):
            code = code_from_href(html_mod.unescape(href))
            if code:
                break
        cards.append({
            "rank": int(m.group(1)), "span": m.span(), "body": body, "code": code,
            "name": html_mod.unescape(title.group(1).strip()) if title else "",
            "price": price.group(1).strip() if price else "",
            "score": score.group(1) if score else "",
            "rev": rev.groups() if rev else None,
        })
    return cards


def strip_suffix(name):
    return SUFFIX_RE.sub("", name).strip()


def fmt_price(item):
    return f"{int(item.get('itemPrice', 0) or 0):,}円"


def find_article(root, slug):
    for cand in (os.path.join(root, "articles", f"{slug}.html"),
                 os.path.join(root, "articles", "cluster", f"{slug}.html")):
        if os.path.exists(cand):
            return cand
    return None


def load_hubs(root, only_slug=None):
    data_dir = os.path.join(root, "data", "special_features")
    hubs = []
    for fname in sorted(os.listdir(data_dir)):
        if not fname.endswith(".json") or fname in EXCLUDE_JSON:
            continue
        slug = fname[:-5]
        if only_slug and slug != only_slug:
            continue
        with open(os.path.join(data_dir, fname), encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "items" not in data:
            continue
        hubs.append((slug, data))
    return hubs


def diff_article(root, slug, data):
    """1記事分の差分を構造化して返す。"""
    items = data.get("items", [])
    path = find_article(root, slug)
    result = {"slug": slug, "json_updated_at": data.get("updated_at", ""),
              "json_items": len(items), "article": path, "missing": [],
              "extra": [], "rank_diff": [], "price_diff": [], "score_diff": [],
              "review_diff": [], "name_diff": [], "warnings": []}
    if path is None:
        result["warnings"].append("対応HTMLが無い(bot新規ハブの可能性)")
        result["missing"] = [(i + 1, it) for i, it in enumerate(items)]
        return result
    page = open(path, encoding="utf-8", errors="ignore").read()
    result["marker"] = MARKER in page
    m = re.search(r"最終更新[:：]\s*([0-9][0-9\- :]+)", page)
    result["html_updated_at"] = m.group(1).strip() if m else ""
    cards = parse_cards(page)
    result["html_cards"] = len(cards)
    by_code = {c["code"]: c for c in cards if c["code"]}
    codes = [it.get("itemCode") for it in items]
    if len(codes) != len(set(codes)):
        result["warnings"].append("JSON内に itemCode 重複あり")
    for i, it in enumerate(items, start=1):
        card = by_code.get(it.get("itemCode"))
        if card is None:
            result["missing"].append((i, it))
            continue
        if card["rank"] != i:
            result["rank_diff"].append((it.get("clean_name", ""), card["rank"], i))
        if card["price"] != fmt_price(it):
            result["price_diff"].append((it.get("clean_name", ""), card["price"], fmt_price(it)))
        if card["score"] and abs(float(card["score"]) - float(it.get("rate", 0) or 0)) > 0.001:
            result["score_diff"].append((it.get("clean_name", ""), card["score"], it.get("rate")))
        if card["rev"]:
            avg, cnt = float(card["rev"][0]), int(card["rev"][1].replace(",", ""))
            if abs(avg - float(it.get("reviewAverage", 0) or 0)) > 0.001 or \
               cnt != int(it.get("reviewCount", 0) or 0):
                result["review_diff"].append(
                    (it.get("clean_name", ""), card["rev"],
                     (it.get("reviewAverage"), it.get("reviewCount"))))
        if strip_suffix(card["name"]) != (it.get("clean_name") or ""):
            result["name_diff"].append((card["name"], it.get("clean_name", "")))
    for c in cards:
        if c["code"] not in codes:
            result["extra"].append(c)
    # 比較表(上位10件)がJSON順と合っているか
    table_ranks = re.findall(r'第(\d+)位</td>\s*<td><a href="#rank-(\d+)"', page)
    expect = [(str(i), str(i)) for i in range(1, min(10, len(items)) + 1)]
    if table_ranks != expect:
        result["warnings"].append(f"比較表の行がJSON上位と不一致: 表={table_ranks} 期待={expect}")
    # 件数表記
    for n in re.findall(r"厳選(\d+)(?:モデル|アイテム)", page):
        if int(n) != len(items):
            result["warnings"].append(f"件数表記 厳選{n} がJSON {len(items)}件と不一致")
    return result


def has_diff(d):
    # 最終更新日だけの差(JSON側の文章リフレッシュ等)は適用対象にしない。
    # 日付だけ進めると「更新した」ことになってしまうため。
    return bool(d["missing"] or d["extra"] or d["rank_diff"] or d["price_diff"]
                or d["score_diff"] or d["review_diff"] or d["name_diff"])


# ---------------------------------------------------------------- 適用
def load_override(root, slug, item_code):
    path = os.path.join(root, "scripts", "ranking_overrides", f"{slug}.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f).get(item_code, {})


def esc(text):
    return html_mod.escape(str(text or ""), quote=True)


def build_new_card(item, rank, override):
    """新規商品カード。文章は override 優先、無ければbot生成文(検品で通常落ちる)。"""
    name = override.get("clean_name") or item.get("clean_name", "")
    catch = override.get("catchphrase", item.get("catchphrase", ""))
    review = override.get("editorial_review", item.get("editorial_review", ""))
    pros = override.get("pros", item.get("pros", []))
    cons = override.get("cons", item.get("cons", []))
    specs = item.get("specs", [])
    price = fmt_price(item)
    rate = item.get("rate", "")
    rev = f"★{item.get('reviewAverage')}（{int(item.get('reviewCount', 0) or 0):,}件）"
    badge = "top1" if rank == 1 else "top2" if rank == 2 else "top3" if rank == 3 else "default"
    gallery = "".join(
        f'<img src="{esc(u)}" alt="{esc(name)}" loading="lazy" />'
        for u in item.get("images", [])[:3])
    pros_html = "".join(f"<li>{esc(p)}</li>" for p in pros)
    cons_html = "".join(f"<li>{esc(c)}</li>" for c in cons)
    extra_specs = "".join(
        f"<li>・<strong>{esc(s.split(':', 1)[0] if ':' in s else '仕様')}</strong>: "
        f"{esc(s.split(':', 1)[1] if ':' in s else s)}</li>" for s in specs)
    catch_html = ""
    if catch:
        catch_html = ('<div style="font-weight:700; color:#0d9488; margin-bottom:1.1rem; '
                      f'font-size:1.05rem;">\u3010注目\u3011{esc(catch)}</div>')
    return f"""<section class="rank-card" id="rank-{rank}">
          <div class="rank-badge-wrap">
            <div class="rank-badge {badge}">#{rank}</div>
            <span class="rank-badge-label">おすすめ第{rank}位（総合スコア: {rate}点）</span>
          </div>
          <h2 class="rank-item-title">第{rank}位：{esc(name)}</h2>
          {catch_html}
          <div class="rank-gallery">
            {gallery}
          </div>
          <div class="deep-review-box">
            <h4>{esc(override.get('review_heading', '仕様データと注目ポイント'))}</h4>
            <p>{esc(review)}</p>
          </div>
          <div class="pros-cons-grid">
            <div class="pros-box">
              <h5>{esc(override.get('pros_heading', '強みと向いている用途'))}</h5>
              <ul>{pros_html}</ul>
            </div>
            <div class="cons-box">
              <h5>{esc(override.get('cons_heading', '導入する前の確認点'))}</h5>
              <ul>{cons_html}</ul>
            </div>
          </div>
          <ul class="specs-list">
            <li>・<strong>参考価格</strong>: {price}</li><li>・<strong>楽天レビュー</strong>: {rev}</li>{extra_specs}
          </ul>
          <div class="rank-cta-row">
            <div>
              <span style="font-size:0.75rem; color:#64748b; display:block;">楽天市場 参考価格（税込）</span>
              <span class="rank-price">{price}</span>
            </div>
            <a href="{esc(item.get('affiliateUrl', ''))}" target="_blank" rel="noopener noreferrer nofollow" class="rank-cta-btn">
              <span>楽天市場で最新価格・在庫を見る</span>
            </a>
          </div>
        </section>"""


def renumber_card(body, item, rank):
    """既存カードの本文は触らず、順位と事実(価格/スコア/レビュー)だけ同期する。"""
    badge = "top1" if rank == 1 else "top2" if rank == 2 else "top3" if rank == 3 else "default"
    body = re.sub(r'id="rank-\d+"', f'id="rank-{rank}"', body, count=1)
    body = re.sub(r'class="rank-badge (?:top1|top2|top3|default)">#\d+',
                  f'class="rank-badge {badge}">#{rank}', body, count=1)
    body = re.sub(r"おすすめ第\d+位（総合スコア: [\d.]+点）",
                  f"おすすめ第{rank}位（総合スコア: {item.get('rate', '')}点）", body, count=1)
    body = re.sub(r'(<h2 class="rank-item-title">)第\d+位[：:]',
                  rf"\g<1>第{rank}位：", body, count=1)
    price = fmt_price(item)
    body = re.sub(r'(class="rank-price"[^>]*>)[^<]+', rf"\g<1>{price}", body, count=1)
    body = re.sub(r"(<strong>参考価格</strong>: )[\d,]+円", rf"\g<1>{price}", body, count=1)
    rev = f"★{item.get('reviewAverage')}（{int(item.get('reviewCount', 0) or 0):,}件）"
    body = re.sub(r"(<strong>楽天レビュー</strong>: )★[\d.]+[（(][\d,]+件[）)]",
                  rf"\g<1>{rev}", body, count=1)
    return body


def rebuild_table(page, items, name_by_code):
    """比較表(tbody)をJSON上位10件で作り直す。表が無い記事はそのまま。"""
    m = re.search(r"(<tbody>)(.*?)(</tbody>)", page, re.S)
    if not m or "第1位</td>" not in m.group(2):
        return page
    rows = ""
    for i, item in enumerate(items[:10], start=1):
        name = strip_suffix(name_by_code.get(item.get("itemCode")) or item.get("clean_name", ""))
        hl = ' class="highlight"' if i <= 3 else ""
        rows += f"""
        <tr{hl}>
          <td style="font-weight:800; text-align:center; white-space:nowrap;">第{i}位</td>
          <td><a href="#rank-{i}" style="color:#0f172a; text-decoration:none; font-weight:700;">{esc(name)}</a></td>
          <td style="color:#e11d48; font-weight:800; white-space:nowrap;">{fmt_price(item)}</td>
          <td style="font-weight:700; color:#475569; white-space:nowrap; font-size:0.85rem;">★{item.get('reviewAverage')} ({int(item.get('reviewCount', 0) or 0):,}件)</td>
          <td style="font-weight:800; color:#0d9488; white-space:nowrap;">{item.get('rate', '')}点</td>
          <td style="white-space:nowrap;"><a href="{esc(item.get('affiliateUrl', ''))}" target="_blank" rel="noopener noreferrer nofollow" style="color:#0284c7; font-weight:700;">楽天詳細 ↗</a></td>
        </tr>
        """
    return page[:m.start()] + m.group(1) + rows + m.group(3) + page[m.end():]


def apply_article(root, slug, data, diff, backup_dir):
    """検品を通った場合だけ書き込む。戻り値 (status, messages)。"""
    msgs = []
    if diff["article"] is None:
        return "blocked", ["対応HTMLが無いため自動適用しない(新規ハブは手動作成)"]
    if diff["extra"]:
        names = ", ".join(c["name"] for c in diff["extra"])
        return "blocked", [f"HTMLにだけあるカード{len(diff['extra'])}件は自動削除しない: {names}"]
    if diff["name_diff"]:
        return "blocked", [f"商品名の不一致{len(diff['name_diff'])}件は手動確認: {diff['name_diff']}"]
    items = data.get("items", [])
    page = open(diff["article"], encoding="utf-8").read()
    cards = parse_cards(page)
    if not cards:
        return "blocked", ["rank-card が見つからない"]
    by_code = {c["code"]: c for c in cards if c["code"]}
    name_by_code = {c["code"]: c["name"] for c in cards if c["code"]}

    # 新規商品の文章検品(1件でも落ちたら記事ごと止める)
    new_bodies = {}
    for rank, item in diff["missing"]:
        ov = load_override(root, slug, item.get("itemCode"))
        fails = []
        fails += inspect_prose(ov.get("catchphrase", item.get("catchphrase", "")),
                               f"#{rank} catchphrase")
        fails += inspect_prose(ov.get("editorial_review", item.get("editorial_review", "")),
                               f"#{rank} editorial_review")
        for p in ov.get("pros", item.get("pros", [])):
            fails += inspect_prose(p, f"#{rank} pros")
        for c in ov.get("cons", item.get("cons", [])):
            fails += inspect_prose(c, f"#{rank} cons")
        if not item.get("affiliateUrl") or not item.get("images"):
            fails.append(f"#{rank} affiliateUrl/画像が無い")
        if fails:
            msgs.append(f"新規 #{rank} {item.get('clean_name')} の文章検品NG "
                        f"({len(fails)}件)。scripts/ranking_overrides/{slug}.json に"
                        f" itemCode={item.get('itemCode')} の個別原稿を用意すること")
            msgs += [f"  - {f}" for f in fails]
        else:
            new_bodies[item.get("itemCode")] = build_new_card(item, rank, ov)
            name_by_code[item.get("itemCode")] = ov.get("clean_name") or item.get("clean_name", "")
    if msgs:
        return "blocked", msgs

    # カード群をJSON順に組み直す(既存本文はそのまま、順位と事実だけ同期)
    ordered = []
    for rank, item in enumerate(items, start=1):
        code = item.get("itemCode")
        if code in new_bodies:
            ordered.append(new_bodies[code])
        else:
            ordered.append(renumber_card(by_code[code]["body"], item, rank))
    first, last = cards[0]["span"][0], cards[-1]["span"][1]
    candidate = page[:first] + "\n        \n        ".join(ordered) + page[last:]
    candidate = rebuild_table(candidate, items, name_by_code)
    # 件数表記と最終更新(タイトル/metaは触らない)
    old_n, new_n = len(cards), len(items)
    if old_n != new_n:
        candidate = candidate.replace(f"厳選{old_n}モデル", f"厳選{new_n}モデル")
        candidate = candidate.replace(f"厳選{old_n}アイテム", f"厳選{new_n}アイテム")
        if re.search(rf"{old_n}選|TOP{old_n}\b", candidate):
            msgs.append(f"警告: 「{old_n}選/TOP{old_n}」表記が残っている可能性。"
                        "タイトル・meta含め手動で確認すること")
    if data.get("updated_at"):
        candidate = re.sub(r"(最終更新[:：]\s*)[0-9][0-9\- :]+",
                           rf"\g<1>{data['updated_at']}", candidate, count=1)
    fails, warns = inspect_candidate(page, candidate, slug)
    msgs += [f"警告: {w}" for w in warns]
    if fails:
        return "blocked", msgs + [f"候補HTML検品NG: {f}" for f in fails]
    if candidate == page:
        return "unchanged", msgs
    os.makedirs(backup_dir, exist_ok=True)
    shutil.copy2(diff["article"],
                 os.path.join(backup_dir, os.path.basename(diff["article"])))
    with open(diff["article"], "w", encoding="utf-8") as f:
        f.write(candidate)
    return "applied", msgs


# ---------------------------------------------------------------- 表示
def print_diff(d):
    print(f"\n== {d['slug']}  JSON {d['json_items']}件 (更新 {d['json_updated_at']}) / "
          f"HTML {d.get('html_cards', '-')}件 (最終更新 {d.get('html_updated_at', '-')})"
          f" marker={'有' if d.get('marker') else '無'}")
    for rank, it in d["missing"]:
        print(f"  新規未反映 #{rank} {it.get('clean_name')} {fmt_price(it)} "
              f"score={it.get('rate')} ★{it.get('reviewAverage')}"
              f"({it.get('reviewCount')}件) {it.get('itemCode')}")
    for c in d["extra"]:
        print(f"  HTMLのみ #{c['rank']} {c['name']} {c['price']}")
    for name, old, new in d["rank_diff"]:
        print(f"  順位差 {name}: HTML#{old} -> JSON#{new}")
    for name, old, new in d["price_diff"]:
        print(f"  価格差 {name}: HTML {old} -> JSON {new}")
    for name, old, new in d["score_diff"]:
        print(f"  スコア差 {name}: HTML {old} -> JSON {new}")
    for name, old, new in d["review_diff"]:
        print(f"  レビュー差 {name}: HTML {old} -> JSON {new}")
    for old, new in d["name_diff"]:
        print(f"  商品名差 HTML「{old}」 / JSON「{new}」")
    for w in d["warnings"]:
        print(f"  警告: {w}")
    if not has_diff(d):
        if d.get("json_updated_at") != d.get("html_updated_at"):
            print("  商品差分なし(JSON更新日のみ新しい。日付だけの反映はしない)")
        else:
            print("  差分なし")


def main(argv=None):
    ap = argparse.ArgumentParser(description="botランキング差分検出と安全反映")
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), help="リポジトリルート(既定: scripts/ の親)")
    ap.add_argument("--slug", help="対象スラッグを1件に絞る")
    ap.add_argument("--apply", action="store_true", help="検品を通った記事だけ適用")
    ap.add_argument("--json", action="store_true", help="JSONで出力")
    ap.add_argument("--backup-dir", help="バックアップ先(既定: <root>/.ranking_diff_backup/<日時>)")
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    hubs = load_hubs(root, args.slug)
    if not hubs:
        print(f"対象JSONが無い: {root}/data/special_features", file=sys.stderr)
        return 2
    diffs = [diff_article(root, slug, data) for slug, data in hubs]
    summary = {
        "articles": len(diffs),
        "json_items": sum(d["json_items"] for d in diffs),
        "html_cards": sum(d.get("html_cards", 0) for d in diffs),
        "missing": sum(len(d["missing"]) for d in diffs),
        "extra": sum(len(d["extra"]) for d in diffs),
        "rank_diff": sum(len(d["rank_diff"]) for d in diffs),
        "price_diff": sum(len(d["price_diff"]) for d in diffs),
        "score_diff": sum(len(d["score_diff"]) for d in diffs),
        "review_diff": sum(len(d["review_diff"]) for d in diffs),
        "articles_with_diff": sum(1 for d in diffs if has_diff(d)),
    }
    if args.json and not args.apply:
        def clean(d):
            d = dict(d)
            d["missing"] = [{"rank": r, "clean_name": it.get("clean_name"),
                             "itemPrice": it.get("itemPrice"), "rate": it.get("rate"),
                             "itemCode": it.get("itemCode")} for r, it in d["missing"]]
            d["extra"] = [{"rank": c["rank"], "name": c["name"]} for c in d["extra"]]
            return d
        print(json.dumps({"summary": summary, "articles": [clean(d) for d in diffs]},
                         ensure_ascii=False, indent=2))
        return 1 if summary["articles_with_diff"] else 0
    for d in diffs:
        print_diff(d)
    print(f"\n合計: 記事{summary['articles']} / JSON{summary['json_items']}件 / "
          f"HTML{summary['html_cards']}件 / 未反映{summary['missing']}件 / "
          f"HTMLのみ{summary['extra']}件 / 順位差{summary['rank_diff']}件 / "
          f"価格差{summary['price_diff']}件 / スコア差{summary['score_diff']}件 / "
          f"レビュー差{summary['review_diff']}件 / 差分あり記事{summary['articles_with_diff']}")
    if not args.apply:
        print("dry-run(書き込みなし)。適用は --apply")
        return 1 if summary["articles_with_diff"] else 0
    backup_dir = args.backup_dir or os.path.join(
        root, ".ranking_diff_backup",
        datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    blocked = applied = 0
    for (slug, data), d in zip(hubs, diffs):
        if not has_diff(d):
            print(f"[skip] {slug}: 差分なし")
            continue
        status, msgs = apply_article(root, slug, data, d, backup_dir)
        print(f"[{status}] {slug}")
        for msg in msgs:
            print(f"  {msg}")
        blocked += status == "blocked"
        applied += status == "applied"
    print(f"\n適用 {applied}記事 / ブロック {blocked}記事 / バックアップ: {backup_dir}")
    if applied:
        print("次: git diff で全件目視 -> ローカルビルド -> 検品 -> 最後に1回だけpush/デプロイ")
    return 2 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
