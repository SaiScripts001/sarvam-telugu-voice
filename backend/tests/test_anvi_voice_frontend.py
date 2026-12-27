from pathlib import Path
def test_panel_mic_wired_to_anvi_voice():
    s=Path(__file__).parents[2].joinpath('frontend/index.html').read_text()
    for x in ['getUserMedia','MediaRecorder','/anvi/voice','FormData','anvi-replay','anvi-stopvoice','Recording','Uploading','audio_base64','Microphone permission denied']:
        assert x in s
