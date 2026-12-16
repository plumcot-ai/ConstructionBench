# PlumcotAI brand assets

Copied on 2026-11-19 from PlumcotAI's design system. Do not edit; re-copy. `page.py` inlines them into the HTML pages.

| File | Notes |
|---|---|
| `tokens.css` | Unchanged. `page.py` drops its `@font-face` rules (fonts are embedded as base64) and applies the Night tokens under `prefers-color-scheme: dark`. |
| `fonts/Newsreader-Variable.woff2`, `fonts/FragmentMono-Regular.woff2` | Newsreader and Fragment Mono, SIL Open Font License 1.1 (per the source folder's README). The OFL permits bundling and embedding. Licence texts: `fonts/OFL-Newsreader.txt`, `fonts/OFL-FragmentMono.txt` (from google/fonts, 2026-11-19). Each generated page carries a short OFL notice in an HTML comment. |
| `logos/plumcot-mark.svg` | The PlumcotAI mark (Day). `page.py` removes its size and namespace attributes and colours it with the theme's ink and signal. |
