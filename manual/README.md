# Manual sources

`USER_GUIDE.md` and `USER_GUIDE_zh-TW.md` are the current English and
Traditional Chinese manuals shipped in releases.

The guides cover desktop v0.8 and bundled S2P-FW 1.0.11.

`assets/v0.8.2/` contains the v0.8.2 English-interface screenshots shared by
both guides, `assets/v0.8.4/` the Extensions window and permission prompt
retaken for v0.8.4, and `assets/v0.8.6/` the Advanced Rumble tab in Game and
Audio mode retaken for the v0.8.6 controls.

`build_manual.py` and `assets/raw/` preserve the source for the archived
v0.5.3 DOCX manual. They are not used by the current release package. The
script deliberately writes a filename containing `legacy-v0.5.3` so the
result cannot be mistaken for current documentation.

`rendered/` and `rendered-final/` are local visual-QA outputs and are ignored
by Git.
