# Changelog

All notable changes to vinyl-check are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.8.0] – unreleased

### Added

- **Vinyl-Mind with signatures that a quantum computer cannot forge.** The station signs what it sends, and checks what
  it receives, with ML-DSA-87 (FIPS 204) when the server offers it. A connected station changes over by itself: it
  makes a new key, the server takes it in place of the old one, and nothing is sent or judged again. Before, it checks
  that the server's old key vouches for its new one, and that the longer signature gets through to the server. There
  is no way back to the old signatures. Servers without ML-DSA-87 work as before.
  The desktop apps contain what this needs. On Linux it takes OpenSSL 3.5 (Debian 13 and the Raspberry Pi OS based on
  it have it; Debian 12 does not) or the Python package `cryptography` 48. Without either, the station stays with its
  old signatures, and the settings say so.
- *Settings → Vinyl-Mind* shows each of the server's keys with its algorithm.

### Changed

- On macOS and Windows vinyl-check needs the Python package `cryptography` 48 or later (Linux: still 41).
- **Going back to an earlier version** after the station changed over: that version reports *station key missing* and
  has to be connected again. Version 1.8 finds the key again.

### Fixed

- A server key's fingerprint no longer runs over the edge of the screen on a phone.

## [1.7.1] – 2026-12-28

### Fixed

- **The tabs fit on a phone.** The row with *Overview*, *Record check* and the other tabs was wider than the screen on
  phones and in narrow windows, most of all in German, and the whole page moved sideways. All five now stand in one
  line, with the icon above the name, on screens from 360 px wide. A long record title without spaces no longer widens
  the page either.

## [1.7.0] – 2026-12-28

### Added

- **Limits for clicks in quiet passages, separately for 7-inch and 12-inch records.** *Settings → Grading* shows and
  changes the five upper limits (NM to G) for each size. Saving grades every stored analysis again at once, without
  its audio. In the configuration file: `[grading] clicks_quiet_per_min` and `clicks_quiet_per_min_7in`; in the API:
  `GET`, `PUT` and `DELETE /api/grading/quiet-limits`.
- **Record size.** Each record is a 7-inch or a 12-inch (which stands for everything larger). The size comes from the
  Discogs format and can be chosen on the record page.

### Changed

- **Milder default limits for clicks in quiet passages:** 50, 100, 150, 250 and 500 per minute (NM to G) instead of
  3, 10, 30, 80 and 200. Occasional clicks between the tracks are normal even on a new record. This figure is
  information only: the grade of a side still comes from the music and stays the same, unless the configuration
  counts quiet passages (`[grading] secondary` or `graded`). Stored analyses are graded again at the first start.

### Fixed

- **The explanation next to a grade was wrong.** It said that the overall grade is the worst single grade, and that
  pauses cost up to one step. By default neither is true: the grade is the weighted mean of clicks and pops in the
  music, and quiet passages, crackle and noise never lower it. The pop-ups now say what the configuration in use
  really does; the column explanations and the note in the PDF report are corrected as well.
- **A changed clipping limit survives a recount.** *No grade from … samples* (Settings → Clipping) was used for a new
  analysis, but a verdict on a click, a what-if calculation, the grade against a master or the grading at a start
  used the default of 500.

## [1.6.1] – 2026-11-09

### Added

- **The turntable check names a doubled or missing RIAA equalization.** Bass and treble that together follow the
  RIAA curve (100 Hz +13 dB, 10 kHz −14 dB against 1 kHz, each within 3 dB) mean the signal is equalized twice,
  their mirror image that it is not equalized at all (a cartridge on a line input, the equalization switched off
  in a digital phono stage). The run says so at the top and in the advice of both findings, instead of pointing at
  the stylus or the load. Equalized twice, the treble bands are often too quiet to be found: the bass alone, within
  2 dB of the curve, is then enough.

### Changed

- **The web API's code is split up, with no change in behaviour.** The one function that held every route and
  helper (`web.create_app`, 2,700 lines) is now a `Station` class with what the areas share (`station.py`) and one
  module per area in `vinylcheck/api/`: records, recordings, recorder, masters and reports, turntables, the Discogs
  account, system. Routes, their order where it matters, and every function body are the same.
- **Tests in a browser.** `tests/test_browser.py` drives the interface in a real browser (Playwright) against a
  running station, in a CI job of its own: see CONTRIBUTING.

### Fixed

- **A scratch is no longer reported as a skip.** A scratch across the grooves clicks once per revolution, at
  exactly the period of a skip back, and the skip detector's phase measure ignores how loud something is: the
  clicks alone matched, and scratched records were reported as skipping, which costs the side its grade (*F*). The
  echo of the neighbouring groove in a quiet passage did the same. A hit now also has to be the same waveform at
  the same level (see [Groove skips](docs/measurement.md#groove-skips)): a groove played again agrees in every
  window, a scratch in none. Hits that are no repetition are not listed any more, so the list of weak matches
  shrinks to music that really repeats. Checked against 38 reported skips back that had been listened to: the two
  real ones stay, the 36 others go.
- **The ASIO notice has the wording the license agreement prescribes** (*ASIO is a trademark of Steinberg Media
  Technologies GmbH, registered in Europe and other countries*): on the license page, in the third-party notices
  of the Windows installer, under the ASIO switch of the audio settings and in every document that mentions ASIO.
  The notice is not translated.
- **Two changes of the same stored analysis can no longer overwrite each other.** A verdict, the regrade, the
  learned model, the skip check and a fresh analysis each read the stored analysis, changed it and wrote it back on
  their own; when two of them met, the later one wrote what it had read before the earlier one (a verdict given
  while the side was analysed again could put the old analysis back). They now go through one place that holds
  the analysis from reading to writing and writes it in one statement.
- **`deploy.sh` no longer puts code into service that failed its tests.** The result of the test run on the Pi
  was not looked at (only that of the command that shortened its output), so a run that failed went on to the
  restart. Now a failed run stops the deploy before anything is staged; the code is tested in
  `/opt/vinyl-check.new` and becomes `/opt/vinyl-check.staged` only after it passed, so an interrupted deploy
  leaves nothing a later restart could pick up. File modes of the working copy no longer reach the Pi (a file
  readable only by its owner stopped the service, which runs as another user), nor do macOS's extended attributes.
  The unit keeps the code it replaces as `/opt/vinyl-check.prev`, and when the service starts again and again
  after the restart instead of answering, the script puts it back (a start that is only slow is left alone).
- **Stored analyses are corrected at the next start.** The excerpts around the hits of earlier analyses are read
  from the audio and judged again, once; sides that lost their grade to a scratch are graded anew. Analyses whose
  audio has been deleted keep their hits.

## [1.6.0] – 2026-11-05

### Added

- **Sequenced music by genre.** Until a record has its own choice, the repeat rule follows its Discogs genres and
  styles: Hip Hop and the beat-based styles of Electronic (Techno, House, Electro, Synth-pop, EBM, Trance, Drum n
  Bass …) on, Classical off, everything else automatic as before. Genres and styles are kept on the record
  (taken from the collection when the record is added, after each sync, or from the release once); the record
  page names them next to the switch, which now reads *Sequenced music (electronic music)*. The analysis itself
  now counts with the record's rule too, not only the recount after it.
- **Writing the condition checks Discogs first.** Before the measured grade is written, the copies of the release
  are asked from Discogs as they are now: the question shows the condition Discogs holds at that moment (not the
  synced collection, which can be minutes old), the write goes to the copy's current folder, and a record removed
  on Discogs is reported instead of written. With the same release in the collection more than once, the page
  asks which copy gets the grade and remembers it per copy of yours (`instance_id` on
  `POST /api/records/{id}/condition`; `GET /api/records/{id}/collection?live=true` lists the copies). A sync that
  was running while a condition was written keeps the written value. The condition shown in the record list
  follows Discogs after every sync.
- **Wow and flutter apart.** Besides the weighted 2σ value (IEC 60386, AES6), the 3150 Hz band now reports the
  unweighted 2σ and the weighted wow (0.5–6 Hz) and flutter (6–100 Hz) separately, so the figures compare with
  other meters; the result names the weighting and the bands.
- **Stylus profile** in the turntable profile (spherical, elliptical, line contact): how much of the groove wall the
  stylus touches decides how it reads wear and dirt, which puts grades of different turntables in context. It stays
  on the station.
- **Fetch again from Discogs** on the record page (`POST /api/records/{id}/discogs-refresh`): tracks, side lengths,
  genres and cover are taken anew, for an entry corrected on Discogs since; sides whose tracks changed are analysed
  again.

### Changed

- **Editing a recording in the page.** A double-click on the side, copy or condition cell opens a box with all
  three and *Save*/*Cancel*, instead of the browser's question followed by an editor inside the cell. The system's
  double-click speed counts as well, so a slow double-click no longer does nothing.
- **The desktop app opens its window at once** with *vinyl-check is starting …* and starts the engine meanwhile. A
  start that fails shows the error and where the log is (with a button that opens it) instead of an icon that
  bounces and nothing else; a start that takes longer than 45 seconds points to the log as well.
- **Questions in the page.** Every confirmation (deleting, moving the storage, connecting, …) is asked in a box of
  the interface instead of the browser's own dialog; for deleting, the focus is on *Cancel*.

### Fixed

- **A deleted recording's analysis could land on the next recording.** SQLite hands out a deleted highest id again:
  deleting a recording while it was analysed and starting a new one gave the new one the same number, and the
  finished analysis of the deleted one was stored on it (a grade for a side still being recorded). Records,
  recordings and comparisons now never get a number twice, and an analysis whose recording was deleted meanwhile
  is dropped without an entry in the error log.

## [1.5.1] – 2026-11-03

### Changed

- **Condition block of a record.** Every grade box has the same width; the note below it (which sides, when, the
  findings) wraps underneath instead of widening the box. The measured copies are stacked, one row per copy, next to
  the record grade and the collection condition.

### Fixed

- **A silent calibration is refused.** A calibration that recorded nothing but exact zeros (the turntable profile
  bound to a device that delivers no signal, a muted input, no microphone permission on macOS) stored a chain noise
  of −200 dBFS and the station showed it as fine. Below −120 dBFS the calibration now ends with an error that names
  the device and what to check, and nothing is taken over.
- **The digital-silence note names the device** and points at the turntable profile's recording device, which takes
  precedence over the one under *Settings → Audio interface*: the *Test* there can succeed on one device while the
  recording uses another.
- **Remove overhang on Windows** could fail with *Access is denied* when another process still held the recording
  open for a moment (the analysis that had just finished with it); the replacement is now retried for up to five
  seconds.

## [1.5.0] – 2026-11-01

### Added

- **Where to look on the record.** The report lists the recurring scratches (a click every revolution) and the
  five strongest counted clicks of the music with a play button, the track and the time within it, and the
  estimated distance from the centre (even groove pitch assumed, about ±5 mm; none at 45 rpm). Every event of the
  events API carries the radius (`r_mm`), every scratch its share of the side and its radius at the first and the
  last revolution. The region column of the event list now names the time within the track as well.
- **Mono records.** A switch per record (pre-set when the Discogs format says *Mono*) analyses its sides as L+R,
  what a mono switch or a mono cartridge hears: vertical noise and damage do not count and the grade describes mono
  playback. Switching analyses every side whose audio is still there again (`PATCH /api/records/{id}` with
  `mono`, `[analysis] mono` internally).
- **A hint instead of a bare crash on old x86 processors.** NumPy 2.4 and newer are built for x86-64-v2
  (SSE4.2); on an older CPU `import numpy` ends with *Illegal instruction*. `vinyl-check` now checks the processor
  before it loads NumPy and prints what to do (`pip install "numpy<2.4"`); the README and the setup guide say the
  same.

### Changed

- **The second opinion runs everywhere, and the grade no longer depends on PyTorch.** The grooveclean network is
  evaluated in NumPy from the same checkpoint (BatchNorm folded into the convolutions, `tools/convert_grooveclean.py`),
  on a crop around every candidate, with the same result as the PyTorch path (difference at most 3·10⁻⁶ in the
  tests) and about the same speed on a desktop CPU. PyTorch stays optional (`pip install ".[ml]"`). Before, the
  desktop apps, which do not ship PyTorch, counted every candidate: a side with 75–80 % confirmed clicks came out
  one grade lower there than on a station with PyTorch.
- **Clicks and pops.** The figure that makes 90 % of the grade counts clicks *and* pops in the music; its labels,
  the ⓘ explanation of the grade and the documentation now say so (the pops enter once more on their own with
  10 %). The numbers are unchanged.

## [1.4.2] – 2026-11-01

### Added

- **Mechanical shocks do not count.** The needle drop, the dust cover closing or a hand on the plinth reach the
  stylus as an impulse followed by the tonearm resonance ringing below 25 Hz for a few hundred milliseconds; a
  click from the groove has no such tail. Every click or pop candidate now carries its shock gain (`shock`, the
  rise of the sub-25 Hz energy after the impulse against before it, lateral or vertical); from 15 dB on it is a
  shock, left out of count and grade and listed as *not counted (shock)*, a verdict “click” counts it again.
  On nine real sides the needle drops rose by 28–53 dB, every click in the music and every judged defect by
  10 dB at most. `shock_filter = false` under `[analysis]` switches it off; sides analysed before 1.4.2 carry no
  shock gain until analysed again.

## [1.4.1] – 2026-11-01

### Changed

- **One repeat is enough.** A click counts as repeating with the music from one found repeat on (two before).
  Verdicts by ear on five sides: defects came back 0 times in 26 of 30 cases, music often exactly once; at one
  repeat the filter was right in 95 % of the cases where it said music (94 % at two) and caught 11 more hits. Sides
  that do not loop rose from 1–4 % to 4–7 % repeating clicks, far below the 20 % the rule needs.
- **Lead-in and run-out groove.** A click before the music starts or after it ends counts as a quiet-passage click
  (information), not as a click in the music the grade is made of, even where the level there had put it into the
  music region; applies to stored analyses at the next count.
- **The list is the work list.** By default the event list holds the 60 strongest open spots among the clicks and
  pops in the music, i.e. what the grade is made of and still needs a verdict; judging one lets the next move up
  without a reload, *more clicks* widens it to 200, 1000 or all. Hits the repeat rule took out are hidden and
  counted next to *show hits the rule took out*; *show everything* adds crackle, the pauses and the lead-in and
  run-out groove.

## [1.4.0] – 2026-11-01

### Added

- **Repeats with the music**: for every click in the music the analysis counts how often the same hit comes back
  within ±8 s in the same music around it. A sequenced drum hit repeats bar after bar, a defect does not. The count
  is shown per detection (*Repeats*) and summed up under the list. `repeat_filter = false` under `[analysis]`
  switches it off. On a sequencer record half of the reported clicks repeated; on live, jazz and rock recordings
  1–4 % did, and none of 25 clicks a listener had judged defects. Checked against 28 verdicts by ear on a second
  side: 19 of 20 repeating detections were music, 5 of 8 non-repeating ones defects.
- **Sequenced music in the grade.** From 20 % repeating clicks in the music on, the side counts as sequenced music
  and the repeating clicks are left out of count and grade (`repeat_rule = "auto"`, threshold `repeat_rule_share`);
  music that does not loop is unchanged. A selector per record (*Rule for this record*: automatic, on, off) forces
  the rule and recounts every side of the record at once. Verdicts always win: *Click* on a repeating hit counts it
  again, *False alarm* takes any click out. The rows the rule took out stay in the list, greyed, with *not counted
  (repeats)*. On the sequencer record this moved side A from G to VG and side B from VG to VG+, matching what the
  listener heard; the damaged lead-in of both sides (no repeats) stays counted.
- **Audible clicks.** Impulses within 20 ms of a stronger click or pop (the stylus bouncing off a particle or a
  scratch, listed so far as two or three rows 2–20 ms apart) count with it as one click, as the ear hears them
  (`click_group_ms`, 0 switches it off). The list shows the strongest with a *×3* chip and hides the others unless
  *show single impulses* is on; a verdict on any of them speaks for the group. Crackle is not grouped. On eleven
  real sides this took 6–16 % off the listed clicks in the music. The alignment's click floor is counted the same
  way from the next run on.
- **ⓘ explanations.** Small info circles next to the grade, the *Repeats* column, the verdict column and the rule
  explain on hover, tap or keyboard focus what the feature does and how the grade is made (web catalog `info`).
- Events from the API carry `why` (why a detection does not count: `label`, `rule`, `group` or null), `grp` (the
  size of its audible group) and `grp_of` (the representative's time); the grade's explanation names the clicks
  the rule and the grouping took out.

### Changed

- Grading scheme 6: stored analyses are counted and graded again at the first start (no audio is processed).
  Sides analysed before 1.3.0 carry no repeat counts, so the rule cannot apply to them until they are analysed
  again (↻); the audible grouping applies to all.

## [1.3.0] – 2026-10-31

### Added

- **The recording stops when the stylus is lifted.** A record side also stops by itself 15 s after the stylus has
  been lifted at the end (the level stays at the chain's own noise), not only after three revolutions in the run-out
  groove, which a turntable with an automatic lift never plays. Needs a calibrated chain; the switch is the existing
  automatic stop under *Settings → Recording*.
- **Remove overhang**: a recording that ran on for 30 s or more with the stylus up after the end of the groove offers
  to cut it 2 s after the groove; the file is checked first, then analysed again with its new checksum.

- **Guided first alignment.** A new station (no turntable accepted yet) offers it once in a welcome dialog: *Start*,
  *Later*, *Don't ask again*; *Guided first alignment* under the turntable list starts it at any time, and it can be
  ended at every step. It leads through the turntable assistant and adds the choice of the test record before it and
  a verdict after it.
- **Test-record catalogue**: the AAPT 1 (verified), Unitra WT-2, Clearaudio smart test vinyl and Trackability,
  Ortofon, Elipson (partly recognised), Hi-Fi News and Cardas (not measurable), each with what vinyl-check measures
  with it and on which sides. *Another test record* takes the key data of a record not in the list (name, publisher,
  speed, sides, kinds of bands). A turntable profile stores its test record; the assistant records only the sides
  with bands, in the record's order.
- **Verdict before accepting**: *Ready to measure records*, *Good enough* (with points that could be better),
  *Please adjust these points first*, *Please record a side again* (a band that matters was not found) or *Not
  complete yet*. Must figures (input level, anti-skating, tracking headroom, speed) weigh more than should figures
  (balance, crosstalk and azimuth, wow & flutter, resonance, VTA); frequency response, rumble and the like are notes.
  The verdict stays on the turntable's page after accepting.
- **Guides** for 15 adjustments (platter level, protractor, tracking force, anti-skating, VTA, azimuth, recording
  level, speed, wow & flutter, balance, resonance, cartridge loading, RIAA, rumble and hum, stylus care): why, steps,
  how to check, next to each finding and before the first measurement.
- **Error log** on the *System* page: every error of recordings, analyses, comparisons and master checks with time,
  place and message, kept across restarts (the last 500), with a way to the record or run and to clear the log.
- **Errors explain themselves**: hovering over an error (or tapping it) shows what happened and what to do, in the
  log, in the list of recent jobs and in the status column of the recordings.
- API: `GET/POST /api/testrecords`, `PUT/DELETE /api/testrecords/{id}`, `GET/POST /api/onboarding`,
  `GET/DELETE /api/problems`; profiles take `test_record` and return `test_record_info`, `progress.sides` and
  `readiness`; recordings and finished jobs carry `error_key`.

### Changed

- A test record without a 1 kHz tone on both channels at a reference level cannot set a turntable's reference:
  accepting is refused.

### Fixed

- A recording could be analysed while it was still being recorded (↻ in the list of recordings): the analysis ran
  on the unfinished file and stored its checksum, so the analysis at the end of the side failed with an integrity
  error although the file was fine. Re-analysing is no longer offered or accepted during a recording, and at its
  first start the station checks and analyses such recordings again.
- The turntable assistant no longer shows *GO* after a recording of its profile has ended.
- A form being filled in on the turntable page is no longer redrawn when an analysis finishes.

## [1.2.0] – 2026-10-30

### Added

- **Storage.** The System page shows the user-data folder (recordings and masters) and the application folder
  (database, keys, caches) with their paths, drives (kind and model where known, and which is the system drive),
  free space and what they hold.
- **Moving the user-data folder** under *Settings → Storage*. A drop-down offers a folder on every drive found,
  earlier folders, the folder of the configuration file and one on the system drive (drives listed in `/etc/fstab`
  but not mounted are shown, not selectable); a path of one's own only after choosing *Other folder*. The choice is
  checked at once (space, write access, files of the same name). Every file is copied through a temporary file and
  compared with its original (SHA-256 of what was read and of the copy read back); only then does the station
  switch, in one step: the stored paths are rewritten in one transaction and the new folder is used without a
  restart. The originals are deleted afterwards if chosen, once no analysis runs. Progress (percent, files, GB,
  speed, time left) shows in the settings, on the System page and in the header. A cancelled, failed or interrupted
  move leaves the station on the old folder; started again, it continues where it stopped.
- **Gathering**: files the database refers to outside the user-data folder (left behind when `data_dir` was changed
  in the configuration file) are listed and can be brought into the folder in use the same way; a move takes them
  along.
- **Relinking**: point the station at a folder that already holds the data (a drive mounted under another name, a
  copy made by hand) without copying.
- **Readable file names** for new recordings: number, artist and title (and the copy), side and kind, e.g.
  `00042_Pink-Floyd_The-Wall_A_before.wav`; turntable measurements carry the profile name. Umlauts are written out,
  other characters become `-`. *Settings → Storage → Rename files* brings older recordings to the scheme (renames,
  then rewrites the stored paths in one transaction; undone if that fails).
- **A note when a new version is out**: once a day the station asks GitHub for the latest release (sending only its
  version) and shows *Version x.y.z available* in the header, on the System page and under *Settings → Updates*,
  with a link to the release page. Switch: *Settings → Updates* or `update_check` in the configuration file.

### Fixed

- A recording started in another window or on another device showed in the turntable check's live view when that
  page was open. Every open window now follows a recording to its page once: a record check to the record check
  with its record, a turntable measurement to the turntable check (the settings stay where they are).

### Changed

- The folder chosen in the interface is kept in the database and takes precedence over `data_dir` (and
  `require_mount`) in the configuration file. A folder on a separate drive sets `require_mount` to that drive, so
  a missing drive stops recordings instead of filling the system disk.
- While a move runs, recording and uploading a master are refused, the retention cleanup waits, and a restart
  staged by `deploy.sh` waits for the move to end (the deploy script also counts a move as busy).
- The free-space display in the header and on the System page names the folder it belongs to.
- Vinyl-Mind: a hub admits client versions explicitly; stations on 1.2 need a hub that lists `vinyl-check/1.2.*`.

## [1.1.3] – 2026-10-28

This release also contains the changes of 1.1.2 below, which was not published on its own.

### Fixed

- The macOS app could not open any HTTPS connection (“CERTIFICATE_VERIFY_FAILED … unable to get local issuer
  certificate”): testing a Discogs token, syncing the collection, cover images and signing in to Vinyl-Mind all
  failed. The OpenSSL bundled with the app looked for the trusted certificates in a directory of the build machine.
  All HTTPS connections now share one context with the operating system's trusted certificates (macOS keychain,
  Windows certificate store; on Linux and the Raspberry Pi the system's OpenSSL as before). `SSL_CERT_FILE` still
  takes precedence when set.
- The self-test of the packaged apps checks HTTPS with the system's certificates and one real connection, so CI
  catches this kind of failure: the build machines had the directory, the users' computers did not.

### Added

- A support address: questions and problems to info@vinylcheck.net (README, setup guide).

## [1.1.2] – 2026-10-27

### Fixed

- When the station did not answer, the interface showed the browser's own message (“Failed to fetch”). Requests now
  go through one place: reads are tried again after 1, 2 and 4 seconds, which covers a restart of the service, also
  behind a reverse proxy that answers 502–504 meanwhile. Writes are not repeated, since they may have arrived; the
  message says so in the interface language.
- After a restart of the service, a page could keep showing the state from before (for example the hint that the
  grade limits are not calibrated, after they were marked as calibrated). The status now carries the start time of
  the service, and the interface reloads the current view by itself after a restart, unless something is being typed
  or a report page is open.

### Changed

- The restart when idle (after an update or a changed configuration) also waits until nothing has been changed in
  the interface for a minute, so that it does not cut into someone working there. The notice says so and no longer
  asks to reload the page.

### Removed

- The GitHub Pages workflow and its site builder (`site/build.py`): the project's website is vinylcheck.net.

## [1.1.1] – 2026-10-26

A security release after an independent review of the station, the hub and the account service.

### Added

- The Windows installer (x64, recording through ASIO or WASAPI) is attached to this release: the ASIO SDK
  licensing agreement is in place. It is not signed yet, see [code signing](docs/code-signing.md).

### Security

- The `Host` header check (DNS rebinding) and the `Origin` check on requests that change something and on the
  WebSocket (cross-site request forgery, cross-site WebSocket hijacking) now apply to a service as well, not only to
  the desktop app. A service behind a reverse proxy lists the names it is served under in the new configuration key
  `trusted_hosts`; IP addresses, `localhost`, `.local` names and the host name are always accepted.
- A service that listens on all interfaces without an `access_code` logs a warning at start; the setup guide has a
  new section, *Running as a service in a network*, and recommends a code for every station other devices can reach.
- The generated API documentation (`/docs`, `/redoc`, `/openapi.json`) is switched off.
- Master uploads are accepted only in engineer mode, which is the only place the interface offers them.
- Cover images and the clicks-only track are sent as whole files without range requests: older Starlette releases,
  as shipped by Debian 13, had a weakness in range handling. Installations with `pip` require Starlette 1.10 or
  newer; the setup guide describes the state for distribution packages.
- Messages from the hub or the account service lose control characters before they reach the log or the interface.
- Vinyl-Mind: a published model is used only when it belongs to the group that was asked for (detector version,
  chain class), and never when it is older than the model adopted before for that group (version or creation time).
  After the hub withdraws a newer model, the station keeps its local model rather than an older global one; a
  rollback on the hub cannot put an old model back into use. Candidates were never used as the prior; a test now
  covers it.
- `systemd/vinyl-check.service`: `/opt` is read-only for the service (`ReadOnlyPaths`).
- Build and release: GitHub Actions are pinned to commits, the release workflow builds with read-only permissions
  and publishes in a separate job, and every release carries `SHA256SUMS` and a build provenance attestation
  (`gh attestation verify`, see [code signing](docs/code-signing.md)).

### Changed

- The setup guide no longer refers to a `vinyl-check` package on PyPI, where none is published yet: install from a
  source checkout or from the release wheel. CI fails when the documentation reintroduces the command.

## [1.1.0] – 2026-10-26

### Added

- Vinyl-Mind, the station side of learning together with other stations, built to the hub's specification, protocol
  version 1 (`spec/` and `docs/api.md` of the Vinyl-Mind repository); [Vinyl-Mind on the station](docs/vinyl-mind.md)
  says what the station does and what it sends. Never audio.
- *Settings → Vinyl-Mind*: the switches *Contribute to Vinyl-Mind* and *Use the global model* (both off by default),
  the server (the project's hub `https://api.vinylcheck.net` is preset; configuration key `vinyl_mind_url` presets
  another) with *Check server* (name, key fingerprint, clock and version warnings), status, *Send now*, *Reconnect*,
  *Disconnect*, *What is sent* with the exact document per turntable profile, and export and import of package files.
- Connecting as a sign-in, when the hub has an account service (`docs/connect.md` of the hub): *Connect with
  Vinyl-Mind* opens the account page in the browser on this computer (the desktop app uses the system browser) and
  comes back to the engine's loopback address by itself (OAuth with PKCE, `/vinyl-mind/callback`); *Connect with a
  code* shows a short code and a QR code to confirm on a phone (device flow), for a Raspberry Pi used from a phone or
  when the browser does not come back. The station joins with the invitation and the binding it receives, after
  checking that they name the configured hub (its canonical address, compared as a string) and its key. The secrets
  of the sign-in stay in memory only, never in the database, the logs or the interface. *Other ways to join*: an
  invitation code from the operator of a hub without accounts, or the operator's approval, after confirming the
  server key's fingerprint; *Where do I get a code?* explains it, with a link when the configuration names one
  (`vinyl_mind_invite_url`).
- The server address is kept in the hub's canonical form (https, lower case, no `:443`, no path, no trailing slash);
  an address with a path is refused in the settings.
- Keys: one Ed25519 key pair per hub, a file in the state directory (mode 600, never in the database, the logs or an
  API answer), deleted on disconnecting; *Reconnect* makes a new one. Every request is signed as the specification
  says, names the client (`Vinyl-Mind-Client: vinyl-check/1.1.0`) and sends its body with `Content-Length`; plain
  HTTP is refused except to the computer itself; redirects are not followed. When the hub's operator revokes the
  station (or the hub no longer knows it), the key and the state for that hub are deleted on the station as well,
  also when leaving is refused, and the settings say so; connecting again makes a new key.
- Contributions per turntable profile: the learning model trained on the recordings made with that profile, without
  any prior, as coefficients in the hub's shared scaling with example counts and the cross-check (estimate error, raw
  count error, AUC; errors above the schema's maximum sent as the maximum), and the profile's chain class. Features
  that never varied in a profile's examples (on a station without the second opinion `gc` and `gc_missing`) are
  marked as not informative, with the prior's weight and the intercept shifted so that the predictions stay the
  same. Each profile gets a random ID (16 bytes, base64url). Nothing is sent while a recording runs or while both
  switches are off; contributions only when they changed, at most hourly per profile. A hub that no longer accepts
  this version gets nothing more until vinyl-check is updated.
- Global models are verified as a JWS against the accepted server key before anything in them is read, validated,
  checked on the station's own master recordings and reported per profile; a published one becomes the starting
  point (prior) of the training per kind only where the estimate does not get worse. Withdrawn models are dropped.
- Turntable profiles have two fields for Vinyl-Mind, *Connection* (USB turntable, turntable with audio interface)
  and *Cartridge type* (MM, MC, unknown), preset to a guess from the profile's device and cartridge.
- Learning: coefficients in a fixed shared scaling per feature version (`FIXED_SCALING`, for feature version 1 the
  values of the hub's specification, stable there, with `gc_missing` centred at 1), `train(prior=...)` fits in that
  scaling and pulls every coefficient, the
  intercept included, towards a prior with strength 100 instead of towards zero (without a prior nothing changes),
  the cross-check also reports the AUC, training data can be limited to one turntable profile, and the detector has
  a version.
- Dependency `cryptography` (Debian: `python3-cryptography`, installed by `deploy.sh`); for the tests `jsonschema`.
- Learning: feature version 2 (experimental, configuration key `feature_version = "2"`), with the turntable profile
  as the zero point: the density of detections net of the profile's click floor, the level relative to the profile's
  reference tone in addition to the music reference, and how far a detection rises above the chain noise. Recordings
  without a measured and accepted profile fall back to values without profile information and are flagged; they
  never go into a contribution. Version 1 stays the default and is unchanged. Version 2 is not part of the hub's
  specification yet and is sent only to a hub that lists it.
- The feature version is used everywhere: the model is trained and applied in it (a stored model of another version
  is retrained), Vinyl-Mind contributions, model requests and reports carry it, and models, package files and priors
  of another version are refused. A profile without a measured zero point has nothing to contribute in version 2.
- `tools/eval_features.py` compares the feature versions: on synthetic chains (a budget USB turntable, a mid-range
  deck, an aligned high-end chain playing the same records) and on a copy of a station database (read-only), by the
  local estimate error, the transfer of weights between chains, federated averaging, and the similarity of weights.
- Tests against a fake hub and a fake account service that implement the specification on their own, and an
  end-to-end test against a real hub binary (`VINYL_MIND_BIN`, skipped without it).

### Changed

- *Settings → Network access* (desktop app) now appears above *Device and service*, followed by *Vinyl-Mind*.
- `deploy.sh` installs `python3-cryptography`, `python3-segno` (the QR code of *Connect with a code* on a Raspberry
  Pi) and `python3-jsonschema` (the tests).

## [1.0.1] – 2026-10-26

### Added

- The version is shown next to the logo; a click opens *Device and service* in the settings.
- Recording on macOS and Windows through PortAudio (`sounddevice`): Core Audio, WASAPI (exclusive mode by default,
  shared mode as a fallback) and ASIO (where a driver is installed). The same rules as with `arecord` apply: the
  configured rate and sample format, no resampling (a device that cannot record at the configured rate is refused
  with a message that says what to change), dropouts counted, inputs picked with `capture_channels` and
  `input_channels`. Samples that the host API delivers as floating point are converted back to the converter's
  integer values exactly.
- Configuration keys `audio_backend` (`auto`, `alsa`, `portaudio`; environment variable `VINYLCHECK_AUDIO_BACKEND`),
  `wasapi_exclusive` and `asio`. `auto` keeps `arecord` on Linux, so existing installations need no change.
- The device selection of the turntable profile lists PortAudio devices with audio system, inputs and default rate.
  Their names (`<audio system>: <device name>`) stay valid across restarts and re-plugging, and `device` in the
  configuration also accepts a part of the name. The settings show which audio system records.
- The recording status shows a note when WASAPI exclusive mode is not available, and when a device delivers only
  digital silence (on macOS usually missing microphone access). A device that stops delivering audio ends the
  recording with a message.
- Setup guide: recording on macOS and Windows (Core Audio, WASAPI, ASIO, bit depth, exclusive mode, enhancements,
  system sounds).
- Desktop apps for macOS (Apple Silicon, disk image) and Windows (x64, installer with uninstaller), built with
  PyInstaller from the same code base. The engine runs on 127.0.0.1 and the interface opens in a native window
  (pywebview); closing the window stops the engine, and the app asks first while a recording or an analysis runs.
  The computer is kept awake during a recording. PyTorch (second opinion) is not part of the apps. From source:
  `pip install ".[desktop]"` and `vinyl-check-desktop`. This release ships the macOS disk image; the Windows
  installer follows once the licensing for its ASIO support is in place.
- Access from other devices in the desktop app: the setting *Allow access from other devices on the network* (off
  by default) opens the interface to the local network and shows the address, a QR code and an access code. Other
  devices enter the code once (or scan the QR code, which carries it) and stay signed in with a cookie; the
  computer itself never needs it, and a new code signs all devices out. A service can require a code too, with the
  new configuration key `access_code`; without it, a station stays open to its network as before.
- `vinyl-check-desktop --selftest` checks an installation without a window: API, interface, WebSocket, an analysis
  in the worker process, a PDF report, the QR code, PortAudio and the window toolkit. CI runs it on the built apps
  (`.github/workflows/desktop.yml`), which are attached to each release.
- The license page `/licenses` with vinyl-check's license and, in the desktop apps, the notices of all bundled
  third-party software (`THIRD-PARTY-NOTICES.txt`, generated at build time), linked from the settings.
- [Code signing](docs/code-signing.md): status of the apps (not signed yet), first start on macOS and Windows, and
  how signing can be switched on. Windows signing is prepared in the workflow and stays off until configured.
- *Settings → Audio interface*: recording device, sample rate, bit depth, the pair of inputs and, on Windows, WASAPI
  exclusive mode and ASIO can be set in the interface (`/api/audio`), so the desktop apps need no configuration
  file. The device list shows audio interfaces first with their inputs and current rate; microphones, phones and
  virtual devices are listed separately and never chosen automatically. Only the rates the device reports are
  offered, and the page says when the interface would be switched to another rate. *Test* opens the device with
  the form's values for one second and shows the peak level per input or the reason it was refused (arecord's
  messages included). Values set there take precedence over the configuration file and apply from the next
  recording or level check without a restart; changes are refused while one runs.
- *Settings → Discogs*: the personal access token and the Discogs user name can be entered in the interface
  (`/api/discogs/account`), so the desktop apps need no configuration file for Discogs either. An empty user name
  is taken from the token. *Test connection* (`/api/discogs/test`) asks Discogs whom the token belongs to without
  saving it and warns when that is not the user name entered. The values apply at once without a restart, take
  precedence over `discogs_token` and `discogs_username` in the configuration file, and *Remove access token*
  deletes them. The token is kept in the database; the API only ever returns its last four characters and it is
  never logged. Switching to another account drops the previous account's cached collection. Connecting through a
  Discogs app (OAuth) works as before.

### Changed

- The interface starts in English for everyone. The new configuration key `language` sets another default (for
  example `"de"` on a station used in German), `"auto"` follows the browser as before; a language chosen in the
  settings always wins.
- License: vinyl-check is now licensed under the PolyForm Noncommercial License 1.0.0. Personal and other
  non-commercial use stays free; commercial use requires a commercial license from the author.
- `sounddevice` is a dependency on macOS and Windows. On Linux it is optional (extra `[portaudio]`) and only
  imported when PortAudio records.
- Entries of `/api/devices` carry the field `device` (the value to store in a profile); ALSA entries keep `alsa`.
- Without a service configuration (no `VINYLCHECK_CONFIG`, no `/etc/vinyl-check/config.toml`), configuration,
  database and recordings live in the user's folders: `~/Library/Application Support/vinyl-check` on macOS,
  `%LOCALAPPDATA%\vinyl-check` on Windows and the XDG folders on Linux. Service installations keep their paths.
- The PDF reports use the IBM Plex fonts that now ship with the package (SIL Open Font License); the system's fonts
  remain the fallback.
- The idle restart after a deployment only applies to the service, not to the desktop app.
- Windows: ASIO is used by default where an interface has an ASIO driver (`asio = "auto"`, the new default; `true`
  and `false` still work, `false` = WASAPI only). PortAudio's ASIO build is loaded, which carries WASAPI as well;
  ASIO drivers are listed first and preferred by the automatic choice, WASAPI exclusive mode serves devices without
  one. A rate the ASIO driver refuses points to its control panel.
- Without a configured device, vinyl-check picks an audio interface with enough inputs (an ASIO driver first, then
  USB) and never a microphone, phone or virtual device; without one it asks to choose a device. On macOS and
  Windows the rate follows the interface's current rate and the bit depth is 24 bit for interfaces, unless set in
  the settings or the configuration file. A station (arecord) keeps its configured values.
- The level check listens on the active turntable profile's device, like the recording.
- `/licenses` names ASIO as a trademark of Steinberg Media Technologies GmbH; the third-party notices of the
  Windows app state the Steinberg ASIO SDK Licensing Agreement.
- When Discogs is not set up, the interface and the API point to *Settings → Discogs*; only a service also names
  the configuration file, as the alternative.
- In test mode (a test file instead of a turntable), *Settings → Audio interface* shows a note instead of the
  choice of inputs, which the test file ignores.
- Stopping the service or quitting the desktop app ends a running analysis at once instead of waiting for it to
  finish; it keeps its state and runs again at the next start.

### Fixed

- Quitting the desktop app shuts the analysis process down cleanly, within a few seconds and with a hard exit as
  the fallback when something hangs, so Python's resource tracker no longer warns about leaked semaphores.
- Covers are requested with the credentials in use; with a Discogs app (OAuth) the request carried an empty token.

## [1.0.0] – 2026-10-23

First release.

### Added

- Multilingual interface in English and German. The web interface, API messages and errors, analysis findings and
  PDF reports come from translation catalogs (`vinylcheck/locales/`, `vinylcheck/static/locales/`). The language
  follows the browser, can be chosen in the settings and falls back to English. Numbers and dates follow the chosen
  language. Messages are stored language-neutral and rendered in the reader's language.
- Tests that keep all catalogs complete, with identical keys and placeholders in every language.
- Continuous integration on GitHub Actions: lint, tests on Linux (Python 3.11 to 3.14, with and without PyTorch),
  macOS and Windows, package build; releases are built from version tags.
- Packaging with `pyproject.toml`: `pip install .`, the console command `vinyl-check`, and the optional extra
  `[ml]` for the second-opinion network (PyTorch).
- Documentation: setup guide (from USB turntable to high end), user guide, measurement methods, architecture of
  stations and a central hub, design system, translating guide, contributing guide.

### Changed

- English code base: modules, identifiers, comments, docstrings, log messages and tests are in English. Modules
  renamed, for example `alignment`, `learning` and `second_opinion`.
- Installation-specific values (hosts, addresses) are no longer part of the repository. `deploy.sh` takes its
  target from `VC_TARGET` or `--target=user@host`; `--now` restarts at once.
- Stored and exchanged values are English codes: judgements of detections and skips, skip kinds, visual findings,
  master polarity and gaps, approval verdicts, side length sources, alignment band types, roles and channel modes,
  anti-skating verdicts and target map ids. API result keys follow (`explanation`, `interpretation`, `target`,
  `previous`/`current`). The interface shows them through the catalogs as before.
- **Existing databases are migrated automatically** on the first start, and a backup is kept next to the database
  (`<name>.pre-1.0.0-<time>.sqlite`). Notes, titles and other text you typed stay as they are. Texts that earlier
  versions stored with a result (warnings, alignment findings and advice) are kept in German; analyse a recording
  again to get them in the selected language.
- The configuration section `[justage]` is now `[alignment]`; the old name is still read, with a warning in the log.
- Interface addresses are `#record`, `#alignment` and `#docs`; old bookmarks keep working.
- The idle-restart marker of a deployment is `restart-when-idle`, and database backups are named `….pre-….sqlite`.
- Brand files renamed to `vinyl-check-wordmark.svg` and `…-inverse.svg`.
- The in-app documentation describes the current grading: weighted clicks and pops in the music, with the limits of
  grading scheme 5.

### Fixed

- Analyses failed on Windows because the worker process could not lower its priority (no `os.nice`).
- Alignment advice was appended twice when a target map was applied again, and was not removed when the map judged
  the value as ok.

## Pre-release history

Versions before 1.0.0 were developed and used privately and were not published. Their history is summarised below
by minor version.

### 0.9.x

- Learning from master comparisons and manual judgements: an estimate of how many detections are real, validated
  per recording by cross-validation. Computing the grade from the estimate is optional.
- Test pressing approval report with charts: timeline with stamper defects and real clicks per copy, spectrogram
  with markers, excerpts around each audible defect, frequency response, wow and level per track.
- Approval report as a PDF generated on the server (ReportLab, IBM Plex) instead of browser printing.
- PDF report per recording.
- Judged detections are hidden from the event list, with a toggle to show them again.
- What-if: "don't count" per detection or skip, with the grade recalculated live and nothing saved.
- Descriptive regions in the event list: lead-in, run-out, lead-in groove, end groove, track, pause between tracks.

### 0.8.x

- Engineer mode: measure a recording against the digital master of the side. Covers alignment, polarity, wrong
  side, speed of the cut, wow per revolution and centre-hole eccentricity, channels, frequency response, level per
  track, pauses and pre-echo, which clicks are really on the vinyl, and a grade against the master.
- Copies compared on the master's time axis: defects common to several copies point to the stamper or the cut.
- Judging detections directly in the clicks chart. False alarms are shown in grey.
- Grading schemes 3 to 5: grade from the music only, weighted 90 % clicks and 10 % pops, and milder limits that
  accept the dust no cleaning removes. Stored analyses are regraded automatically when the scheme changes.
- One grade everywhere, with the grade against the master next to it. An interim grade "by ear" was dropped.
- Record grade over all copies, with the best and worst side left out from four sides on.
- Separate copy column in the recordings table.
- Comparing more than two recordings against a reference recording.
- Test pressing approval with checkpoints and a recommendation. Calibrated on real test pressings: up to three
  audible defects per side common to all copies are a note to the pressing plant, not a reason to reject.

### 0.7.x

- Heavy computations run in a separate low-priority process. A crash there no longer takes down the service.
- Second opinion from the GrooveClean click network, queried only at the detector's candidates and cached per file
  checksum.
- Manual judgements of detections (click, false alarm, unsure) and of skips (run-out groove, no skip), with an
  immediate recount and an export for training.
- Recording conditions: uncleaned, after wet cleaning, after dry cleaning, other.
- System page with running and queued jobs and machine load.
- Per-track table from the Discogs tracklist, with track borders snapped to the pauses.
- Preview listening without recording, hover-to-listen, zoom in the clicks and level charts, synchronised time
  cursor, play from any position, loop in zoom, mini player, report as its own page.
- Sleeve sticker suggestion per grade.
- Deploy waits for idle: new code is staged and the service restarts itself once nothing is recording or analysing.
- Findings (scratch, warp, dirt and more) per copy and side.
- Grade from the music, with pauses counting at most one step.
- Quiet passages also detected relative to the music level.
- Side, copy and condition editable in the recordings table. The table is sortable.
- Grading scale and criteria as a pop-up on the grade tiles.
- Own cover upload and tracklist for records that are not on Discogs.
- In-app documentation page and clipping thresholds in the settings.

### 0.6.x

- Stripe check: a click must be a thin vertical line in the spectrogram, which separates crackle from drum and
  cymbal hits. Pops need click strength, and clipped peaks never count.
- Turntable click floor, measured in the silent groove of the test record and stored in the profile.
- "Listen to the clicks only": a difference track of all counted clicks.
- One sensitivity control per turntable profile and per recording.
- F only when the stylus skips back. No grade when the groove is clipped. Noise no longer counts in the grade.
- Copy label per recording, comparison of copies, history per side with changes in percent, and the record grade
  as the average of its sides.

### 0.5.x

- Predicting the end of a side from earlier recordings or the Discogs tracklist, with browser notifications.
- Clipping reported with position, sample count and time.
- Back skips only with high similarity and an exact revolution period.
- Groove silence measured from the quietest full second, recurring-scratch chains, clicks and level charts.
- Comparisons only between recordings of the same side. Without a common alignment the result is "not comparable".

### 0.4.x

- Turntable profiles with a five-step alignment assistant. The active profile adapts every analysis (capture
  device, chain noise, reference level, speed).
- Target presets for alignment findings (standard, DIN 45500, strict lab values, manufacturer data), editable in
  the settings.
- Direct Discogs integration: read the collection, write the measured condition back, OAuth login.
- Technical data per recording: true peak, loudness per ITU-R BS.1770-4, correlation, tonal balance, rumble, hum.
- Recording level checked against the alignment reference.
- The run-out groove after the music is no longer reported as a skip, and clipping only counts inside the groove.

### 0.3.x

- Alignment mode with a test record: bands recognised by their signal, measurements with targets and advice, live
  meter, comparison of runs.
- Skip detector for groove skips.
- Spectrograms, with the overview stored in the database so it survives audio deletion.
- Channel selection for interfaces that only record with all channels open.
- Live charts for frequency response, frequency and level, plus a 31-band analyzer with ballistics.
- Covers from Discogs.
- Automatic stop in the run-out groove.
- Listening in the browser, with rewind during a recording.
- Design system in the app: logo, dark anthracite palette, icon set, menu and settings page.
- Fixes from the first measurements with a real test record.

### 0.2.x

- Data integrity: recordings synced to disk, SHA-256 checksum per recording, verified before every re-analysis and
  comparison.
- Retention: original audio is deleted after a configurable number of days, and measurements are kept.
- The service starts even when the data drive fails, and refuses to record without it.

### 0.1.x

- Click, pop and crackle detection from the prediction error of an autoregressive model.
- Analysis of quiet passages and groove noise, and a suggested condition grade.
- Before/after comparison with sample-accurate alignment.
- Web interface with live level, recording via ALSA, systemd service on a Raspberry Pi.

ASIO is a trademark of Steinberg Media Technologies GmbH, registered in Europe and other countries.

[Unreleased]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.6.1...HEAD
[1.6.1]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.5.1...v1.6.0
[1.5.1]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.3.0...v1.5.0
[1.4.2]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.3.0...v1.5.0
[1.4.1]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.3.0...v1.5.0
[1.4.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.3.0...v1.5.0
[1.3.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.1.3...v1.2.0
[1.1.3]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.1.1...v1.1.3
[1.1.2]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.1.1...v1.1.3
[1.1.1]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/michaelpietzsch/vinyl-check/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/michaelpietzsch/vinyl-check/releases/tag/v1.0.0
