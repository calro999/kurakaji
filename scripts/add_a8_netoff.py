import os

url = "https://px.a8.net/svt/ejp?a8mat=4BIH3G+CMVHR6+1SOW+1NM4SY"

targets = [
    'articles/cluster/single-life-appliances-regret-top5.html',
    'articles/cluster/single-life-appliance-package-vs-single.html',
    'articles/compact-rice-cooker-single-best7.html',
    'articles/handy-vacuum-cleaner-best7.html',
    'articles/compact-air-fryer-best7.html',
    'articles/compact-toaster-oven-best7.html',
    'articles/compact-air-purifier-humidifier-best7.html',
]

box_html = f"""
    <!-- A8 Affiliate Box: Netoff Appliance Buyback -->
    <section class="a8-promo-box" style="background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 16px; padding: 22px; margin: 2.5rem 0; box-shadow: 0 4px 12px rgba(15,23,42,0.04);">
      <span style="display: inline-block; background: #475569; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 10px;">PR・買い替え時の賢い処分方法</span>
      <h3 style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin: 0 0 8px 0;">古い家電を捨てる前に！宅配買取で現金化して買い替え資金に</h3>
      <p style="font-size: 0.92rem; color: #334155; line-height: 1.65; margin: 0 0 14px 0;">新しい家電へ買い替える際、まだ使える古い家電を粗大ゴミで処分すると費用がかかります。ネットオフの宅配買取なら自宅から箱に詰めて送るだけで手軽に査定・現金化でき、次の家電の購入資金に充てられます。</p>
      <a href="{url}" target="_blank" rel="noopener noreferrer sponsored" style="display: inline-flex; align-items: center; gap: 6px; background: #0f172a; color: #fff; padding: 10px 22px; border-radius: 8px; font-weight: 800; font-size: 0.9rem; text-decoration: none;">
        ネットオフ家電買取で無料査定を見る →
      </a>
    </section>
"""

for fpath in targets:
    if not os.path.exists(fpath):
        continue
    with open(fpath, 'r', encoding='utf-8') as f:
        content = f.read()
    if url in content:
        print(f"Already exists: {fpath}")
        continue
    pos = content.find('<section class="related-articles-box"')
    if pos == -1:
        pos = content.find('<footer')
    if pos != -1:
        content = content[:pos] + box_html + "\n" + content[pos:]
        with open(fpath, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"Added Netoff A8 link to {fpath}")
