# TDS Expert data

Daily changes for the TDS Expert phone app, published by the TDS Expert sync every weekday.

- `manifest.json` lists the published files and holds the latest sync report, **locked**.
- `changes/` holds one file per sync run that changed data sheets, **locked**. Files are only added, never changed.
- Everything is sealed to the app's key and can only be opened with the app password. This repository contains no
  readable data.
- `tools/seal-overlay.mjs` is the sealer the sync uses (one file, needs only Node.js), with the app's public key in
  `tools/public-key.txt`. The public key can lock data but cannot open it.

The app checks this repository when it opens (at most every 3 hours). Do not edit the files by hand.

Installing the app: **https://loukis13.github.io/tds-expert-data/** (the page is in `docs/`). Android phones download
`TDS-Expert.apk` from the latest [release](https://github.com/loukis13/tds-expert-data/releases/latest); the release is
made by `.github/workflows/android-apk.yml` from the Expo build named in `release/android.json`. iPhones use the
TestFlight invitation on that page until the App Store version is out (then set `APP_STORE` in `docs/index.html`).

TDS Expert on a computer: **https://loukis13.github.io/tds-expert-data/app/** (`docs/app/`). The app's own screens
full screen, with the same locked data and password box. `tools/web-shim.js` stands in for the app's native side: the
password is asked once per computer, the data updates of this repository are downloaded and kept in the browser, and
Copilot and Claude open in a window next to the app with the question copied (Ctrl+V, Enter). The browser can install
it as an app (`manifest.webmanifest`, `sw.js`), which then also opens without a connection.

Phone preview on a computer: **https://loukis13.github.io/tds-expert-data/preview/** (`docs/preview/`): the same screens
in an iPhone or Android frame (`tools/preview-shim.js`; the key is kept only for the browser tab).

After new screens are built in tds-expert-app ("Update packages and screens"), rebuild both with
`python tools/build-preview.py ../tds-expert-app/src/generated/webapp.ts <app version>` and commit `docs/app/index.html`
and `docs/preview/app.html`.

Plant certificates and app settings (who gets problem reports): `python tools/publish-certs.py
../tds-expert-app/source/data/certs.json` seals them like the data sheets into a new `changes/` file and adds it to
`manifest.json`; phones and computers pick it up with their next data check. Run it again when a certificate is renewed
or the report address changes, then push. `tools/tdsseal.py` is the same lock in plain Python
(`python tools/tdsseal.py --selftest` checks it against the published test vectors).

Corrected data sheets outside the daily sync (for example the 1 Dec 2026 fixes from the TDS handover brief, kept in
`tds-expert-app/source/data/fixes-2026-12-01.json`): `python tools/publish-records.py <file>` seals them into a new
`changes/` file the same way; a later sync of the same data sheet replaces it again.

- [Privacy policy](PRIVACY.md)
- [Support](SUPPORT.md)
