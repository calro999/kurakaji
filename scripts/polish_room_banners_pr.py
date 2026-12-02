import glob, re, os

# Update PR badge and natural copy in index.html and articles/*.html
files = ['index.html'] + sorted(glob.glob('articles/*.html'))

replacements = [
    (
        '<span style="display: inline-block; background: #e11d48; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">楽天ROOM 公式厳選コレクション</span>',
        '<span style="display: inline-block; background: #e11d48; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">PR・楽天ROOM 公式厳選コレクション</span>'
    ),
    (
        '<span style="display: inline-block; background: #0d9488; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">楽天ROOM 公式厳選コレクション</span>',
        '<span style="display: inline-block; background: #0d9488; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">PR・楽天ROOM 公式厳選コレクション</span>'
    ),
    (
        '<span style="display: inline-block; background: #d97706; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">楽天ROOM 公式厳選コレクション</span>',
        '<span style="display: inline-block; background: #d97706; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">PR・楽天ROOM 公式厳選コレクション</span>'
    ),
    (
        '<span style="display: inline-block; background: #7c3aed; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">楽天ROOM 公式厳選コレクション</span>',
        '<span style="display: inline-block; background: #7c3aed; color: #fff; font-size: 0.75rem; font-weight: 800; padding: 4px 12px; border-radius: 9999px; margin-bottom: 0.75rem;">PR・楽天ROOM 公式厳選コレクション</span>'
    ),
    # Article banners (3px 10px padding)
    (
        '楽天ROOM 公式厳選コレクション</span>',
        'PR・楽天ROOM 公式厳選コレクション</span>'
    ),
    # Natural wording
    (
        '楽天ROOMで見る →',
        '編集部が楽天ROOMで集めたコレクションを見る（PR） →'
    ),
    (
        'rel="noopener noreferrer"',
        'rel="noopener noreferrer sponsored"'
    )
]

count = 0
for f in files:
    if not os.path.exists(f):
        continue
    with open(f, 'r', encoding='utf-8') as fp:
        content = fp.read()
    orig = content
    if 'room.rakuten.co.jp' in content:
        for old, new in replacements:
            content = content.replace(old, new)
        if content != orig:
            with open(f, 'w', encoding='utf-8') as fp:
                fp.write(content)
            count += 1

print(f"Updated PR & natural copy in {count} files.")
