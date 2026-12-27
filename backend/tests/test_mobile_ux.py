from pathlib import Path
HTML = (Path(__file__).parents[2] / "frontend" / "index.html").read_text(errors="ignore")
def test_mobile_fix_present():
    for marker in ["MOBILE-UX-FIX","mobileMoreBtn","notif-badge","visualViewport",
                   "grid-template-columns:minmax(0,1fr)!important",".anvi-fab{position:fixed!important"]:
        assert marker in HTML
def test_notif_bubble_longpress_drag():
    for marker in ["setupNotifDrag","anvaya-notif-bubble-top","--notif-top",
                   "pointerdown","pointermove","setPointerCapture","touch-action:none",
                   "Long-press and drag","suppressUntil","navigator.vibrate"]:
        assert marker in HTML
    # drag clamp keeps bubble clear of bottom nav + Anvi zone
    assert "vh-238" in HTML
def test_more_menu_covers_features():
    for label in ["Time Machine","Family Threads","Notifications","Personalisation","Privacy","API key"]:
        assert label in HTML
