import os

url = "https://px.a8.net/svt/ejp?a8mat=4BIH3G+EBLPGI+4AXS+5Z6WY"

targets = [
    'articles/cluster/ac-keep-on-vs-off-electricity-test.html',
    'articles/cluster/circulator-vs-fan-electricity-cost.html',
    'articles/cluster/dehumidifier-vs-ac-dry-cost.html',
    'articles/cluster/electric-blanket-vs-panel-heater.html',
    'articles/cluster/electric-kettle-vs-pot-cost.html',
    'articles/cluster/kotatsu-electricity-cost.html',
    'articles/cluster/panel-heater-vs-ceramic.html',
    'articles/cluster/winter-electricity-bill-saving-hacks.html',
]

box_html = f"""
    <!-- A8 Affiliate Box: Lpio Denki -->
    <section class="a8-promo-box" style="background: linear-gradient(135deg, #f0fdf4 0%, #dcfce7 100%); border: 1.5px solid #86efac; border-radius: 16px; padding: 22px; margin: 2.5rem 0; box-shadow: 0 4px 12px rgba(22, 163, 74, 0.06);">
      <span style="display: inline-block; background: #16a34a; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 10px;">PR・電気代を根本から見直す</span>
      <h3 style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin: 0 0 8px 0;">家電の節電とあわせて「電力会社のプラン」も見直しませんか？</h3>
      <p style="font-size: 0.92rem; color: #334155; line-height: 1.65; margin: 0 0 14px 0;">節電家電への買い替えだけでなく、契約する電力会社を見直すことで毎月の固定費をさらに圧縮できます。エルピオでんきならWebから最短数分で切り替えシミュレーションが可能です。</p>
      <a href="{url}" target="_blank" rel="noopener noreferrer sponsored" style="display: inline-flex; align-items: center; gap: 6px; background: #16a34a; color: #fff; padding: 10px 22px; border-radius: 8px; font-weight: 800; font-size: 0.9rem; text-decoration: none;">
        エルピオでんきの料金プランを見る →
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
        print(f"Added Lpio Denki A8 link to {fpath}")
