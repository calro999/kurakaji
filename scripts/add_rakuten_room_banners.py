import os, re

winter_articles = [
    'articles/compact-ceramic-heater-best7.html',
    'articles/compact-electric-blanket-best7.html',
    'articles/desk-panel-heater-best10.html',
    'articles/single-person-kotatsu-heater-best10.html',
    'articles/large-room-heater-best10.html',
    'articles/compact-futon-dryer-best10.html',
    'articles/wearable-blanket-rechargeable-warmer-best10.html',
    'articles/compact-window-radiator-best7.html',
    'articles/november-winter-heating-super-guide.html',
    'articles/november-compact-kotatsu-warmth.html',
    'articles/november-electric-blanket-carpet.html',
]

cleaning_articles = [
    'articles/handy-vacuum-cleaner-best7.html',
    'articles/futon-vacuum-cleaner-best7.html',
    'articles/ultrasonic-cleaner-glasses-best7.html',
    'articles/electric-lint-remover-best7.html',
    'articles/handy-garment-steamer-best7.html',
    'articles/circulator-clothes-drying-best7.html',
    'articles/compact-dehumidifier-room-drying-best7.html',
    'articles/compact-air-purifier-humidifier-best7.html',
]

winter_banner = """
    <!-- Rakuten ROOM Collection Banner: Winter -->
    <section class="rakuten-room-banner" style="background: linear-gradient(135deg, #fff1f2 0%, #ffe4e6 100%); border: 2px solid #fda4af; border-radius: 16px; padding: 24px; margin: 2.5rem 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; box-shadow: 0 8px 20px rgba(225, 29, 72, 0.08);">
      <div style="flex: 1; min-width: 240px;">
        <span style="display: inline-block; background: #e11d48; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 8px;">楽天ROOM 公式厳選コレクション</span>
        <h3 style="font-size: 1.25rem; font-weight: 800; color: #0f172a; margin: 0 0 6px 0;">🔥 冬のあったか家電10選！</h3>
        <p style="font-size: 0.9rem; color: #334155; line-height: 1.6; margin: 0;">電気代を抑えてしっかり暖かい！こたつ・電気毛布・パネルヒーターなど冬の即戦力家電を楽天ROOMでまとめてチェックできます。</p>
      </div>
      <div>
        <a href="https://room.rakuten.co.jp/jack555/1800012931202227" target="_blank" rel="noopener noreferrer" style="display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #e11d48 0%, #be123c 100%); color: #fff; padding: 12px 24px; border-radius: 9999px; font-weight: 800; font-size: 0.95rem; text-decoration: none; box-shadow: 0 4px 12px rgba(225, 29, 72, 0.25); white-space: normal; max-width: 100%; box-sizing: border-box; text-align: center; justify-content: center;">
          楽天ROOMで見る →
        </a>
      </div>
    </section>
"""

cleaning_banner = """
    <!-- Rakuten ROOM Collection Banner: Cleaning -->
    <section class="rakuten-room-banner" style="background: linear-gradient(135deg, #f0fdfa 0%, #ccfbf1 100%); border: 2px solid #5eead4; border-radius: 16px; padding: 24px; margin: 2.5rem 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; box-shadow: 0 8px 20px rgba(13, 148, 136, 0.08);">
      <div style="flex: 1; min-width: 240px;">
        <span style="display: inline-block; background: #0d9488; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 8px;">楽天ROOM 公式厳選コレクション</span>
        <h3 style="font-size: 1.25rem; font-weight: 800; color: #0f172a; margin: 0 0 6px 0;">🧹 年末の大掃除グッズ10選！</h3>
        <p style="font-size: 0.9rem; color: #334155; line-height: 1.6; margin: 0;">ハンディクリーナー・超音波洗浄機・スチーマーなど、年末の大掃除を時短で終わらせる便利アイテムを楽天ROOMでまとめてチェック。</p>
      </div>
      <div>
        <a href="https://room.rakuten.co.jp/jack555/1800012939523382" target="_blank" rel="noopener noreferrer" style="display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #0d9488 0%, #0f766e 100%); color: #fff; padding: 12px 24px; border-radius: 9999px; font-weight: 800; font-size: 0.95rem; text-decoration: none; box-shadow: 0 4px 12px rgba(13, 148, 136, 0.25); white-space: normal; max-width: 100%; box-sizing: border-box; text-align: center; justify-content: center;">
          楽天ROOMで見る →
        </a>
      </div>
    </section>
"""

def insert_banner(fpath, banner_html):
    if not os.path.exists(fpath):
        print(f"Not found: {fpath}")
        return
    with open(fpath, 'r', encoding='utf-8') as f:
        content = f.read()
    if 'rakuten-room-banner' in content:
        print(f"Already has banner: {fpath}")
        return
    # Insert before related-articles-box or faq-box
    target_pos = content.find('<section class="related-articles-box"')
    if target_pos == -1:
        target_pos = content.find('<section class="faq-box"')
    if target_pos == -1:
        target_pos = content.find('<div class="faq-box"')
    if target_pos == -1:
        target_pos = content.find('</main>')
    if target_pos == -1:
        target_pos = content.find('<footer')
    if target_pos == -1:
        print(f"No insertion point found in {fpath}")
        return
    new_content = content[:target_pos] + banner_html + "\n" + content[target_pos:]
    with open(fpath, 'w', encoding='utf-8') as f:
        f.write(new_content)
    print(f"Added banner to {fpath}")

for f in winter_articles:
    insert_banner(f, winter_banner)
for f in cleaning_articles:
    insert_banner(f, cleaning_banner)

kitchen_articles = [
    'articles/compact-electric-kettle-best7.html',
    'articles/compact-coffee-maker-best7.html',
    'articles/compact-toaster-oven-best7.html',
    'articles/compact-hotplate-single-best7.html',
    'articles/compact-blender-smoothie-best7.html',
    'articles/compact-electric-pressure-cooker-best7.html',
    'articles/compact-air-fryer-best7.html',
    'articles/compact-rice-cooker-single-best7.html',
    'articles/multifunction-cooker-compact-best7.html',
]

kitchen_banner = """
    <!-- Rakuten ROOM Collection Banner: Kitchen -->
    <section class="rakuten-room-banner" style="background: linear-gradient(135deg, #fffbeb 0%, #fef3c7 100%); border: 2px solid #fcd34d; border-radius: 16px; padding: 24px; margin: 2.5rem 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; box-shadow: 0 8px 20px rgba(217, 119, 6, 0.08);">
      <div style="flex: 1; min-width: 240px;">
        <span style="display: inline-block; background: #d97706; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 8px;">楽天ROOM 公式厳選コレクション</span>
        <h3 style="font-size: 1.25rem; font-weight: 800; color: #0f172a; margin: 0 0 6px 0;">🍳 キッチン・日用品10選！</h3>
        <p style="font-size: 0.9rem; color: #334155; line-height: 1.6; margin: 0;">電気ケトル・トースター・圧力鍋・ブレンダーなど、毎日の自炊と家事を劇的にラクにする厳選アイテムを楽天ROOMでまとめてチェック。</p>
      </div>
      <div>
        <a href="https://room.rakuten.co.jp/jack555/1800012931534170" target="_blank" rel="noopener noreferrer" style="display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #d97706 0%, #b45309 100%); color: #fff; padding: 12px 24px; border-radius: 9999px; font-weight: 800; font-size: 0.95rem; text-decoration: none; box-shadow: 0 4px 12px rgba(217, 119, 6, 0.25); white-space: normal; max-width: 100%; box-sizing: border-box; text-align: center; justify-content: center;">
          楽天ROOMで見る →
        </a>
      </div>
    </section>
"""

insert_banner('articles/compact-shoe-dryer-best7.html', cleaning_banner)
for f in kitchen_articles:
    insert_banner(f, kitchen_banner)

interesting_articles = [
    'articles/compact-desk-cooler-fan-best7.html',
    'articles/compact-electric-snow-blower-best7.html',
]

interesting_banner = """
    <!-- Rakuten ROOM Collection Banner: Interesting -->
    <section class="rakuten-room-banner" style="background: linear-gradient(135deg, #f5f3ff 0%, #ede9fe 100%); border: 2px solid #c4b5fd; border-radius: 16px; padding: 24px; margin: 2.5rem 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; box-shadow: 0 8px 20px rgba(124, 58, 237, 0.08);">
      <div style="flex: 1; min-width: 240px;">
        <span style="display: inline-block; background: #7c3aed; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 3px 10px; border-radius: 9999px; margin-bottom: 8px;">楽天ROOM 公式厳選コレクション</span>
        <h3 style="font-size: 1.25rem; font-weight: 800; color: #0f172a; margin: 0 0 6px 0;">💡 面白いアイテム10選！</h3>
        <p style="font-size: 0.9rem; color: #334155; line-height: 1.6; margin: 0;">「こんなのあったんだ！」と驚くアイデア家電・ユニーク雑貨を楽天ROOMで厳選紹介中。ぜひチェックしてみてください。</p>
      </div>
      <div>
        <a href="https://room.rakuten.co.jp/jack555/1800012935201131" target="_blank" rel="noopener noreferrer" style="display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #7c3aed 0%, #6d28d9 100%); color: #fff; padding: 12px 24px; border-radius: 9999px; font-weight: 800; font-size: 0.95rem; text-decoration: none; box-shadow: 0 4px 12px rgba(124, 58, 237, 0.25); white-space: normal; max-width: 100%; box-sizing: border-box; text-align: center; justify-content: center;">
          楽天ROOMで見る →
        </a>
      </div>
    </section>
"""

for f in interesting_articles:
    insert_banner(f, interesting_banner)
