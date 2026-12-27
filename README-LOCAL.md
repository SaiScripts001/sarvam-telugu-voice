# Anvaya — main build, local run + retest (26 Dec 2026)

Bro, idi MAIN build. Demo lo proven ayina anni ikkadiki port chesam:
floating companion avatar, guide + tutorial, personalisation,
navigation, reminders, compose speak/hear 10 languages, companion
voice reply, Unlock AI (header / hero / companion), Remove key →
Free Preview, letters/photos reading, long-story finished words,
your own voice. **Push cheyyaledu, X post cheyyaledu, public link ledu.**
Live Sarvam nee key tho nee laptop lone test avvali — key chat lo
eppudu pampaku.

## Run cheyyi (Windows)

Option A — frontend matrame (Free Preview / direct key):

```powershell
cd anvaya\build-day2\frontend
python -m http.server 8080
# browser: http://127.0.0.1:8080
```

Option B — backend tho (session key, long-story batch, storybook):

```powershell
cd anvaya\build-day2\backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
python -m uvicorn app.main:app --app-dir backend --port 8000
```

Inko terminal lo frontend serve cheyyi (Option A laga).

## Modes

- **Free Preview**: key ledu. Sample family (son = Sai), simulated
  help clear ga label tho. Backend unte free live moments limit undi.
- **Unlock AI**: header / hero / companion lo button → nee Sarvam key
  paste cheyyi → Connect & Verify.
  - Hosted page / backend lekapothe: key page memory lone untundi,
    HTTPS tho direct Sarvam ki velthundi. Browser storage lo eppudu ledu.
  - Local backend unte: key backend session memory lone (2 hours).
- **Remove key**: ventane Free Preview ki vastundi, refresh avasaram ledu.
- Developer server key kavali ante: ee folder lo `.env.example` ni
  `.env` ga copy chesi `SARVAM_API_KEY=` nee key pettu. Commit cheyyaku.

## Retest steps (order lo)

1. Page open cheyyi. Homepage short ga, original design, heart cursor
   lag lekunda. Kinda cute house-heart Anvaya avatar kanipinchali —
   blink, cursor vaipu choostundi, wave chestundi. Breathing/tilt ledu.
2. Avatar tap cheyyi — intro + tutorial. Prathi step lo avatar cheyyi
   highlight ayina chota vaipu point cheyyali. Skip cheste cheyyi rest.
3. **Unlock AI** (header) tap chesi tappu key pettu — polished error
   ravali, raw JSON raakudadu. Tarvatha nee correct key connect cheyyi.
4. Companion ki "I miss my grandfather" pampu — live reply + voice
   autoplay, Hear / Stop voice / Voice on-off buttons pani cheyyali.
5. Compose: Speak (permission tick tho) → nee matalu box loki ravali.
   Hear → recipient language lo voice. Urdu ayithe browser voice label.
6. Record buttons anni: record chesaka words field loki ravali (live).
   Hear/Listen/Play anni live voice (Urdu browser fallback label tho).
7. Avatar panel lo **More from home**: letter/photo read, long story
   finished words, your own voice create → preview → delete.
   Consent tick lekunda emi start avvakudadu.
8. **Elder Mode**: motham content peddaga, animations zero, avatar
   still, native cursor. Telugu, tarvatha Urdu (RTL) marchi choodu.
9. **Remove key** — Free Preview label ventane ravali, live calls aagali.

Edaina step fail ayithe: step number + screen meeda exact words cheppu
bro, screenshot unte inka easy.

## Tests ikkada run chesina vi

```powershell
cd anvaya\build-day2
python -m pytest backend\tests -q
```

Frontend headless/jsdom mocked-live + invalid-key + no-key + remove +
Elder/Telugu/Urdu checks run chesam (details audit doc lo).
Ivi code evidence matrame — nee laptop lo mic, voices, avatar feel,
live Sarvam nuvvu chusthene telustundi.

## Inka tarvatha (ippudu cheyyaledu)

- GitHub push + X post ki public frontend link (nuvvu cheppinappude)
- Guided family calls (Voice Agents setup kavali — upcoming label matrame)
- Live Sarvam full test nee key tho (paiga steps)
