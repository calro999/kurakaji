import urllib.request, urllib.parse, json, time, re, html, os

app_id = os.environ.get('RAKUTEN_APP_ID', '4b79f26f-f12a-4720-88b2-c3705cd31fa3')
access_key = os.environ.get('RAKUTEN_ACCESS_KEY', 'pk_XWavxZXgqjGudZN5TIIniTSCTQ1vQ7Q14IK1Ce0aJ7Y')
affiliate_id = os.environ.get('RAKUTEN_AFFILIATE_ID', '54d2a438.4bc4abc2.54d2a439.aa1be583')
api_url = 'https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260401'

targets = [
    {
        'file': 'articles/compact-ceramic-heater-best7.html',
        'keyword': 'セラミックファンヒーター 人感センサー 小型',
        'needed': 7
    },
    {
        'file': 'articles/compact-electric-blanket-best7.html',
        'keyword': '電気毛布 洗える 敷き 掛け 省エネ',
        'needed': 7
    },
    {
        'file': 'articles/compact-shoe-dryer-best7.html',
        'keyword': '靴乾燥機 くつ乾燥機 オゾン 脱臭',
        'needed': 7
    },
    {
        'file': 'articles/multifunction-cooker-compact-best7.html',
        'keyword': '電気鍋 一人用 マルチクッカー グリル鍋',
        'needed': 7
    },
    {
        'file': 'articles/single-person-kotatsu-heater-best10.html',
        'keyword': '一人用こたつ デスクこたつ 3点セット',
        'needed': 10
    }
]

def clean_name(raw_name):
    clean = re.sub(r'【[^】]*】', ' ', raw_name)
    clean = re.sub(r'\[[^\]]*\]', ' ', clean)
    clean = re.sub(r'★[^★]*★', ' ', clean)
    clean = re.sub(r'◆[^◆]*◆', ' ', clean)
    clean = re.sub(r'[!！?？／/|｜]', ' ', clean)
    for term in ['送料無料', '即納', 'あす楽', 'ポイント10倍', '公式', '正規品', 'レビュー特典', 'クーポン配布中', 'エントリーでP10倍']:
        clean = clean.replace(term, ' ')
    clean = ' '.join(clean.split())
    return clean[:42]

def fetch_rakuten_items(keyword, needed):
    params = {
        'applicationId': app_id,
        'accessKey': access_key,
        'affiliateId': affiliate_id,
        'keyword': keyword,
        'format': 'json',
        'hits': 30,
        'imageFlag': 1
    }
    url = f"{api_url}?{urllib.parse.urlencode(params)}"
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'KurakajiBot/2.0'})
            with urllib.request.urlopen(req, timeout=15) as res:
                data = json.loads(res.read().decode('utf-8'))
                raw_items = data.get('Items', [])
                valid = []
                seen = set()
                for it in raw_items:
                    item = it.get('Item', {})
                    code = item.get('itemCode')
                    name = item.get('itemName', '')
                    price = item.get('itemPrice', 0)
                    item_url = item.get('itemUrl', '')
                    aff_url = item.get('affiliateUrl', '')
                    imgs = [img.get('imageUrl') for img in item.get('mediumImageUrls', []) if img.get('imageUrl')]
                    if not code or code in seen or price < 1500 or not imgs or not aff_url:
                        continue
                    if any(ng in name for ng in ['リサイクル', '回収', '部品', '交換用', '取扱説明書', 'カバーのみ']):
                        continue
                    seen.add(code)
                    valid.append({
                        'code': code,
                        'name': clean_name(name),
                        'raw_name': name,
                        'price': price,
                        'price_str': f"{price:,}円",
                        'item_url': item_url,
                        'aff_url': aff_url,
                        'images': [img.replace('?_ex=128x128', '?_ex=600x600') for img in imgs[:3]],
                        'shop_name': item.get('shopName', '')
                    })
                    if len(valid) == needed:
                        break
                return valid
        except Exception as e:
            time.sleep(2.5)
    return []

evidence_log = []

for t in targets:
    fpath = t['file']
    needed = t['needed']
    items = fetch_rakuten_items(t['keyword'], needed)
    time.sleep(1.2)
    
    if len(items) < needed:
        print(f"ERROR: Only {len(items)}/{needed} for {fpath}")
        continue
        
    with open(fpath, 'r', encoding='utf-8') as f:
        content = f.read()
        
    # Update each rank-card
    for idx, it in enumerate(items, 1):
        evidence_log.append({
            'file': fpath,
            'rank': idx,
            'itemCode': it['code'],
            'itemName': it['name'],
            'itemPrice': it['price_str'],
            'itemUrl': it['item_url'],
            'affiliateUrl': it['aff_url']
        })
        
        card_pattern = rf'(<section class="rank-card" id="rank-{idx}">.*?</section>)'
        m = re.search(card_pattern, content, flags=re.DOTALL)
        if not m:
            continue
        card = m.group(1)
        
        # Update title
        card = re.sub(r'<h2 class="rank-item-title">.*?</h2>', f'<h2 class="rank-item-title">第{idx}位：{html.escape(it["name"])}</h2>', card)
        # Update gallery images
        gallery_imgs = "".join([f'<img src="{img}" alt="{html.escape(it["name"])}" loading="lazy" />' for img in it['images']])
        card = re.sub(r'<div class="rank-gallery">.*?</div>', f'<div class="rank-gallery">\n          {gallery_imgs}\n        </div>', card, flags=re.DOTALL)
        # Update price
        card = re.sub(r'<span class="rank-price">.*?</span>', f'<span class="rank-price">{it["price_str"]}</span>', card)
        # Update affiliate link
        card = re.sub(r'<a href="https://hb\.afl\.rakuten\.co\.jp/[^"]+"', f'<a href="{it["aff_url"]}"', card)
        
        content = content.replace(m.group(1), card)
        
    with open(fpath, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"Updated {fpath} ({len(items)} unique live Rakuten items)")

with open('scripts/rakuten_api_evidence_2026_12_02.json', 'w', encoding='utf-8') as f:
    json.dump(evidence_log, f, ensure_ascii=False, indent=2)

print(f"Saved evidence for {len(evidence_log)} items.")
