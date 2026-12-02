import subprocess, re, os

# Get all articles modified today (since ec375c5~2)
out = subprocess.check_output(['git', 'diff', '--name-only', '8768778..HEAD', '--', 'articles/'], text=True)
modified_files = sorted(set(line.strip() for line in out.splitlines() if line.strip().endswith('.html')))

print(f"Modified articles today: {len(modified_files)}")
updated_visible = 0
updated_jsonld = 0

for f in modified_files:
    if not os.path.exists(f):
        continue
    with open(f, 'r', encoding='utf-8') as fp:
        content = fp.read()
    orig = content
    
    # Update visible dates like 最終更新日: 2026.11.12 or 更新日: 2026.11.12
    content_new = re.sub(r'(最終更新日[:：]\s*)2026\.\d{2}\.\d{2}', r'\g<1>2026.12.02', content)
    content_new = re.sub(r'(更新日[:：]\s*)2026\.\d{2}\.\d{2}', r'\g<1>2026.12.02', content_new)
    if content_new != content:
        updated_visible += 1
        content = content_new
        
    # Update JSON-LD dateModified
    content_new = re.sub(r'("dateModified"\s*:\s*")2026-\d{2}-\d{2}T[^"]+(")', r'\g<1>2026-12-02T19:30:00+09:00\g<2>', content)
    if content_new != content:
        updated_jsonld += 1
        content = content_new
        
    if content != orig:
        with open(f, 'w', encoding='utf-8') as fp:
            fp.write(content)

print(f"Updated visible dates in {updated_visible} files, JSON-LD dateModified in {updated_jsonld} files.")
