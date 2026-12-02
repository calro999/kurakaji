import urllib.request, urllib.parse, json, time, re, html, os

app_id = os.environ.get('RAKUTEN_APP_ID', '4b79f26f-f12a-4720-88b2-c3705cd31fa3')
access_key = os.environ.get('RAKUTEN_ACCESS_KEY', 'pk_XWavxZXgqjGudZN5TIIniTSCTQ1vQ7Q14IK1Ce0aJ7Y')
affiliate_id = os.environ.get('RAKUTEN_AFFILIATE_ID', '54d2a438.4bc4abc2.54d2a439.aa1be583')
api_url = 'https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260401'

targets = [
    ('articles/cluster/air-fryer-vs-toaster-comparison.html', 'ノンフライヤー 小型 コンパクト'),
    ('articles/cluster/cordless-vacuum-vs-robot-cleaner.html', 'コードレス掃除機 軽量 一人暮らし'),
    ('articles/cluster/electric-blanket-vs-panel-heater.html', 'パネルヒーター デスク 足元 省エネ'),
    ('articles/cluster/electric-snow-blower-real-experience.html', '電動除雪機 家庭用 小型'),
    ('articles/cluster/humidifier-steam-vs-ultrasonic.html', '加湿器 スチーム式 卓上 小型'),
    ('articles/cluster/single-life-appliance-package-vs-single.html', '一人暮らし 家電セット 新生活'),
    ('articles/cluster/single-life-breaker-trip-prevention.html', '節電タップ 個別スイッチ 雷ガード'),
    ('articles/cluster/single-life-dishwasher-necessity.html', '食洗機 工事不要 タンク式 小型'),
]

def clean_name(raw_name):
    clean = re.sub(r'【[^】]*】', ' ', raw_name)
    clean = re.sub(r'\[[^\]]*\]', ' ', clean)
    clean = re.sub(r'★[^★]*★', ' ', clean)
    clean = re.sub(r'[!！?？／/|｜]', ' ', clean)
    for term in ['送料無料', '即納', 'あす楽', 'ポイント10倍', '公式', '正規品', 'レビュー特典', 'クーポン配布中']:
        clean = clean.replace(term, ' ')
    return ' '.join(clean.split())[:42]

def fetch_top_item(keyword):
    params = {
        'applicationId': app_id,
        'accessKey': access_key,
        'affiliateId': affiliate_id,
        'keyword': keyword,
        'format': 'json',
        'hits': 10,
        'imageFlag': 1
    }
    url = f"{api_url}?{urllib.parse.urlencode(params)}"
    for _ in range(5):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'KurakajiBot/2.0'})
            with urllib.request.urlopen(req, timeout=15) as res:
                data = json.loads(res.read().decode('utf-8'))
                for it in data.get('Items', []):
                    item = it.get('Item', {})
                    code = item.get('itemCode')
                    name = item.get('itemName', '')
                    price = item.get('itemPrice', 0)
                    aff_url = item.get('affiliateUrl', '')
                    imgs = [img.get('imageUrl') for img in item.get('mediumImageUrls', []) if img.get('imageUrl')]
                    if not code or price < 1000 or not imgs or not aff_url:
                        continue
                    return {
                        'code': code,
                        'name': clean_name(name),
                        'price': f"{price:,}円",
                        'aff_url': aff_url,
                        'image': imgs[0].replace('?_ex=128x128', '?_ex=600x600'),
                        'shop': item.get('shopName', '')
                    }
        except Exception:
            time.sleep(2.5)
    return None

evidence = []

for fpath, kw in targets:
    item = fetch_top_item(kw)
    time.sleep(1.2)
    if not item:
        print(f"FAILED: {fpath}")
        continue
        
    evidence.append({'file': fpath, **item})
    
    with open(fpath, 'r', encoding='utf-8') as f:
        content = f.read()
        
    card_html = f"""
    <!-- Recommended Product via Rakuten API -->
    <section class="recommended-product-box" style="background: #ffffff; border: 2px solid #e2e8f0; border-radius: 16px; padding: 24px; margin: 2.5rem 0; box-shadow: 0 4px 12px rgba(0,0,0,0.04);">
      <span style="display: inline-block; background: #0f172a; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 12px;">PR・編集部おすすめ検証アイテム</span>
      <div style="display: flex; flex-wrap: wrap; gap: 20px; align-items: center;">
        <img src="{item['image']}" alt="{html.escape(item['name'])}" style="width: 140px; height: 140px; object-fit: contain; border-radius: 10px; background: #f8fafc; border: 1px solid #f1f5f9;" loading="lazy" />
        <div style="flex: 1; min-width: 240px;">
          <h3 style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin: 0 0 8px 0; line-height: 1.4;">{html.escape(item['name'])}</h3>
          <div style="font-size: 1.25rem; font-weight: 800; color: #e11d48; margin-bottom: 12px;">{item['price']} <span style="font-size: 0.8rem; color: #64748b; font-weight: normal;">(税込・{html.escape(item['shop'])})</span></div>
          <a href="{item['aff_url']}" target="_blank" rel="noopener noreferrer sponsored" style="display: inline-block; background: linear-gradient(135deg, #e11d48 0%, #be123c 100%); color: #fff; padding: 10px 24px; border-radius: 8px; font-weight: 800; font-size: 0.92rem; text-decoration: none; box-shadow: 0 4px 10px rgba(225,29,72,0.25);">
            楽天市場で価格・在庫を見る →
          </a>
        </div>
      </div>
    </section>
"""
    # Insert before related-articles-box or footer
    pos = content.find('<section class="related-articles-box"')
    if pos == -1:
        pos = content.find('<footer')
    if pos != -1:
        content = content[:pos] + card_html + "\n" + content[pos:]
        with open(fpath, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"SUCCESS: {fpath} -> {item['code']} ({item['price']})")

with open('scripts/cluster_8_rakuten_evidence.json', 'w', encoding='utf-8') as f:
    json.dump(evidence, f, ensure_ascii=False, indent=2)
