# LanShare

[中文](README.md) | **English**

**Send links, text, photos and files between your phone and your computer. Open a web page, scan a QR code, done. Nothing to install.**

👉 **https://cccccbt.github.io/lanshare/**

The page follows your browser's language. Use the 中文 / EN button in the top-right corner to switch.

## Supported devices

| | Browser |
|---|---|
| Computer: Windows / Mac / Linux | Chrome, Edge (recommended); Safari and Firefox also work |
| Phone: iPhone / iPad | Safari |
| Phone: Android | Chrome |

> On a Mac, Chrome or Edge is recommended. Safari doesn't let pages write to the clipboard unless you click a button, so text from the phone needs a click on **Copy**, and **PC clipboard** from the phone can't read Safari's clipboard (clicking **Send clipboard** on the Mac works).

## How to use

1. On your **computer**, open the link above in Chrome, Edge or Safari. A QR code appears on the right.
2. On your **phone**, point the camera at the QR code (on Android you can also use Chrome or Google Lens) and tap the link. A green dot at the top means you're connected.
3. Either side can now type text, paste links, or pick photos and files. The other side receives them right away.

**Phone to phone works too** (iPhone and Android can be mixed): open the site on one phone to show a QR code and scan it with the other. Keep the page open on both phones; switching apps disconnects, and it reconnects when you come back.

You only pair once. Next time, just open the site on both devices and they reconnect automatically.
Add the page to your home screen to open it with one tap: on iPhone, Safari **Share → Add to Home Screen**; on Android, Chrome menu **→ Add to Home screen**.

## Features

- 📱→💻 Text and links from the phone are **copied to the computer's clipboard**; files are **saved to the Downloads folder**
- 💻→📱 **Drag files** onto the page, or take a screenshot and press **Ctrl+V** (**⌘V** on a Mac), to send them to the phone
- 📋 Click **Send clipboard** on the computer, or tap **PC clipboard** on the phone (the computer's page must be in front)
- 🖼 On the phone, tap **Save to Photos / Share** to save received photos and videos to your library
- ⏳ Anything sent while the other side is offline is queued and **delivered automatically when it reconnects**; received files survive a page reload
- 🔗 **Paired devices list** on the computer. Unpairing on either side, removing a device, or creating a new QR code is synced to the other side (right away if it's online, otherwise the next time it connects)
- 🏷 **Name each device** (e.g. “Dorm PC”); the other side sees the new name right away
- 🔢 The **version number** is shown for this device and the other one; you're reminded to reload if the other side is still on an old page
- 🌐 The two devices must be able to **reach each other directly**: the same home Wi-Fi, or the computer on your phone's hotspot, works best (see “Network requirements”)

## How it works and privacy

- The site is just a static page on GitHub Pages. There is no backend.
- The two devices connect **directly over WebRTC**, and everything is encrypted in transit (DTLS). **Nothing is stored on any server.**
- To find each other (signaling), the devices use the free public [PeerJS](https://peerjs.com) server. It only introduces them and never handles what you send.

## Network requirements

The two devices must be able to **reach each other directly**.

- ✅ The same home Wi-Fi; the computer connected to your phone's Personal Hotspot
- ⚠️ Different networks (e.g. phone on cellular, computer at home): sometimes works, depending on both routers
- ❌ School, office, hotel and other public Wi-Fi: usually blocks devices from reaching each other

When a direct connection fails, a relay (TURN) server is needed. The public relays PeerJS used to provide **have been shut down**, and the free relays that need no sign-up don't work anymore either, so you need to **sign up for a free relay service yourself** and enter it under **Relay server** on the page (see the guide below). Without a relay, the page tells you when the devices can't connect instead of spinning forever.

## Relay server setup

Only needed when the devices **can't connect**, e.g. on school, office or public Wi-Fi. Set it up **once on the computer**; the phone doesn't need it. The account details stay in that computer's browser and are never uploaded.

### Recommended: ExpressTURN (free, 1,000 GB per month)

1. Sign up at <https://www.expressturn.com/signup> and log in.
2. In the dashboard, find three things: the **server address**, the **username** (turn_username) and the **password** (turn_password).
3. Open LanShare on the computer and expand **Relay server (optional)** on the right:
   - Server: the address shown in the dashboard, usually `free.expressturn.com:3478` for free accounts
   - Username and password: copy them from the dashboard
4. Click **Save and test**. When you see the green “Relay server is on”, you're done. From then on, when the devices can't connect directly, traffic goes through the relay, still end-to-end encrypted.

The free plan only uses port 3478. If a network blocks that port too, the test fails; try Metered below instead.

### Alternative: Metered Open Relay (free, 20 GB per month)

1. Sign up at <https://dashboard.metered.ca> and choose the free Open Relay.
2. On the TURN Server page, click **Add Credential**, then **Show ICE Servers Array**, and copy the whole block (it starts with `[`).
3. In LanShare's **Relay server** settings, paste the whole block into the **Server** field, leave username and password empty, and click **Save and test**.

The free allowance is only used when traffic actually goes through the relay. On the same home Wi-Fi the devices connect directly and use none of it.
- The pairing link in the QR code acts as the **key**. Don't share it. If you think it leaked, click **New QR code**.

## Notes

- Keep the page open on the computer (a background tab is fine) so the phone can connect.
- Leaving the browser on the phone drops the connection; it reconnects when you come back.
- Large files are held in browser memory, so on a phone keep single files under a few hundred MB.
- Can't connect? Turn off VPNs or proxies. On school or other public networks, connect the computer to your phone's Personal Hotspot.

## Files

| File | Purpose |
|---|---|
| `index.html` | Page and styles |
| `app.js` | Pairing, sending/receiving, offline queue, clipboard, pairing sync |
| `i18n.js` | Chinese and English text |
| `qr.js` | QR code generator (no dependencies) |
| `vendor/peerjs.min.js` | [PeerJS](https://github.com/peers/peerjs) 1.5.5 (MIT) |
| `python/` | Python LAN version (see below) |

To use your own signaling server ([peerjs-server](https://github.com/peers/peerjs-server)), add `?server=host:port` to the URL on both devices. `?lang=en` or `?lang=zh` forces a language.

## Python LAN version

`python/` contains a different version: the computer runs a small Python program (standard library only) and the phone connects to it over the same Wi-Fi.
On Windows, double-click `启动LanShare.bat`; on a Mac, run `python3 lanshare.py` in Terminal. It can do things the web version can't: write incoming text to the computer's clipboard **even in the background**, save files **straight into a folder you choose**, let the phone **read the computer's clipboard at any time (including screenshots and copied files)**, a Windows right-click **Send to → iPhone** menu item, and one-tap sending with **iPhone Shortcuts**.
Its interface and guide ([`python/README.md`](python/README.md)) are in Chinese.
