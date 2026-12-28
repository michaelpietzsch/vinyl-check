"""Limits for clicks in quiet passages: milder defaults, separate for 7-inch and 12-inch records, set in the
interface; the size of a record comes from its Discogs format or is chosen for it."""

import json
import sqlite3
from dataclasses import replace

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from test_discogs import FakeApi
from test_web import SR, _record
from vinylcheck import analysis, discogs, grading, i18n, synth
from vinylcheck.config import Config, load
from vinylcheck.db import DB
from vinylcheck.web import create_app

QUIET = "clicks_quiet_per_min"
OLD = [3, 10, 30, 80, 200]
NEW = [50, 100, 150, 250, 500]
CLEAN = {"clicks_music_per_min": 1.0, "pops_per_min": 0.0, "ticks_quiet_per_min": 0.0}


def quiet_grade(value, cfg=grading.GradingConfig()):
    return grading.grade({**CLEAN, QUIET: value}, cfg)["per_metric"][QUIET]["grade"]


def _cfg(tmp_path, **kw):
    return replace(Config(), data_dir=tmp_path / "data", state_dir=tmp_path / "state", min_free_gb=0.0, **kw)


@pytest.fixture(scope="module")
def wav(tmp_path_factory):
    audio, _ = synth.make_side(duration_s=40, seed=5, clicks_per_min=30)
    p = tmp_path_factory.mktemp("side") / "side.wav"
    sf.write(p, audio, SR, subtype="PCM_16")
    return p


def test_default_limits_and_their_edges():
    assert [quiet_grade(v) for v in (0, 50, 50.1, 100, 101, 150, 151, 250, 251, 500, 501)] == [
        "NM", "NM", "VG+", "VG+", "VG", "VG", "G+", "G+", "G", "G", "F"]
    assert grading.quiet_limits(grading.GradingConfig()) == {"7": NEW, "12": NEW}
    # information only: the count in quiet passages does not move the grade or the score
    a, b = (grading.grade({**CLEAN, QUIET: v}) for v in (0, 5000))
    assert (a["grade"], a["score"]) == (b["grade"], b["score"]) and a["grade"] == "NM"


def test_the_size_selects_the_limits_and_nothing_else():
    cfg = grading.with_quiet_limits(grading.GradingConfig(), {"12": OLD, "7": NEW})
    seven, twelve = grading.for_size(cfg, "7"), grading.for_size(cfg, "12")
    assert quiet_grade(40, seven) == "NM" and quiet_grade(40, twelve) == "G+" == quiet_grade(40, grading.for_size(cfg, None))
    assert replace(seven, clicks_quiet_per_min=()) == replace(twelve, clicks_quiet_per_min=())
    # where the configuration counts quiet passages, the size decides about the grade as well
    m = {**CLEAN, QUIET: 40}
    grades = [grading.grade(m, replace(c, secondary=(QUIET,)))["grade"] for c in (seven, twelve)]
    assert grades == ["NM", "VG+"]
    # every figure carries the limits it was graded with
    assert grading.grade(m, seven)["per_metric"][QUIET]["limits"] == NEW
    assert grading.grade(m, twelve)["per_metric"][QUIET]["limits"] == OLD
    # without limits of their own, 7-inch records follow the others
    assert grading.for_size(replace(grading.GradingConfig(), clicks_quiet_per_min=(1, 2, 3, 4, 5)), "7").clicks_quiet_per_min == (1, 2, 3, 4, 5)


@pytest.mark.parametrize("bad, key", [
    ([1, 2, 3, 4], "five"), ([1, 2, 3, 4, 5, 6], "five"), (None, "five"), ("12345", "five"), ([1, 2, 3, 4, "x"], "five"),
    ([1, 2, None, 4, 5], "five"), ([True, 2, 3, 4, 5], "five"), ([1, 2, 2, 4, 5], "ascending"), ([5, 4, 3, 2, 1], "ascending"),
    ([-1, 2, 3, 4, 5], "range"), ([1, 2, 3, 4, 10001], "range"), ([1, 2, 3, 4, float("nan")], "range"),
    ([1, 2, 3, 4, float("inf")], "range")])
def test_limits_that_make_no_scale_are_refused(bad, key):
    with pytest.raises(ValueError) as e:
        grading.with_quiet_limits(grading.GradingConfig(), {"12": NEW, "7": bad})
    assert set(e.value.args[0]) == {"7"} and e.value.args[0]["7"]["$t"] == f"grading.limits_{key}"


def test_size_from_the_discogs_format():
    real = discogs.format_text([{"name": "Vinyl", "qty": "1", "descriptions": ['7"', "45 RPM", "Single"]}])
    assert real == 'Vinyl (7", 45 RPM, Single)' and discogs.format_size(real) == "7"
    for text, size in (('Vinyl (12", 45 RPM, Maxi-Single)', "12"), ("Vinyl (LP, Album)", "12"), ('Shellac (10", 78 RPM)', "12"),
                       ('Vinyl (LP, Album), Vinyl (7", Single)', "12"), ("Vinyl (45 RPM, Single)", None), ("CD (Album)", None),
                       ("", None), (None, None)):
        assert discogs.format_size(text) == size, text
    fmt = 'Vinyl (7", Single)'
    assert analysis.record_size({"discogs_format": fmt}) == {"size": "7", "source": "discogs"}
    assert analysis.record_size({"discogs_format": fmt, "size": "12"}) == {"size": "12", "source": "record"}
    assert analysis.record_size({"discogs_format": fmt, "size": "auto"}) == {"size": "7", "source": "discogs"}
    assert analysis.record_size(None) == analysis.record_size({}) == {"size": None, "source": "default"}


def test_setting_the_limits_grades_everything_again(tmp_path, wav):
    """The whole way: a fresh analysis, the size of the record, other limits, a verdict, what-if and a restart."""
    kw = dict(fake_source=str(wav), fake_speed=200.0)
    with TestClient(create_app(_cfg(tmp_path, **kw))) as c:
        single, album = (c.post("/api/records", json={"artist": "A", "title": t}).json()["id"] for t in ("Single", "Album"))
        assert c.patch(f"/api/records/{single}", json={"size": "7"}).json()["size_effective"] == {"size": "7", "source": "record"}
        assert c.patch(f"/api/records/{single}", json={"size": "8"}).status_code == 422
        ids = {s: _record(c, r, "before")["id"] for s, r in (("7", single), ("12", album))}

        def per(rec_id):
            return c.get(f"/api/recordings/{rec_id}").json()["analysis"]["grading"]

        first = {s: per(i) for s, i in ids.items()}
        value = first["7"]["per_metric"][QUIET]["value"]
        assert value > 0 and first["7"]["per_metric"][QUIET]["limits"] == NEW == first["12"]["per_metric"][QUIET]["limits"]
        g = c.get("/api/grading/quiet-limits").json()
        assert g["values"] == g["defaults"] == {"7": NEW, "12": NEW} and g["grades"] == ["NM", "VG+", "VG", "G+", "G"]

        strict = [round(value * f, 3) for f in (0.1, 0.2, 0.3, 0.4, 0.5)]                # this side is above all of them
        loose = [round(value * f, 3) for f in (2, 3, 4, 5, 6)]                           # … and below all of these
        r = c.put("/api/grading/quiet-limits", json={"12": strict, "7": loose})
        assert r.status_code == 200 and r.json()["regraded"] == 2 and r.json()["values"] == {"12": strict, "7": loose}
        assert per(ids["7"])["per_metric"][QUIET]["grade"] == "NM" and per(ids["12"])["per_metric"][QUIET]["grade"] == "F"
        assert {s: (per(i)["grade"], per(i)["score"]) for s, i in ids.items()} == {
            s: (x["grade"], x["score"]) for s, x in first.items()}                        # information only
        assert c.put("/api/grading/quiet-limits", json={"12": strict, "7": loose}).json()["regraded"] == 0

        # a fresh analysis, a verdict and what-if use the same limits as the recount
        rec7 = ids["7"]
        assert c.post(f"/api/recordings/{rec7}/whatif", json={}).json()["per_metric"][QUIET]["grade"] == "NM"
        assert c.post(f"/api/recordings/{ids['12']}/whatif", json={}).json()["per_metric"][QUIET]["grade"] == "F"
        again = {s: _record(c, r, "after") for s, r in (("7", single), ("12", album))}
        for s, x in again.items():
            fresh = x["analysis"]["grading"]
            c.post("/api/analyses/regrade")
            assert per(x["id"]) == fresh, s

        # bad input: named per size, nothing changes
        bad = c.put("/api/grading/quiet-limits", json={"12": [1, 2, 3, 4], "7": [5, 4, 3, 2, 1]})
        assert bad.status_code == 422 and bad.json()["detail"]["fields"] == {
            "12": "five numbers expected (NM, VG+, VG, G+, G)", "7": "each limit must be larger than the one before"}
        assert c.get("/api/grading/quiet-limits").json()["values"] == {"12": strict, "7": loose}

        # the other size, other limits
        assert c.patch(f"/api/records/{single}", json={"size": "auto"}).json()["size_effective"]["size"] is None
        assert per(rec7)["per_metric"][QUIET]["grade"] == "F"
        c.patch(f"/api/records/{single}", json={"size": "7"})
        assert per(rec7)["per_metric"][QUIET]["grade"] == "NM"
    with TestClient(create_app(_cfg(tmp_path, **kw))) as c:                               # restart: they are kept
        assert c.get("/api/status").json()["grading"]["quiet_limits"] == {"12": strict, "7": loose}
        r = c.delete("/api/grading/quiet-limits").json()
        assert r["regraded"] == 4 and r["values"] == {"7": NEW, "12": NEW}
        assert c.get("/api/status").json()["grading_limits"][QUIET] == NEW
    with TestClient(create_app(_cfg(tmp_path, **kw))) as c:
        assert c.get("/api/grading/quiet-limits").json()["values"] == {"7": NEW, "12": NEW}


def test_the_clipping_limit_of_the_settings_survives_a_recount(tmp_path, wav):
    with TestClient(create_app(_cfg(tmp_path, fake_source=str(wav), fake_speed=200.0))) as c:
        rid = c.post("/api/records", json={"artist": "A", "title": "B"}).json()["id"]
        rec = _record(c, rid, "before")["id"]
        st, db = c.app.state, c.app.state.db
        a = db.recording(rec)["analysis"]
        db.update_analysis(rec, {**a["metrics"], "clip_in_groove": 700}, a["grading"], a["warnings"])
        assert st.cfg.clip_max_samples == 500
        c.post("/api/analyses/regrade")
        assert db.recording(rec)["analysis"]["grading"]["grade"] is None                  # 700 > 500: no grade
        db.set_master_check(rec, status="done", result={
            "ok": True, "clicks": {"vinyl_music_per_min": 1.0, "vinyl_pops_music_per_min": 0.0}})

        def against_master():
            return c.get(f"/api/recordings/{rec}/master").json()["grading_master"]["grade"]
        assert against_master() is None
        c.put("/api/settings", json={"clip_max_samples": 1000})
        c.post("/api/analyses/regrade")
        assert db.recording(rec)["analysis"]["grading"]["grade"] is not None
        assert against_master() == "NM"


def test_the_first_start_regrades_and_an_old_database_gets_the_columns(tmp_path, wav):
    kw = dict(fake_source=str(wav), fake_speed=200.0)
    with TestClient(create_app(_cfg(tmp_path, **kw))) as c:
        rid = c.post("/api/records", json={"artist": "A", "title": "B"}).json()["id"]
        rec = _record(c, rid, "before")["id"]
        now = c.get(f"/api/recordings/{rec}").json()["analysis"]["grading"]
    path = tmp_path / "state" / "vinyl-check.sqlite"
    old = json.loads(json.dumps(now))
    old["per_metric"][QUIET].update(grade="G")
    old["per_metric"][QUIET].pop("limits")
    con = sqlite3.connect(path)                                                          # as 1.6.1 left it
    for col in ("size", "discogs_format"):
        con.execute(f"ALTER TABLE records DROP COLUMN {col}")
    con.execute("UPDATE analyses SET grading = ? WHERE recording_id = ?", (json.dumps(old), rec))
    con.execute("UPDATE settings SET value = '6' WHERE key = 'grading_version'")
    con.commit(); con.close()
    with TestClient(create_app(_cfg(tmp_path, **kw))) as c:
        assert c.get(f"/api/recordings/{rec}").json()["analysis"]["grading"] == now
        assert c.get(f"/api/records/{rid}").json()["size_effective"] == {"size": None, "source": "default"}
        assert c.app.state.db.setting("grading_version") == str(grading.VERSION)
    assert {"size", "discogs_format"} <= {r[1] for r in DB(path).conn.execute("PRAGMA table_info(records)")}


def test_the_size_of_records_from_discogs(tmp_path, monkeypatch):
    """New records take the format from the synced collection, older ones get it with the next sync, others from the
    release itself (asked once); fetching the release again brings a corrected one."""
    formats = {777: [{"name": "Vinyl", "descriptions": ['7"', "45 RPM", "Single"]}],
               4242: [{"name": "Vinyl", "descriptions": ['7"']}]}

    class Api(FakeApi):
        asked = 0

        def items(self):
            out = super().items()
            for it in out:
                bi = it["basic_information"]
                bi["formats"] = formats.get(bi["id"], bi["formats"])
            return out

        def __call__(self, req, timeout=0, context=None):
            r = super().__call__(req, timeout, context)
            if "/releases/" not in req.full_url or "/collection/" in req.full_url:
                return r
            d = json.loads(r.read())
            Api.asked += 1
            return type(r)(json.dumps({**d, "formats": formats.get(d["id"], [])}).encode())

    monkeypatch.setattr(discogs.urllib.request, "urlopen", Api())
    (tmp_path / "state").mkdir(parents=True)
    with TestClient(create_app(_cfg(tmp_path, discogs_token="tok123", discogs_username="testuser"))) as c:
        c.post("/api/discogs/sync")

        def add(rel):
            return c.post("/api/records", json={"artist": "X", "title": "Y", "discogs_release_id": rel}).json()["id"]

        def size(rid):
            return c.get(f"/api/records/{rid}").json()["size_effective"]

        single, album, other = add(777), add(5605854), add(4242)
        assert size(single) == {"size": "7", "source": "discogs"} and size(album) == {"size": "12", "source": "discogs"}
        assert size(other) == {"size": "7", "source": "discogs"}
        n = Api.asked
        assert size(other)["size"] == "7" and Api.asked == n                              # kept on the record
        # a record from before 1.7.0: the format arrives with the next sync, before anybody opens it
        db = c.app.state.db
        db.update_record(single, discogs_format=None)
        c.post("/api/discogs/sync")
        assert db.record(single)["discogs_format"] == 'Vinyl (7", 45 RPM, Single)'
        formats[777] = [{"name": "Vinyl", "descriptions": ['12"', "45 RPM"]}]             # corrected on Discogs
        assert c.post(f"/api/records/{single}/discogs-refresh").json()["size_effective"] == {"size": "12", "source": "discogs"}


def test_limits_in_the_configuration_file(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text("[grading]\nclicks_quiet_per_min = [3, 10, 30, 80, 200]\nclicks_quiet_per_min_7in = [50, 100, 150, 250, 500]\n")
    cfg = replace(load(str(f)), data_dir=tmp_path / "data", state_dir=tmp_path / "state", min_free_gb=0.0)
    with TestClient(create_app(cfg)) as c:
        g = c.get("/api/grading/quiet-limits").json()
        assert g["defaults"] == g["values"] == {"12": OLD, "7": NEW}
        c.app.state.db.set_setting("grading_quiet_limits", '{"12": [5, 4]}')              # damaged: the configured ones
    with TestClient(create_app(cfg)) as c:
        assert c.get("/api/grading/quiet-limits").json()["values"] == {"12": OLD, "7": NEW}


def test_a_configuration_that_counts_quiet_passages_keeps_doing_so(tmp_path):
    """`secondary` in the configuration file: clicks and crackle in quiet passages lower the grade, together by one step
    at most, with the limits for the size of the record; limits set in the interface leave that choice alone."""
    f = tmp_path / "config.toml"
    f.write_text('[grading]\nsecondary = ["clicks_quiet_per_min", "ticks_quiet_per_min"]\n')
    cfg = replace(load(str(f)), data_dir=tmp_path / "data", state_dir=tmp_path / "state", min_free_gb=0.0)

    with TestClient(create_app(cfg)) as c:
        def overall(clicks, crackle=0.0, size=None):
            now = c.app.state.cfg
            m = {**CLEAN, QUIET: clicks, "ticks_quiet_per_min": crackle}
            return grading.grade(m, analysis.record_grading({"size": size}, now.grading, now.clip_max_samples))["grade"]

        assert c.get("/api/status").json()["grading"]["secondary"] == [QUIET, "ticks_quiet_per_min"]
        assert [overall(v) for v in (45, 100, 120, 5000)] == ["NM", "NM", "VG+", "VG+"]    # from two steps worse on
        assert overall(0, 5000) == "VG+" == overall(5000, 5000)                       # both: still one step
        c.put("/api/grading/quiet-limits", json={"12": OLD, "7": NEW})
        assert overall(45, size="12") == "VG+" and overall(45, size="7") == "NM"
        assert list(c.app.state.cfg.grading.secondary) == [QUIET, "ticks_quiet_per_min"]


def test_what_the_interface_says_about_the_grade_is_true():
    """The grade is a weighted mean and quiet passages are information only (test above): no text may say that the
    worst single grade decides or that pauses cost a step without a condition."""
    for lang in ("en", "de"):
        web = i18n.catalog(lang, web=True)
        assert "overall_is_worst" not in " ".join(web) and "{side}" in web["grade.scale_hint"] and "{pauses}" in web["grade.scale_hint"]
