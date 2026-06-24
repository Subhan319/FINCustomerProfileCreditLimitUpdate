autologin_idcs.py

Purpose
- Automates sign-in to Oracle IDCS sign-in page (handles single-step and two-step username->Next->password flows).

Requirements
- Python 3.8+
- Chrome browser installed
- Chromedriver matching Chrome placed on PATH or set via `CHROMEDRIVER_PATH` environment variable
- Install Python dependencies:

```bash
pip install -r requirements.txt
```

Usage
- Using environment variables:

```powershell
$env:IDCS_USER = "erpadmin"
$env:IDCS_PASS = "AdP#2o1DeBs2"
$env:CHROMEDRIVER_PATH = "C:\path\to\chromedriver.exe"  # optional
$env:IDCS_CLOSE_ON_COMPLETE = "0"  # set to "1" to auto-close browser after verification
python autologin_idcs.py
```

- Using CLI args (overrides env vars):

```powershell
python autologin_idcs.py --user erpadmin --pass AdP#2o1DeBs2
```

Behavior
- Saves initial page artifacts to `autologin_page.png` and `autologin_page.html`.
- If login is not verified, saves `autologin_post_debug.png` and `autologin_post_debug.html`.
- Optional auto-close: set `IDCS_CLOSE_ON_COMPLETE=1` to quit Chrome after verification.

Notes
- Script prefers a local chromedriver to avoid network downloads. If `webdriver-manager` fails due to SSL restrictions, set `CHROMEDRIVER_PATH` or put chromedriver on PATH.
- Be cautious storing plaintext credentials. Prefer secure storage in real deployments.
