# TDS Expert data

Daily changes for the TDS Expert phone app, published by the TDS Expert sync every weekday.

- `manifest.json` lists the published files and holds the latest sync report, **locked**.
- `changes/` holds one file per sync run that changed data sheets, **locked**. Files are only added, never changed.
- Everything is sealed to the app's key and can only be opened with the app password. This repository contains no
  readable data.
- `tools/seal-overlay.mjs` is the sealer the sync uses (one file, needs only Node.js), with the app's public key in
  `tools/public-key.txt`. The public key can lock data but cannot open it.

The app checks this repository when it opens and every hour while it is open (computers since 17 Dec 2026; phones from
their next build, before that at most every 3 hours). Do not edit the files by hand.

Installing the app: **https://tds-expert-app.com/** (the page is in `docs/`). Android phones download
`TDS-Expert.apk` from the latest [release](https://github.com/loukis13/tds-expert-data/releases/latest); the release is
made by `.github/workflows/android-apk.yml` from the Expo build named in `release/android.json`. iPhones use the
TestFlight invitation on that page until the App Store version is out (then set `APP_STORE` in `docs/index.html`).

TDS Expert on a computer: **https://tds-expert-app.com/app/** (`docs/app/`). The app's own screens
full screen, with the same locked data and password box. `tools/web-shim.js` stands in for the app's native side: the
password is asked once per computer, the data updates of this repository are downloaded and kept in the browser, and
Copilot and Claude open in a window next to the app with the question copied (Ctrl+V, Enter). The copy is made before
that window opens (a browser refuses it once the focus has moved, which is why nothing was pasted before 2 Dec 2026);
Claude gets the question typed in through its link (`claude.ai/new?q=`) and only the data is pasted; a panel at the
bottom left says what to do and can copy again. The browser can install
it as an app (`manifest.webmanifest`, `sw.js`), which then also opens without a connection.

Phone preview on a computer: **https://tds-expert-app.com/preview/** (`docs/preview/`): the same screens
in an iPhone or Android frame (`tools/preview-shim.js`; the key is kept only for the browser tab).

After new screens are built in tds-expert-app ("Update packages and screens"), rebuild both with
`python tools/build-preview.py ../tds-expert-app/src/generated/webapp.ts <app version>` and commit `docs/app/index.html`
and `docs/preview/app.html`.

Plant certificates: since 17 Dec 2026 the daily sync checks the plants' CERTIFICATES folders on SharePoint every
weekday and, when a certificate changed, puts the whole list into its run (`"certs"` in the run file); `tools/seal-overlay.mjs`
seals it into the same `changes/` file as the data sheets (a list that fails its checks is left out, with the reason,
and the data sheets still go out). App settings (who gets problem reports and Ask Quality emails): `python
tools/publish-certs.py ../tds-expert-app/source/data/certs.json --config-only`, then push; phones and computers pick
it up with their next data check. The certificates of that file are older than the daily list, so publishing them
needs `--force`. `tools/tdsseal.py` is the same lock in plain Python (`python tools/tdsseal.py --selftest` checks it
against the published test vectors).

Photos and drawings for the app's **Focus on > Photos & drawings** view: `img/` holds one locked file per data sheet
with the product photo(s) and drawing(s) cut from its English TDS PDF exactly as printed (rendered at 216 dpi, cropped to
the box they sit in; nothing redrawn). File names are fingerprints, not record ids. The list of files travels locked in
a `changes/` file (`pics`), so devices download a data sheet's pictures only when it is shown in that view, and keep
them. To make them again (for example after many TDS changed): download the English PDFs (named `<SharePoint item
id>.pdf`), then `python tools/make-drawings.py <pdf folder> ../tds-expert-app/source/data/records.json <out folder>`
(needs `pip install pymupdf pillow`), check the pictures, and `python tools/publish-drawings.py <out folder>`;
unchanged pictures keep their fingerprint (`tools/pics-published.json`). The daily sync does not cut pictures: when a
TDS gets a new version, the app shows its pictures with a note that they come from the older version.

Corrected data sheets outside the daily sync (for example the 1 Dec 2026 fixes from the TDS handover brief, kept in
`tds-expert-app/source/data/fixes-2026-12-01.json`): `python tools/publish-records.py <file>` seals them into a new
`changes/` file the same way; a later sync of the same data sheet replaces it again.

- [Privacy policy](PRIVACY.md)
- [Support](SUPPORT.md)
