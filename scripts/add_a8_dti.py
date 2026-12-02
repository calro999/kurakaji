import os

url = "https://px.a8.net/svt/ejp?a8mat=4BIH3G+EKJ7J6+1QFI+354KNM"

targets = [
    'articles/cluster/single-life-appliance-package-vs-single.html',
    'articles/cluster/single-life-appliances-regret-top5.html',
    'articles/cluster/single-life-breaker-trip-prevention.html',
    'articles/cluster/single-life-dishwasher-necessity.html',
]

box_html = f"""
    <!-- A8 Affiliate Box: DTI Hikari -->
    <section class="a8-promo-box" style="background: linear-gradient(135deg, #eff6ff 0%, #dbeafe 100%); border: 1.5px solid #93c5fd; border-radius: 16px; padding: 22px; margin: 2.5rem 0; box-shadow: 0 4px 12px rgba(37, 99, 235, 0.06);">
      <span style="display: inline-block; background: #2563eb; color: #fff; font-size: 0.72rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 10px;">PR・新生活の通信費を節約</span>
      <h3 style="font-size: 1.15rem; font-weight: 800; color: #0f172a; margin: 0 0 8px 0;">一人暮らしの固定費見直し！シンプル＆おトクな光回線「DTI光」</h3>
      <p style="font-size: 0.92rem; color: #334155; line-height: 1.65; margin: 0 0 14px 0;">スマート家電や在宅ワークを快適に使うなら安定した光回線が必須。DTI光は契約期間の縛りがなく、auスマホとのセット割やキャッシュバック特典も充実しているため、新生活のスタートに最適です。</p>
      <a href="{url}" target="_blank" rel="noopener noreferrer sponsored" style="display: inline-flex; align-items: center; gap: 6px; background: #2563eb; color: #fff; padding: 10px 22px; border-radius: 8px; font-weight: 800; font-size: 0.9rem; text-decoration: none;">
        DTI光のプラン・特典を見る →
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
        print(f"Added DTI Hikari A8 link to {fpath}")
