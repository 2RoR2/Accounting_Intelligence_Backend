# Fonts for the synthetic document styles (DATA-03)

The styles in `ai/synthetic/world/styles/` draw with these fonts only, so a page looks the same on every machine
and never falls back to a system font that may lack a glyph. Every font is under the SIL Open Font License 1.1;
each folder holds the licence text exactly as the source ships it (`OFL.txt`). They are used only to draw
synthetic documents; the backend does not load them and gains no dependency from them.

| Folder | File | Used for | Source | Changed? |
|---|---|---|---|---|
| `noto-sans-sc/` | `NotoSansSC-Regular.ttf`, `NotoSansSC-Bold.ttf` | printed invoices in English, Malay and Chinese | `ofl/notosanssc/NotoSansSC[wght].ttf` | yes: static 400 and 700 instances, cut down to 632 characters by `build_subset.py` |
| `kalam/` | `Kalam-Regular.ttf` | handwritten cash bills | `ofl/kalam/Kalam-Regular.ttf` | no |
| `patrick-hand/` | `PatrickHand-Regular.ttf` | handwritten cash bills | `ofl/patrickhand/PatrickHand-Regular.ttf` | no |
| `share-tech-mono/` | `ShareTechMono-Regular.ttf` | thermal till receipts | `ofl/sharetechmono/ShareTechMono-Regular.ttf` | no |

Sources are the [google/fonts](https://github.com/google/fonts) repository, downloaded on 18 December 2026 from
`https://github.com/google/fonts/raw/main/<source path>`. SHA-256 of the files as downloaded:

| Source file | SHA-256 |
|---|---|
| `NotoSansSC[wght].ttf` | `a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da` |
| `Kalam-Regular.ttf` | `57cecb63d4608019371954274ae1d8c397764debd5b19d4a33c1efa4dc923c0b` |
| `PatrickHand-Regular.ttf` | `0f173b3e6cb6d1af25babf7f0057c5ac4ee11f9992b0469bb817e967ef4ad0fc` |
| `ShareTechMono-Regular.ttf` | `9ceab1f87414829af259c0f537573ae03ef7dd3147c0b27a36a1a0beb6732677` |

## Reserved font names

The OFL lets anyone change a font and share the result under the same licence, but a changed font may not use
a Reserved Font Name. Noto Sans SC reserves "Source", which "Noto Sans SC" does not use, so the cut-down copy
keeps its name. Share Tech Mono reserves "Share", so it is kept unchanged. Kalam and Patrick Hand reserve no
name and are unchanged too.

## Adding Chinese text

The cut-down Noto Sans SC holds only the Chinese characters that appear in the Python files under
`ai/synthetic/world/`. After adding Chinese text there, rebuild it (fontTools is needed only for this step and
is not a project dependency):

```powershell
.venv\Scripts\python -m pip install --target $env:TEMP\ft fonttools
$env:PYTHONPATH = "$env:TEMP\ft"; .venv\Scripts\python ai\synthetic\fonts\build_subset.py <path to NotoSansSC[wght].ttf>
```

`tests/unit/ai/test_world_styles.py` fails while any character a style prints has no glyph in the font it is
drawn with.
