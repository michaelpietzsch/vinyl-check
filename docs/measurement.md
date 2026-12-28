# How vinyl-check measures

This document describes the signal processing behind vinyl-check: how a recording is captured, how clicks are
detected and classified, how the grade is computed, how recordings are compared with each other and with a master,
and how the turntable is evaluated with a test record. Thresholds are given with their defaults. Most of them can be
changed in the configuration file (see `config.example.toml`).

Validation figures marked *synthetic* come from the test suite, which builds records with known defects
(`vinylcheck/synth.py`). Figures marked *real* come from recordings of real records and test pressings.

## Contents

1. [Capture](#capture)
2. [Click detection](#click-detection)
3. [Segmentation and metrics](#segmentation-and-metrics)
4. [Second opinion](#second-opinion)
5. [Grading](#grading)
6. [Groove skips](#groove-skips)
7. [Comparing two recordings](#comparing-two-recordings)
8. [Measuring against the master](#measuring-against-the-master)
9. [Learning](#learning)
10. [Technical data, spectrogram, analyzer](#technical-data-spectrogram-analyzer)
11. [Turntable alignment with a test record](#turntable-alignment-with-a-test-record)
12. [Known limitations](#known-limitations)

## Capture

Code: `capture.py`

- **Bit-exact.** Recording uses `arecord` directly on the ALSA `hw:` device: no sound server, no `plughw`, no
  format conversion, no resampling. Supported formats are 16, 24 (3-byte) and 32 bit. Interfaces that only open
  with all channels are recorded in full, and the configured inputs are picked out.
- **macOS and Windows.** There, PortAudio (`capture_portaudio.py`) delivers the same integer samples. Core Audio
  may switch the device to the configured rate but must not convert; WASAPI exclusive mode and ASIO pass the
  converter's integers through; WASAPI shared mode runs without PortAudio's rate conversion. A device that cannot
  record at the configured rate is refused, never resampled. Where the host API works in 32-bit float (Core Audio,
  WASAPI shared), the floats are rounded back to integers here, which restores 16- and 24-bit converter values
  exactly (PortAudio's own conversion truncates and would shift every sample by one step towards zero).
- **Integrity.** A recording counts as complete only after the file and its directory have been synced to disk.
  At the first analysis, the SHA-256 of the WAV file is stored and checked again before every re-analysis and
  comparison.
- **Monitoring.** Level (RMS, peak), clipping and dropouts (`arecord` overruns, PortAudio input overflows) are
  tracked live. A recording with
  dropouts is marked, because it is useless for comparisons.
- **End-groove stop.** When the signal repeats once per revolution (the run-out groove) for three revolutions, at
  least 30 dB below the loudest passage and no earlier than 60 s into the recording, the recording stops by itself.
- **Stylus-up stop.** A turntable with an automatic lift, or a hand, often raises the arm before three revolutions of
  run-out groove. With a calibrated chain the recording of a record side therefore also stops once its level has
  stayed below the chain noise + 6 dB (the boundary the analysis uses between groove and stylus up) for 15 s, no
  earlier than 30 s after the music started (`capture.StylusUpWatch`).
- **Overhang.** The analysis stores where the groove ends (`groove_end_s`). If a recording runs on for 30 s or more
  with the stylus up, the recording view offers *Remove overhang*: the file is checked against its checksum, cut 2 s
  after the end of the groove (written to a temporary file, synced, then swapped in) and analysed again, which
  stores the new checksum.
- **Live measurement.** Five times per second the live meter estimates the fundamental, level and THD+N per
  channel. This drives the alignment live view.

## Click detection

Code: `detect.py`

### Prediction error

Music and groove noise are predictable over a few milliseconds, but a click is not. For every block of 2048 samples
(about 43 ms at 48 kHz) an autoregressive model of order 32 is estimated (autocorrelation method and
Levinson-Durbin). The prediction error, or residual, is small and nearly white for music, and a click appears in it
as a peak. At the first sample, the residual of a click has roughly the click's own amplitude, which gives a usable
estimate of its loudness.

A sample is a candidate when the residual exceeds **8 σ**, where σ is estimated robustly
(σ ≈ 1.4826 × median |e|). This makes the threshold independent of recording level and loudness. The noise level is
estimated three ways, and the highest estimate counts:

| Estimate | Window | Purpose |
|---|---|---|
| per block | ~43 ms, median over 3 blocks | base level |
| centred | ~12 ms | a longer noise burst (hi-hat, snare) raises its own threshold |
| forward | the ~12 ms *after* the event | a click is over after 1–2 ms, while an instrument hit rings on. Without this window, drum hits were counted as clicks. |

Candidates closer than 1.5 ms are merged into one event.

### Stripe check

In a spectrogram, a click is a thin vertical line across the whole band. A cymbal or snare hit is wide and decays,
whereas crackle is thin. Every candidate must therefore:

- rise at least **12 dB** above the median of its ±60 ms surroundings in the high band (above 6 kHz, 2.7 ms
  windows), and
- be at most **5 ms** wide at half height.

On a dense real record, this reduced the detections from about 21,500 to about 2,000 per side and the clicks in the
music from 80 to 36 per minute, while the visible stripes in the spectrogram remained.

**Clipped peaks** (flat runs at the signal's own maximum) are never counted as clicks.

### Classification

| Kind | Rule | Meaning |
|---|---|---|
| **tick** (crackle) | strength below 25 | barely audible on its own, the crackle of a pause in large numbers |
| **click** | strength ≥ 25 (strength = peak / local σ) | a single audible click |
| **pop** | click strength and residual ≥ the pop level | loud enough to be heard through the music |

The pop level is −20 dBFS by default. With an aligned turntable profile it is set relative to the profile's measured
1 kHz reference level, so loud and quiet chains are graded alike.

### Sensitivity

A single control from 0 to 1 replaces the individual thresholds. 0.5 is the calibrated point (8 σ, 12 dB). The
threshold scales with e^(0.5 − s) and the stripe level with 8 dB × (0.5 − s): 0 finds only the obvious
(about 13 σ, 16 dB), and 1 is aggressive (about 4.9 σ, 8 dB). Order of precedence: recording, turntable profile,
default. The setting used is stored with the analysis (`metrics.detect`).

### Validation

| Test (synthetic) | Result |
|---|---|
| quiet passages, clicks from −35 dBFS | 100 % found |
| music with drums, clicks from −25 dBFS | about 90 % found; the rest are hidden in drum hits |
| false alarms on a click-free side | at most one per minute (test guard) |
| pink noise and pure test tones | at most one hit per minute |

## Segmentation and metrics

Code: `analysis.py`

1. **Level curve** in 50 ms steps (20 Hz high-pass against rumble), smoothed with a 0.55 s median against single
   clicks.
2. **Groove.** Anything quieter than the chain noise from calibration + 6 dB (or −75 dBFS without calibration)
   at the start or end counts as "stylus up" and is excluded together with a 0.5 s margin for the touch-down and
   lift-off.
3. **Quiet passages** (lead-in, pauses, run-out): the groove-silence floor is the quietest full second of the groove
   (the minimum of a 1 s sliding maximum). Quiet means at most 8 dB above that floor, or more than 22 dB below the
   music reference, and at least 1 s long. The second rule keeps real pauses when a very quiet lead-in groove sets
   the floor, and quiet music stays music.
4. **Regions** of every event: *lead-in* and *run-out* (outside the evaluated groove, never counted),
   *lead-in groove* and *end groove* (in the groove before the first or after the last note), *music* with the
   track name, and *pause* between two tracks.
5. **Tracks.** With track durations from Discogs (or a tracklist entered via the API), the track borders are laid
   out from the start of the music, scaled to the measured music length (if the sum differs by at most 10 %), and
   each border is moved to the nearest pause (within ±8 s or ±3 % of the track length). Without complete durations
   there is no track table, because no borders are better than wrong ones.

**Metrics**

| Metric | Definition |
|---|---|
| clicks per minute, quiet | clicks and pops in quiet passages, per minute of quiet passage (needs at least 6 s) |
| crackle per minute, quiet | ticks in quiet passages |
| clicks per minute, music | clicks and pops in the music, per minute of music |
| pops per minute | pops in the music, per minute of music |
| noise | level of the quiet passages in dBFS, A-weighted, relative to the music and relative to the chain |
| scratches | clicks that repeat at the revolution period (±0.6 %) for at least 4 revolutions. A scratch across several grooves shows up as a chain, and dust does not. Each scratch carries its place: share of the side and estimated radius at its first and last revolution. |
| clipping | clipped samples in the groove, excluding 5 s after touch-down and before lift-off and everything after the end of the music. Mentioned from 200 samples, no grade from 500. |

**Where to look on the record.** The report lists the recurring scratches and the five strongest counted clicks
of the music with the track, the time within it and the estimated groove radius (`r_mm` on every event of the
events API). The radius assumes an even groove pitch from the start of the groove (146 mm) to the end of the music
(65 mm), like the position of a groove skip; real pitch varies with the level cut, so expect about ±5 mm. At
45 rpm no radius is given, because the record could be 7" or 12".

**Mono records** (`[analysis] mono`, set per record). A mono record carries its signal laterally; whatever differs
between the channels is vertical movement, that is noise and damage a mono pickup does not read. With the record
marked mono (pre-set when the Discogs format says *Mono*), the analysis sums the channels to L+R before anything
else, the way a mono switch does: vertical clicks cancel, lateral ones stay, and the grade describes mono playback.
Switching the flag analyses every side whose audio is still there again. Alignment runs are not affected; with a
true mono cartridge their crosstalk and azimuth figures are meaningless and can be ignored.

**Repeats with the music** (`repeats.py`, experimental). Electronic music with a drum machine or a sequencer plays
the same hard transient bar after bar, and to the detector such a hit is a click: on one sequencer record it
reported 75 clicks per minute in the music. Timing alone (is the detection on the beat?) did not separate them,
because the tempo drifts over a side. What does: a defect sits in music that occurs once, a sequenced hit in
music that comes back. For every click or pop in the music the treble envelope around it (±0.2 s) is compared
with the envelope within ±8 s; where the surroundings match (normalized cross-correlation ≥ 0.8, at least 0.25 s
away, not at a multiple of one revolution, which is a scratch) the spike must be there too (within ±5 ms, its
jump within 8 dB of the candidate's, at least 60 % of it and at least 6 dB). One such place makes the
detection *repeating* (the threshold was two until 1.4.1; verdicts by ear on five sides showed defects coming back 0
times in 26 of 30 cases and music often exactly once: at one repeat the filter was right in 95 % of the cases where
it said music, at two in 94 %, and it caught 11 more hits; sides that do not loop rose from 1–4 % to 4–7 %
repeating clicks, still far below the 20 % the rule needs). The count is stored per event (`rep`) and summarised in the metrics (`repeats`: share of
the music clicks that repeat, clicks per minute without them). Measured on real recordings: 50 % of the music
clicks of the sequencer record repeated, 1–4 % on live rock, jazz and studio rock (coincidences: a click within a
few milliseconds of a transient the music itself repeats), none of 25 clicks a listener had judged defects. Checked
against 28 verdicts by ear on a second side of the sequencer record: where the count said *repeating*, the listener
heard music in 19 of 20 cases; of the 8 without repeats, 5 were defects and 3 a one-off fill that does not come
back within ±8 s.

**Lead-in and run-out groove.** A click before the music starts or after it ends (`music_start_s`, `music_end_s`)
lies in the lead-in or run-out groove even when the level there put it into the music region; since 1.4.1 it counts
as a quiet-passage click (`analysis.music_region`), for new and stored analyses alike. On real sides that moved 0–6 %
of the clicks out of the music count.

**Mechanical shocks** (`shock.py`, `[analysis] shock_filter`). The needle drop, the dust cover closing or a hand on
the plinth reach the stylus as an impulse that the detector takes for a click or a pop, followed by the
tonearm/cartridge resonance (around 10 Hz) ringing for a few hundred milliseconds. For every click or pop candidate
the energy below 25 Hz in the 20–350 ms after it is compared with the 100–500 ms before it, on the lateral (L+R)
and the vertical (L−R) signal, both decimated to 200 Hz; the larger rise is the shock gain (`shock`, dB). From
15 dB on, with the ringing at least −40 dBFS, the detection is a shock and does not count (`why = shock`); a verdict
*click* counts it again. On nine real sides the needle drops rose by 28–53 dB, every click in the music and every
judged defect by 10 dB at most. Most shocks sit before the music starts and are out of the grade anyway; the rule
matters for the one that comes during the music and for the event list.

**The repeat rule** (`analysis.count_mask`, `[analysis] repeat_rule`). From `repeat_rule_share` (20 %) repeating
clicks in the music on, the side counts as sequenced music and the repeating clicks are left out of the count and
the grade (`auto`); on music that does not loop the rule never applies, so nothing changes there. Per record the
user can force the rule `on` or `off` (*records.repeat_rule*), which recounts every side of the record at once.
Without such a choice the record's Discogs classification gives the default (`analysis.record_repeat_rule`,
`discogs.genre_rule`): Hip Hop as a genre or a beat-based style of Electronic (Techno, House, Electro, Synth-pop,
EBM, Trance, Drum n Bass, Breakbeat, IDM, Berlin-School …) → `on`, Classical alone (or beside Stage & Screen) →
`off`, anything else → the configured default. Ambient, Experimental, New Wave or Disco stay automatic on purpose:
whether they loop is a question of the record, and the share answers it. The genres are stored on the record
(`records.genres`); when they arrive later (after a sync, or *fetch again*) and change the rule, the sides are
recounted. A verdict always wins: *click* on a repeating hit counts it again, *false alarm* takes any click out.
The metrics carry the state (`repeats.rule`: mode, active, share, removed) and the counts what was taken out
(`counts.rule_music`).

**Audible clicks** (`analysis.group_impulses`, `[analysis] click_group_ms`). The detector resolves impulses 1.5 ms
apart and counts each one; a particle or a scratch makes the stylus bounce, so one audible click is often two or
three impulses 2–20 ms apart, and the event list showed them as separate rows. Clicks and pops of the same region
within 20 ms of each other (a chain of at most 50 ms) form one group; its strongest impulse stands for it and
counts, the others do not (`why = group`), and a verdict on any member speaks for the group. Crackle is not grouped,
its density is the measure. On eleven real sides the grouping took 6–16 % off the listed clicks in the music. The
click floor of the alignment counts the silent groove the same way, so a floor measured before this change is a
little higher than one measured after it, until the alignment is run again.

**Click floor.** During alignment, the detector counts clicks and crackle in the silent groove of the test record.
This is what the chain itself contributes (stylus, cartridge, static, dust on the test record). On real hardware,
an entry-level USB chain produced several hundred hits per minute there, and a high-end chain a few dozen. Quiet-passage
figures are also reported above this floor (raw minus floor, never negative), so that two turntables become
comparable.

## Second opinion

Code: `second_opinion.py`, weights in `vinylcheck/weights/` (MIT, from [GrooveClean](https://github.com/Booyaka101/grooveclean))

A small 1-D convolutional network (32 channels, 8 dilated blocks, receptive field 2,041 samples at 44.1 kHz),
trained on synthetic clicks in clean music, gives a click probability per sample. As the only detector it does not
work for vinyl-check: on a real record it reported over a thousand positions per minute, and 10–14 per minute in
pink noise. As a second opinion on vinyl-check's own candidates, it is useful:

- It only runs on windows of ±150 ms around clicks and pops (crackle is not sent), merged where they overlap,
  resampled to 44.1 kHz, blockwise.
- Per candidate, the maximum within ±2.7 ms over both channels counts. From **0.55** a click is *confirmed*.
- Results are cached by file checksum, so re-analysing the same recording only evaluates new candidates.
- It runs everywhere. Without PyTorch the network is evaluated in NumPy from `grooveclean-detector.npz`, the same
  checkpoint with the BatchNorm layers folded into the convolutions (`tools/convert_grooveclean.py`); the NumPy
  path normalizes each window like the PyTorch one and then evaluates only a crop of ±(2.7 ms + half the receptive
  field) around every candidate, batched, which gives the same values (the tests check both backends against each
  other, maximum difference 3·10⁻⁶) and is about as fast as PyTorch on a desktop CPU; it needs a real BLAS
  (OpenBLAS, which the PyPI wheels and the desktop apps bring along, and `deploy.sh` installs on Debian; on the
  reference BLAS of a bare Debian it took 0.3 s per candidate on a Raspberry Pi 5). With PyTorch installed
  (`pip install ".[ml]"`) it is used instead. `[analysis] second_opinion = false` switches the second opinion off.
- The grade therefore does not depend on the installation: before 1.5.0 the desktop apps, which do not ship
  PyTorch, counted every candidate and graded a side with 75–80 % confirmed clicks one step lower than a station
  with PyTorch.

The network is a hint, not a judge: the grade uses confirmed clicks, but the network also confirms drum hits with a
click-like attack.

## Grading

Code: `grading.py`

Each metric has five upper limits (NM, VG+, VG, G+, G), and above the last one it is F. Within a grade, a score is
interpolated linearly:

| Grade | NM | VG+ | VG | G+ | G | F |
|---|---|---|---|---|---|---|
| Score | 100–90 | 90–75 | 75–55 | 55–35 | 35–15 | 15–0 |

**What counts** (default, grading scheme 7):

| Metric | NM | VG+ | VG | G+ | G | Weight |
|---|---|---|---|---|---|---|
| clicks and pops per minute in the music (confirmed by the second opinion) | 8 | 15 | 30 | 50 | 100 | 90 % |
| pops per minute in the music (the pops once more, on their own) | 2 | 5 | 10 | 20 | 40 | 10 % |

The side's score is the weighted mean of both scores, and the grade follows from the score bands. Rules:

- **Music only.** Clicks and crackle in pauses and noise relative to the music get their own grades for information
  but do not enter the grade. What matters is what you hear while the music plays. Noise depends heavily on the chain:
  the same silent groove measured −58 dBFS on one chain and −64 dBFS on another.
- **Quiet passages by record size.** The limits for clicks per minute in quiet passages are 50, 100, 150, 250 and 500
  (NM to G) since 1.7.0; before, they were 3, 10, 30, 80 and 200, which gave clean records an alarming single grade,
  although occasional clicks between the tracks are normal even on a new record. They can be set separately for
  7-inch and 12-inch records under *Settings → Grading*: a single has only seconds of quiet groove, so a few clicks
  there already make a high count per minute. The size comes from the Discogs format or is chosen on the record page
  (10-inch records and records of unknown size use the limits for 12-inch). The speed is not used for it, because
  maxi singles run at 45 rpm as well.
- **Weighting 90 / 10.** In loud music, most detected pops are instrument transients. Against the master, 77 % of
  the pops in the music of a loud rock record were music, but only 14 % of the clicks. Equal weighting would let
  drum hits dominate the grade.
- **F only for skips.** Goldmine F means "damaged, skips". A side that plays through ends at G at worst. When the
  stylus jumps back, the side is F with score 0.
- **No grade** when more than 500 samples in the groove are clipped: that is an error of the recording.
- **Mint** is never given, because it needs a visual inspection.
- The **record grade** of a copy is the mean of the grade steps of its sides (latest graded recording per side),
  with half steps rounded towards the worse grade (NM + VG = VG+, NM + VG+ = VG+). One skipping side makes the record F.

**Calibration.** The limits are starting values (`calibrated = false`). They were adjusted so that records judged by
ear landed in the expected grade, and so that dust that no cleaning removes completely does not push a good record
below NM. To calibrate for your chain, measure a few records whose condition you know by ear, adjust `[grading]` in
the configuration and set `calibrated = true`. `weights`, `graded` and `secondary` select which metrics count and
how. When the grading scheme changes, the service regrades all stored analyses at startup from the stored events,
without touching the audio.

## Groove skips

Code: `skips.py`

When the stylus jumps back one groove, exactly one revolution repeats (1.80 s at 33⅓ rpm, 1.33 s at 45 rpm), and it
repeats sample-exact including groove noise, because it is the same groove. Music that repeats (a chorus or a loop)
only sounds the same. Its noise differs.

- **GCC-PHAT** (cross-correlation in which every frequency counts equally, phase only): 0.5 s windows every 0.25 s,
  each compared with the window one and two revolutions earlier (±2 % speed), band 300 Hz–7 kHz, at 16 kHz. A real
  repetition gives a sharp peak near 1. Sustained tones match in only a few bins, so pedal tones and pads do not
  trigger it.
- **The waveform has to be the same too.** The phase transform ignores how loud something is, so one impulse
  counts like half a second of audio. A scratch across the grooves clicks once per revolution, at exactly the
  period of a skip back, and its clicks match each other in every frequency: on scratched records the phase
  measure alone reports skips (scores of 0.4–0.7 at the revolution time). The echo of the neighbouring groove in a
  quiet passage does the same, 30 dB below its original. So for every hit in the music the two excerpts are also
  compared as waveforms (normalised cross-correlation in the same band, for each eighth of the window; an eighth
  only counts at the level of the revolution before, ±3 dB; the median of the eighths is the window's
  agreement). A groove played again reaches 0.97–1.00 in every window of the repeated revolution; a hit
  without one window above 0.7 is no repetition and is not reported at all.
- A **back skip** needs at least three windows with the same waveform, a similarity of at least 0.40 and a period
  of exactly one revolution (±0.6 %), each taken over those windows. Hits with the same waveform that are shorter
  or off the revolution time are reported as *unsure* and usually come from music in strict time.
- Analyses stored by earlier versions are checked once at the next start: the excerpts around their hits are read
  from the audio and judged again (`analysis.recheck_skips`), and the side is graded anew. Without the audio the
  stored hits stay.
- A repetition that lasts until the stylus is lifted is the **end groove**, which is normal. The repetition of the
  run-out groove after the end of the music is never a skip.
- **Forward skips** leave no reliable trace in a single recording and are only found by comparing two recordings of
  the same side.
- Each skip carries its time, position on the side and track, the estimated radius (12" LP, 146 → 65 mm, even
  groove pitch) and the measured speed.

Validation (synthetic): skips found within ±0.4 s, also at +0.8 % speed, with no false alarms on music, pedal
tones, a scratch that clicks every revolution or a groove echo. On recorded sides (some sixty, with 38 reported
skips back that had been listened to): the two real skips keep 5 and 27 windows at 0.97–1.00, the 36 others
(scratches, mostly) never exceed 0.51 in a single window. Limitation: a sample-exact loop in the music that is exactly one revolution long (a bar at about 133 BPM)
looks like a skip. With many repetitions, the app asks you to listen.

## Comparing two recordings

Code: `compare.py`

1. **Coarse alignment** by cross-correlating the level curves (10 ms grid), which gives the start offset.
2. **Fine alignment** in two passes: first 0.3 s windows in a low band give speed and offset. Then the second
   recording is resampled onto the time axis of the first and anchored sample-accurately with 1 s windows. Without
   this resampling, even a 0.2 % speed difference smears the window, and the alignment was 50 ms off in the first
   attempt.
3. **Matching.** Every event of the first recording is mapped into the second and searched within ±4 ms:
   *persistent* (in both), *removed* (only before), *new* (only after). Events outside the common groove range do
   not count.
4. **Skips.** If one recording skips, the mapping shifts by one revolution after that point. This is reported, and
   matches after it are marked uncertain. Skips at the same place in both recordings point to the record itself.

Only recordings of the same side of the same record are compared. If fewer than three anchors are found, the result
is *not comparable* with a reason, and no differences are reported.

Validation (synthetic: second recording 0.2 % faster and started 1.3 s later): offset and speed found exactly,
84 % of scratches classified *persistent* and 77 % of dirt *removed*. The rest is hidden in drum hits, where the
click is not found in both recordings.

## Measuring against the master

Code: `master.py` (engineer mode)

With the digital master of a side, vinyl-check measures what is otherwise only estimated.

| Measurement | Method |
|---|---|
| Alignment | a variant of the comparison alignment: 0.3 s windows every 2 s (100 Hz–1.5 kHz), parabolic peak refinement, robust line fit, mapping smoothed over ±15 s. The 1 s windows of the plain comparison smear at ±0.4 % wow. |
| Polarity | after aligning on magnitude, the sign of the correlation per channel at the anchors; per channel if the mid signal does not match (one inverted channel cancels the mid) |
| Wrong side | if no polarity case matches, the recording is checked against the masters of the other sides |
| Speed | slope of the alignment, minus the turntable's own speed from its alignment = error of cut and pressing |
| Wow per revolution, eccentricity | time offset every 50 ms over the music (0.1 s windows, 150 Hz–4 kHz, outliers rejected). In three 24 s sections, a sinusoid at the revolution frequency (±3 %) plus a quadratic trend is fitted. An off-centre hole changes the groove speed by ±e/r, so the wow grows towards the inside: e ≈ wow × radius (radius estimated from the position on the side). |
| Channels | correlation of mid (L+R) and side (L−R) against the master, 200 Hz–3 kHz; balance against the master |
| Frequency response | third-octave bands per third of the side from loud frames (8192 points), groove noise from quiet passages subtracted, frequency axis corrected for speed, referenced to 1 kHz; side signal separately (a falling side signal in the bass means the bass was cut in mono, falling highs at the end are inner-groove loss) |
| Level per track | 20 Hz high-pass, RMS per track, difference to the master relative to the median |
| Clicks only on vinyl | for each event, the master is resampled (sinc) onto the recording's time axis around the event, a 16-tap FIR is fitted around it (excluding the event) and subtracted. A click or tick is on the vinyl if the remainder is ≥ 12 × the residual floor or ≥ 50 % of the peak remains. A **pop** only counts if ≥ 50 % remains, because at loud transients the tracking distortion leaves a sharp residue. |
| Grade against the master | the same grading, counting only clicks and pops in the music that the master does not explain |
| Pauses | master silent = 45 dB below its 95th percentile for at least 0.4 s. Noise is the mean of the quietest 40 % of 0.1 s blocks, also A-weighted. Pre- and post-echo: the loudest 0.5 s music window next to the pause, against the pause one revolution away (300 Hz–6 kHz), found from \|correlation\| 0.12 at exactly one revolution (±4 ms). |

Calibration (real): on a test pressing, pure music transients had a residual-to-floor ratio of 3.8 (median, 90 %
below 8.9), and reported clicks had 24.

What the master showed about false alarms (real, 1,158 detections on two sides of a loudly mastered rock record):

| Kind (in the music) | Detections | Explained by the master |
|---|---|---|
| pop | 108 | 83 (77 %) |
| click | 113 | 16 (14 %) |
| crackle | 568 | 198 (35 %) |

- The second opinion does not separate these. Even at a network value of 95 % or more, 42 % of pops and clicks were
  music.
- For crackle, the high-frequency peak above its surroundings (2 kHz high-pass, ±30 ms) separates well. From
  20 dB, 4 % were false alarms, at 10–15 dB 48 %, and below 10 dB 75 %.
- Validation (synthetic, `tests/test_master.py`): a pressing with +0.4 % speed, 0.25 mm eccentricity, −3 dB highs,
  one track −1 dB, noise at −62 dBFS, clicks, −30 dB pre-echo, inverted polarity, swapped channels and a wrong side.

Limits: the frequency response against the master includes the turntable (cartridge, phono stage). The reliable
parts are the change across the side and the comparison of copies on the same turntable. The radius used for
eccentricity is estimated.

## Learning

Code: `learning.py`

Every master comparison classifies every detection as *on the vinyl* (real) or *in the master* (music, false alarm).
Manual judgements add to this: *click* is real, *false alarm* is music, and *unsure* is left out. Manual judgements
weigh five times as much as master classifications and take precedence.

- **Model.** One logistic regression per kind (click, crackle, pop) on features the analysis already stores:
  strength, level relative to the recording's music reference, duration, network value, region, both channels and
  the density of detections within ±0.5 s, plus two curvature terms. Pure numpy, trained in fractions of a second.
- **Estimate, don't filter.** Individual detections are not separated reliably enough to drop them. For crackle,
  at best about 80 % of what would be dropped is really music. The probabilities are well calibrated, though, and
  their sum estimates the number of real clicks. Manual judgements count as fixed values (click and unsure 1,
  false alarm 0).
- **Cross-validation per recording.** Each recording with a master is left out once and predicted from the rest. A
  kind is *usable* when its estimate is off by at most 30 % and better than the raw count. That needs at least two
  recordings with a master and at least ten examples per class.

| Kind (music, real: ten recordings of one record with master) | Raw count off by | Estimate off by |
|---|---|---|
| clicks | +15 % | ±4 % |
| crackle | +52 % | ±5 % |
| pops | +208 % | ±23 % |

The estimate appears next to the raw figures (*≈ estimated*, *real?* per detection). The grade uses the raw count by
default. Computing it from the estimate is a setting, best enabled only once records of different genres and
pressings with a master are included. A background thread checks every 30 s for new judgements or master comparisons,
retrains, and recounts analyses made with an older model.

**Starting point from other stations (Vinyl-Mind).** Weights are exchanged in a fixed common scaling per feature
(`FIXED_SCALING`, for feature version 1 exactly the hub's `spec/v1/features.json`; `FIXED_SCALING_V2` for feature
version 2), not in each station's own standardisation, so the same weight means the same everywhere. With a starting
point (an adopted global model or an imported package), the model is fitted in that scaling and the ridge penalty
pulls every coefficient, the intercept included, towards the starting point instead of towards zero, with a strength
of 100 (`PRIOR_L2`, about five hundred master-classified events), as the hub's simulation found best: with a handful
of examples the model stays close to the starting point, with thousands it follows the own data. The cross-check uses
the same starting point, so *usable* still means verified on the station's own recordings. The cross-check also
reports the AUC of the held-out detections. Details:
[architecture](architecture.md#how-a-station-uses-the-global-model), [Vinyl-Mind on the station](vinyl-mind.md).

**Feature version 2: the turntable profile as the zero point (experimental).** Version 1 (the default) relates the
levels to the music reference of each recording. Version 2 (`feature_version = "2"` in the configuration) also takes
the recording's turntable profile as the zero point, so that the weights of different chains mean the same: its chain
noise (stylus up), its reference level (the test record's 1 kHz tone) and its click floor (detections per minute in
the test record's silent groove), the last two from an accepted alignment run. What changes:

| Feature | Version 2 | Why |
|---|---|---|
| density within ±0.5 s | neighbours **minus** those the click floor puts into the window: ln(1 + max(0, n − λ)), λ = floor per second × 1 s | the chain's own hits no longer look like crackle; subtracted, as the grading does with the floor, so a crackling record shows the same excess on a noisy chain as on a quiet one |
| level | relative to the music reference as before, **and** relative to the reference tone (`amp_ref`) | the music reference says how much the music masks a detection; the reference tone adds its physical size, independent of the gain and of how loud the record was cut |
| strength | unchanged, plus how far the detection rises above the chain noise: (level − chain noise) / 10, at most 4 (`chain_margin`) | the detector's strength is the peak over its local noise level, which never falls below the chain noise, so it is already relative to that noise; what it cannot tell is whether a detection sits near the level the chain itself produces. Beyond 40 dB the chain plays no role |
| second opinion, region, channels, duration | unchanged | independent of the chain |

The profile stores how many hits the chain produces, not how strong they are, so the click floor (a rate) can only
normalise the density. Features that are constant on most profiles are centred at that value in the common scaling
(`chain_margin` at 4, the second opinion's "missing" at 1): a weight that did not vary is left out of Vinyl-Mind's
average, which is only exact if the feature sat at its centre. Where the profile lacks a value (no profile, not
measured, not accepted), the feature falls back to a value without profile information (reference tone 5 dB above the
music reference, no floor, `chain_margin` 4) and the recording is flagged: it still counts locally, but never in a
contribution, and a profile without a measured zero point has nothing to contribute. The zero point is read from the
profile as it is now, so a newly accepted run applies to the profile's older recordings too.

**Evaluation.** `tools/eval_features.py synthetic` plays the same synthetic records through three simulated chains (a
budget USB turntable with hiss and many hits of its own, a mid-range deck behind an interface, an aligned high-end
chain), measures each profile as a station does, analyses every side and judges each detection as a master comparison
would (the chain's own hits count as real: they are not in the master). It compares both versions by the local
cross-check, one model over all chains, weights of one chain applied to another, the averaged weights of the other
chains (as a hub would combine them), and the similarity of the weights. Twelve one-minute records per chain, three
seeds, means:

| Estimate error, version 1 → 2 | Clicks | Crackle | Pops |
|---|---|---|---|
| raw count (for comparison) | 1.42 | 2.16 | 3.05 |
| local cross-check (mean of the chains) | 0.049 → 0.045 | 0.177 → 0.181 | 0.152 → 0.152 |
| one model over all three chains | 0.051 → 0.045 | 0.241 → 0.219 | 0.165 → 0.143 |
| weights of one chain on another (mean of 6) | 0.062 → 0.058 | 0.446 → 0.418 | 0.314 → 0.293 |
| averaged weights of the other chains | 0.054 → 0.050 | 0.468 → 0.441 | 0.314 → 0.293 |
| cosine of two chains' weights (higher = more alike) | 0.93 → 0.92 | 0.58 → 0.53 | 0.91 → 0.81 |

The cosines are taken in the shared scaling (for version 1 the hub's `spec/v1/features.json`) and depend on it; the
estimate errors came out the same as with the station's earlier draft scaling, since a change of scaling changes
every chain's weights the same way.

Version 2 is slightly better wherever weights cross chains (by 6–13 %) and not worse on each chain's own recordings,
but below a clear gain (0.02 and 15 %), and for clicks and crackle the sign changes between seeds. It does not make
the weights of different chains more alike. The reasons: gain and reference differences, which a profile-relative
level would remove, are already removed by version 1's music reference (a per-profile offset only moves the
intercept); the largest transfer errors come from what the profile does not describe: the share of real detections
differs per chain (55–63 % on the budget chain, 29–37 % on the high-end chain, because the chain's own hits count as
real for a master comparison), and the cartridge's roll-off turns music transients into clicks instead of pops; and
`chain_margin` only varies on the noisy chain. A first round with the centre of `chain_margin` at 3 instead of its
saturation made the averaged click model several times worse (0.05 → 0.21), which is why constant features are now
centred where they sit. Version 1 stays the default; real stations with several measured profiles decide.

`tools/eval_features.py real <copy of vinyl-check.sqlite>` computes the same on a station database, read-only, for
the profiles with a complete zero point.

## Technical data, spectrogram, analyzer

**Technical data** (`technical.py`), computed only over the groove and blockwise so that a 30-minute side fits in
little memory: peak per channel, true peak (4× oversampled), RMS, crest factor, loudness per ITU-R BS.1770-4
(K-weighting, 400 ms blocks, absolute and relative gate; a −20 dBFS sine on both channels reads −20.7 LUFS), DC
offset, correlation and stereo width in the music, tonal balance in five bands and spectral centroid, rumble and
mains hum (50/100 Hz prominence) in quiet passages, noise, chain noise, clipping with position, speed from the
profile, and recording format.

**Spectrogram** (`spectro.py`): time against log frequency (20 Hz–16 kHz) as an 8-bit image, computed directly at
the display size and read blockwise. The overview of the whole side (1600 × 160) is computed after the analysis and
stored in the database, so it stays available after the audio has been deleted. Images are computed with a 100 dB
range and displayed with 80 dB. Because the image is linear in dB, a stored image can be rescaled to another
recording's colour scale exactly. Comparisons use this to show both recordings with the same scale.

**Analyzer:** 31 third-octave bands per ISO 266, band power summed, full scale = 0 dB, with ballistics (instant
attack, 15 dB/s release, 6 dB/s peak hold). On the pink-noise band of the test record it reads flat within ±1 dB
from 250 Hz to 8 kHz.

## Turntable alignment with a test record

Code: `alignment.py`, `measure.py`

### Finding the bands

The test record is recorded side by side like a normal record. The analysis splits the recording into bands **by
the signal**, because band lengths are printed on no sleeve:

1. A 0.1 s grid with power of L, R, mid and side, peak frequency and tonality.
2. Active means a level (from 30 Hz up) at most 40 dB below the loudest band. Warp signals at 10–17 Hz do not count.
   Falling sweeps (bass, resonance down to 10 Hz) are followed below 30 Hz along their frequency trajectory.
3. Active sections are further split at changes of the channel image and at frequency jumps (not within sweeps).
   Noise bands are not split by channel image, because warps tilt it at times.
4. A pause of at least 30 s that is not an end groove is the silent groove. "Stylus up" at the start or end counts
   only if it is at least 8 dB quieter than the pauses between bands.
5. **Classification:** tone, sweep (Spearman correlation > 0.9 over at least half an octave), level ramp (more than
   4 dB rise), two-tone, noise. Channel image: lateral (L = R), vertical (L = −R), left or right only (more than
   12 dB difference).
6. **Assignment** by these features, not by position, following the band layout of the Analogue Productions
   AAPT 1. Spoken announcements between bands end up as *not assigned*. Other test records are recognised as far as
   their bands are of the same kinds (catalogue in `testrecords.py`, list in the
   [setup guide](setup-guide.md#test-record)).

### Measurements

| Side | Band | Measurement | Default target |
|---|---|---|---|
| 1 | 1 kHz lateral, 0 dB | channel balance L − R, reference level for level calibration | ±1 dB |
| 1 | 1 kHz left only / right only | crosstalk in each direction, their difference = azimuth | ≤ −25 dB; difference ≤ 3 dB |
| 1 | 1 kHz and 10 kHz at −20 dB | high frequencies, 10 kHz against 1 kHz | ±2 dB |
| 1 | sweeps 1 → 20 kHz (−20 dB) and 1 kHz → 20 Hz (0 dB) | frequency response per channel, window matched to the instantaneous frequency. Highs are evaluated up to 16 kHz: the 18 kHz step was 8–10 dB lower on the pressing measured, on every turntable. | ±2 dB |
| 1 | 100 Hz, 0 dB | bass against 1 kHz (RIAA accuracy) | ±1 dB |
| 1 | 60 Hz + 4 kHz (4:1) | intermodulation per SMPTE, the median over 2 s blocks → VTA, lowest value wins | ≤ 3 % |
| 1 | 3150 Hz | speed, weighted wow & flutter (IEC 60386, 2σ = not exceeded 95 % of the time, AES6), unweighted 2σ, weighted wow (0.5–6 Hz) and flutter (6–100 Hz) apart, eccentricity (once per revolution), drive without eccentricity | ±0.5 %; ≤ 0.1 % |
| 2 | 315 Hz ramp, 0 → +12 dB | distortion per channel over level → **anti-skating** and **tracking reserve** | both clean up to +12 dB, or both break up together |
| 2 | pink noise, lateral and vertical | broadband balance only | — |
| 2 | 1 kHz vertical | mono cancellation (L+R against L−R) | ≤ −20 dB |
| 2 | sweep 1 kHz → 10 Hz vertical (−20 dB) | **arm/cartridge resonance**: second-order high-pass model, grid search over f0 and Q | 8–12 Hz |
| 2 | silent groove | rumble 20–100 Hz (unweighted, relative to the reference, mains hum removed and reported separately), low-frequency peak (warps), noise (A-weighted), discrete lines, click floor | ≤ −55 dB |

**Anti-skating.** The ramp is measured from the start of the tone, excluding the touch-down. For each channel, the
break-up point is the first level at which the distortion of the harmonics (THD, not THD+N, so hum and noise do not
count) stays above 3 % for three grid steps, or rises 6 dB above the trend of the lower half of the ramp (and above
1 %). Tracking distortion grows with amplitude, so the trend must rise by at least 1 dB per dB. Left first means too
much anti-skating (the stylus leans on the outer, right wall). Right first means too little. Both within 1 dB means
the anti-skating is balanced, and if the reserve is then still limited, the tracking force is the next suspect.
Levels are relative to the start of the ramp in each channel, so gain and balance do not matter.

**Building blocks** (`measure.py`): 4-term Blackman-Harris spectra (side lobes −92 dB, distortion measurable down to
about 0.003 %), levels as sine amplitude relative to full scale (0 dB = full-scale sine, as in AES17), THD
(harmonics 2–9) and THD+N (everything except the fundamental, 20 Hz–20 kHz), instantaneous frequency from the
analytic signal.

**Targets** are evaluated when a finding is displayed, against the chosen target preset, not at analysis time. The
anti-skating judgement itself (break-up per channel) uses the analysis parameter `thd_limit_pct`.

### Validation

- **Synthetic** (a simulated AAPT 1 with built-in errors, `synth.make_test_side`): balance ±0.1 dB, crosstalk
  ±0.5 dB, speed ±0.02 %, eccentricity and drive variation ±0.01 %, IMD ±0.2 %, resonance ±0.5 Hz and Q ±0.3 at 7,
  11 and 14 Hz, anti-skating direction correct in all four cases, break-up 0–2 dB above the built-in limit.
- **Real:** all 16 bands of the AAPT 1 recognised on different turntables. Speed, high-frequency sweep, balance, IMD
  and bass repeat within ±0.1 dB or ±0.001 % between runs. An azimuth correction between two runs showed up as the
  expected change in crosstalk asymmetry (3.3 → 1.2 dB).

**Rumble** is measured unweighted from 20 to 100 Hz relative to the reference tone. Lab figures are usually
DIN-B weighted and cannot be compared directly. The default target of −55 dB is strict for this method, so use a
target preset that suits your drive.

### Test records and the verdict

Code: `testrecords.py`, `onboarding.py`

The catalogue lists per test record the checks whose bands it has, per side, and how far that is known: *verified*
(the AAPT 1, checked on recordings), *partly recognised* (band kinds from the publisher's track list) or *not
measurable*. A record without a 1 kHz tone on both channels at a reference level cannot set a turntable's reference;
accepting is refused. Records described by the user are kept in the settings with the kinds of bands ticked.

Before a run is accepted, its findings (judged against the profile's targets) are weighed:

- **must**: input level, anti-skating, tracking headroom, speed. These change what the record check counts
  (clipping, the pop threshold, distortion from mistracking, skip detection).
- **should**: balance, crosstalk in both directions and their difference, weighted wow & flutter, arm resonance,
  intermodulation.
- **note**: everything else (frequency response, 100 Hz against 1 kHz, rumble, mono cancellation, click floor). With
  a fixed-level profile the input level is a note too.

A *bad* must or should figure means *adjust*; a must figure the verified record should have yielded but did not means
*record a side again*; any must or should figure at *check*, or a missing should figure, means *good enough*;
otherwise *ready*. No chain noise or no reference tone means *not complete*, which cannot be accepted. Each figure
that is not ok names a guide (the steps are texts of the web catalog `guides`); an antiskating finding with both
channels breaking up together points to the tracking force instead.

## Known limitations

- **Grade limits are starting values**, set from a limited number of records judged by ear. Calibrate them for your
  chain.
- **Loud music.** About 10 % of clicks in loud music are missed, and some loud instrument transients are reported as
  pops. The master comparison, your judgements and the learned estimate address this.
- **Detector against the ear.** In one calibration on a test pressing, an audible click reported by the mastering
  engineer was found only weakly and only on one of five copies. Such cases are calibration points for the detector.
- **Live albums.** Quiet passages contain audience and hall, so noise relative to the music is not meaningful. This
  is one reason noise is not part of the grade.
- **Skips** in sample-exact loops one revolution long can be false alarms.
- **Radius estimates** assume a 12" LP with even groove pitch.
- **Alignment** is verified for the AAPT 1 band layout at 33⅓ rpm. Other catalogued records are recognised by band
  kind, not yet checked on recordings. Not recognised yet: tracking bands in steps, 300 and 333 Hz tracking tones,
  sweeps on one channel, 3000 Hz speed tones, bands between locked grooves. The reference level is taken as it is,
  without correcting for the reference velocity of a record (AAPT 1 and Unitra WT-2: 7 cm/s; Clearaudio smart test
  vinyl: 8 cm/s). Tracking distortion over the radius and lateral resonance need further test records.

---

ASIO is a trademark of Steinberg Media Technologies GmbH, registered in Europe and other countries.
