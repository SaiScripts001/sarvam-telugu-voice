# Anvaya frontend (main build)

`index.html` is the approved premium Anvaya page (design-locked clean
home, short homepage, Elder Mode full content, 10 languages, heart
cursor) with the floating house-heart companion, guide/tutorial,
personalisation, compose speak/hear, and More-from-home tools
(letter/photo reading, long-story finished words, your own voice).

Serve as static files:

```powershell
python -m http.server 8080
# open http://127.0.0.1:8080
```

Modes: Free Preview with no key (labelled demo help), or Unlock AI
with your own Sarvam key — held only in page memory in direct browser
mode, or in the local backend session when the backend is running
(default `http://127.0.0.1:8000`, override with `?api=`). Remove key
returns to Free Preview immediately. Long-story batch transcription
needs the local backend and says so honestly in direct mode.

Source layout: `features-src/` (features.html/css/js + i18n folders)
is injected into `index.html` by `features-src/inject.py` (idempotent;
re-run after edits). Model names stay in code only — the UI speaks
family language. Sample family son is Sai.
