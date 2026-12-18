# Use NestWeb CRM on any device

The dashboard is one responsive web app: the same address works on Android phones (Pixel, Samsung,
OnePlus…), iPhones, iPads and Android tablets, Windows laptops, Macs and Linux, in any modern browser.

## Supported browsers (tested layouts + compatibility-checked code)

| Platform | Browsers |
|---|---|
| Android 9+ | Chrome 90+, Samsung Internet 15+, Edge, Firefox 90+ |
| iPhone / iPad (iOS / iPadOS 14.5+) | Safari, Chrome, Edge (all use Safari's engine on iOS) |
| Windows 10 / 11 | Chrome, Edge, Firefox |
| macOS 11+ | Safari 14.1+, Chrome, Edge, Firefox |
| Linux / ChromeOS | Chrome, Firefox, Edge |

Layouts adapt automatically:
- **Phones (320–860 px):** bottom tab bar, stacked cards, tables become readable rows, swipeable quick replies.
- **Tablets (768–1100 px):** touch-sized controls, stage picker instead of drag-and-drop on the pipeline.
- **Laptops & desktops:** sidebar, multi-column dashboard, keyboard search (Ctrl+K / Cmd+K).
- Dark and light themes; animations turn off when the device asks for reduced motion.

## Open it on your phone or tablet (same Wi-Fi as your computer)

1. Start the server so other devices can reach it:
   ```
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. Find your computer's local IP address:
   - Windows: run `ipconfig` and look for "IPv4 Address" (e.g. 192.168.1.20)
   - Mac: System Settings → Wi-Fi → Details → IP address (or run `ipconfig getifaddr en0`)
3. On the phone, open `http://192.168.1.20:8000` (use your own address).
4. Windows may ask to allow Python through the firewall: allow it on **Private** networks.

Everything works this way **except the microphone voice test**: browsers only allow the microphone on
`https://` pages (or `http://localhost` on the computer itself). For voice tests on a phone, use the
HTTPS deployment (docs/DEPLOY.md) or a tunnel such as `cloudflared tunnel --url http://localhost:8000`.

## Install it like an app

When served by the Python server (or your HTTPS deployment), the dashboard can be installed with its own icon:

| Device | How |
|---|---|
| Android (Chrome) | Menu ⋮ → **Install app** (or **Add to Home screen**) |
| Samsung Internet | Menu → **Add page to** → **Home screen** |
| iPhone / iPad (Safari) | Share button → **Add to Home Screen** |
| Windows / Mac (Chrome or Edge) | Install icon at the right end of the address bar → **Install** |
| Mac (Safari 17+) | File → **Add to Dock** |

It then opens full-screen without browser bars, with a black status bar matching the app.

## Server on Windows or Mac

- Python 3.11 or 3.12 (64-bit) recommended. On Windows tick "Add python.exe to PATH" when installing.
- `tzdata` is included in requirements.txt so Indian time (Asia/Kolkata) works on Windows.
- Azure Speech SDK supports Windows 10/11 (x64, ARM64), macOS 10.14+ (Intel and Apple Silicon) and Ubuntu/Debian.
  On Windows, install the Microsoft Visual C++ Redistributable if the SDK fails to load.
- The app stores data in a single SQLite file (`nestweb.db`); copy it to back up.

## If something looks wrong

- Hard refresh: Ctrl+F5 (Windows) / Cmd+Shift+R (Mac); on phones close and reopen the tab.
- Telugu/Kannada text shows boxes: the device is missing Indic fonts and couldn't download the web fonts
  (check internet). Android, iOS, Windows 10+ and macOS include suitable fonts.
- Very old browsers (iOS 14.0–14.4, Chrome < 90) mostly work but with tighter spacing and no blur effects.
