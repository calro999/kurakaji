import os, glob, re

BASE_DIR = os.getcwd()
html_files = sorted(glob.glob('*.html') + glob.glob('articles/*.html') + glob.glob('articles/cluster/*.html'))

# 1. Update vite.config.js
inputs = []
for f in html_files:
    key = f.replace('.html', '').replace('/', '_').replace('-', '_')
    inputs.append(f"        {key}: resolve(__dirname, '{f}'),")

vite_cfg = f"""import {{ defineConfig }} from 'vite';
import {{ resolve }} from 'path';

export default defineConfig({{
  build: {{
    rollupOptions: {{
      input: {{
{chr(10).join(inputs)}
      }}
    }}
  }}
}});
"""
with open('vite.config.js', 'w', encoding='utf-8') as f:
    f.write(vite_cfg)
print(f"Updated vite.config.js with {len(html_files)} HTML entrypoints.")

# 2. Update public/sitemap.xml
urls_xml = []
for f in html_files:
    url = f"https://kurakaji.vercel.app/{'' if f == 'index.html' else f}"
    prio = "1.0" if f == 'index.html' else ("0.9" if f.startswith('articles/') and 'cluster/' not in f else "0.8")
    urls_xml.append(f"""  <url>
    <loc>{url}</loc>
    <lastmod>2026-12-02</lastmod>
    <changefreq>daily</changefreq>
    <priority>{prio}</priority>
  </url>""")

sitemap = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{chr(10).join(urls_xml)}
</urlset>
"""
with open('public/sitemap.xml', 'w', encoding='utf-8') as f:
    f.write(sitemap)
print(f"Updated public/sitemap.xml with {len(html_files)} URLs (lastmod: 2026-12-02).")
