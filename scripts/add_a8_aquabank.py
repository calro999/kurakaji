import os

url = "https://px.a8.net/svt/ejp?a8mat=4BIH3G+E7FO82+4NAI+60H7M"

targets = [
    'articles/compact-electric-kettle-best7.html',
    'articles/compact-coffee-maker-best7.html',
    'articles/compact-rice-cooker-single-best7.html',
    'articles/cluster/electric-kettle-vs-pot-cost.html',
    'articles/cluster/compact-rice-cooker-tasty-guide.html',
]

box_html = f"""
    <!-- A8 Affiliate Box: AquaBank -->
    <section class="a8-promo-box" style="background: linear-gradient(135deg, #ecfeff 0%, #cffafe 100%); border: 1.5px solid #67e8f9; border-radius: 16px; padding: 22px; margin: 2.5rem 0; box-shadow: 0 4px 12px rgba(6, 182, 212, 0.06);">
      <span style="display: inline-block; background: #0891b2; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 10px;">PR・定額で飲み放題のウォーターサーバー</span>
      <h3 style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin: 0 0 8px 0;">重いペットボトルの買い出し不要！水道水を注ぐだけの定額水素水サーバー</h3>
      <p style="font-size: 0.92rem; color: #334155; line-height: 1.65; margin: 0 0 14px 0;">美味しいコーヒーやご飯を炊くなら「お水」も重要。アクアバンクならボトルの受け取りやゴミ出しの手間がなく、水道水を注ぐだけで冷水・温水・水素水が定額でたっぷり使えます。</p>
      <a href="{url}" target="_blank" rel="noopener noreferrer sponsored" style="display: inline-flex; align-items: center; gap: 6px; background: #0891b2; color: #fff; padding: 10px 22px; border-radius: 8px; font-weight: 800; font-size: 0.9rem; text-decoration: none;">
        アクアバンクの詳細を見る →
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
        print(f"Added AquaBank A8 link to {fpath}")
