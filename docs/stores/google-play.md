# Google Play: what is ready, and what only the maintainer can do

Status (22 Dec 2026): prepared, nothing submitted. The upload key exists and the 0.4.22 bundle is signed with it. No account is created, nothing is paid, nothing is uploaded until the maintainer does it himself.

## Ready in this repository

- **Store listing**, in English (`en-US`) and Hebrew (`iw-IL`, Play's code for Hebrew), under `fastlane/metadata/android/<locale>/`:
  - title, short description (≤ 80 characters) and full description (≤ 4,000);
  - icon (512 × 512), feature graphic (1024 × 500), three phone screenshots;
  - release notes for versionCode `10000` (0.1.0).
  - CI checks the lengths.
  - The screenshots (home, a reading of the invented sample page, settings) come from the 0.4.22 UI on the arm64 emulator, in English and in Hebrew. The status bar is cropped off (1080 × 1854).
- **Release build:** CI builds `HeOCR-android-release.aab`, the Android App Bundle Play takes (artifact `heocr-android-release`).
  - CI builds it **unsigned**. A worker signs it with the **upload key** generated on the maintainer's Mac. Permissions: CAMERA only.
  - The bundle for Play has versionCode `42202` and is built from `main` after the phone fixes. It is `HeOCR-android-0.4.22-vc42202-play-upload.aab`, built at `58a733a` and signed on 23 Dec 2026, sha256 `d84ad3cda0743f22a05f644fe9c473d1f39695dffd3b5a6c356487fb16916304`. No bundle with code `42200` or `42201` may be uploaded.
  - The key files are `~/.config/heocr/android-upload.jks` (alias `heocr-upload`, RSA 4096, valid 10,000 days, PKCS12) and `~/.config/heocr/android-upload.pass` (store and key password, the same). Both are mode 600 and are never printed or committed. Their SHA-256 certificate fingerprint, which Play shows after the first upload, is `68:C7:C7:79:22:9C:96:19:5D:C0:BD:AE:08:5C:3F:A4:67:47:89:59:58:C8:32:63:3B:2B:3C:44:72:3D:83:35`.
  - Back the two files up outside this Mac before the first upload. With Play App Signing a lost upload key can be replaced through Play support, but it costs days.
  - Optional: setting the four repository secrets (below) lets CI sign future bundles. Until then a worker signs the CI artifact locally with `jarsigner`, as for 0.4.22.
- **Privacy policy:** https://heocr.github.io/privacy.html (heocr.github.io). HeOCR collects no data, and the app has no internet permission.

## Answers for Play Console's forms

Every answer below is a statement about the build in this repository. Re-check them if a permission or a network feature is ever added.

| Form | Answer |
|---|---|
| App or game / free or paid | App. Free. No in-app purchases |
| Category and tags | Productivity (or Tools) |
| Ads | "No, my app does not contain ads" |
| App access | All functionality is available without login or special access |
| Content rating (IARC) | Category **Utility, productivity, communication or other**. No violence, blood, sexual content, profanity, controlled substances or gambling. No user-generated content shared with others, no user-to-user interaction, no location sharing, no purchases, no web browsing. Expected: Everyone / PEGI 3 |
| Target audience and content | 18 and over (not designed for children; a child age group would add the Families policy). Not appealing to children |
| Data safety: collect or share any user data types? | **No.** The app has no INTERNET permission; documents and photos are read on the device and never transmitted. The Data safety form then shows "No data collected" |
| Data safety: security practices | Encryption in transit: not applicable. Deletion request: not applicable (nothing is collected) |
| Advertising ID | "No, my app does not use advertising ID" |
| Permissions | CAMERA only, used when the user taps "Take a photo". The photo stays on the device |
| Sensitive permissions / foreground services / photo-video access | None used. Files are opened through the system file picker and the share sheet |
| News app, government app, financial features, health, COVID-19 | No to all |
| Privacy policy URL | https://heocr.github.io/privacy.html |
| Contact details | A public email address the maintainer chooses (Play shows it on the listing), and the website https://github.com/HeOCR/heocr-desktop |
| Store listing | Texts, icon, feature graphic and phone screenshots in `fastlane/metadata/android/{en-US,iw-IL}/`. Default language: Hebrew (`iw-IL`), with English as a translation |

## Closed-testing plan (12 testers, 14 days)

Personal accounts created after 13 November 2023 must run a closed test before they can apply for production: **at least 12 testers opted in, continuously for 14 days**.

1. **Recruit before the upload.** Aim for 18 to 20 people with a Google account, so that drop-outs do not break the 12. The HeOCR volunteers and the maintainer's contacts are the natural group. Collect their Gmail addresses (or Google Group) in a list.
2. **Tester list.** In Console, Testing → Closed testing → create the track (name it `volunteers`) → Testers → create an email list from those addresses, or enter a Google Group.
3. **Countries.** Israel first; add the rest later.
4. **Release.** Upload the signed `42202` bundle (above) to the track. Release name `0.4.22`. Paste the release notes from `fastlane/metadata/android/*/changelogs/42202.txt`. Review and roll out.
5. **Opt-in.** Console shows an opt-in link. Each tester opens it, taps "Become a tester", then installs from the Play link. They must stay opted in for the whole 14 days.
6. **Ask for use, not just opt-in.** Ask each tester to open the app at least twice in the 14 days and to report problems by email. Google's production application asks about the testing and the feedback.
7. **Day 14 or later.** Console's Dashboard shows the production-access application. Fill it in with: how testers were recruited, that the app was exercised on printed pages, photos and handwritten pages, the problems reported and what was fixed. A draft is kept in this file's history, not here, because it depends on the real feedback.
8. **Updates during the test.** Every new upload needs a higher versionCode. Updating the test build does not restart the 14 days.

## What only the maintainer can do (identity, payment, agreements, keys)

1. **Create the Play Console developer account.** It is a personal account: HeOCR is not a legal entity, so an organisation account and its D-U-N-S number are out.
   - Pay the one-time **US$25** fee.
   - Complete **identity verification** with a government ID.
   - Accept the Developer Distribution Agreement.
2. **Back up the upload key.** A worker generated it (see above). Copy `android-upload.jks` and `android-upload.pass` from `~/.config/heocr/` to a safe place outside this Mac.
3. **Create the app** in Play Console (package `io.github.heocr.heocr_mobile`) and opt in to **Play App Signing**. Google keeps the app signing key, and the upload key only proves an upload came from HeOCR.
4. **Closed test:** personal accounts created after 13 November 2023 must run one before production.
   - It needs **at least 12 testers opted in for 14 days in a row**, so recruit them first. The HeOCR volunteers are the natural group.
   - Upload the signed AAB to the closed-testing track (a worker has filled in everything but the sign-in and the buttons) and share the opt-in link.
5. **Apply for production** after the 14 days, and answer Google's questions about the test.
6. Paste the listing texts and images from `fastlane/metadata/android/`, and fill the forms with the answers above. The agents can prepare a fastlane `supply` run instead, once a Play API service account exists. That account is also the maintainer's to create.

## Versions

- `versionCode` comes from the version in `pyproject.toml`: 0.1.0 → `10000`, 0.1.1 → `10100`.
- Every upload to Play needs a higher one, so each release bumps the version.
