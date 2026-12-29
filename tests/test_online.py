"""New sets, extra languages and the showcase check, without going online."""
import copy
import hashlib
import io
import json
import urllib.error
from pathlib import Path

import pytest

from zzz_inventory_scanner import catalog, languages, showcase, updates
from zzz_inventory_scanner.models import RawPanel, Record
from zzz_inventory_scanner.validation import validate

SAMPLE = json.loads((Path(__file__).parent / "fixtures/showcase.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    for module in (languages, updates):
        monkeypatch.setattr(module, "home", lambda: tmp_path)
    saved = copy.deepcopy((catalog.SETS, catalog.SUITS, catalog.LANGUAGES))
    showcase._kept.clear()
    yield
    for live, old in zip((catalog.SETS, catalog.SUITS, catalog.LANGUAGES), saved):
        live.clear()
        live.update(old)
    catalog.use_language("en")


# -- languages
@pytest.mark.parametrize("code", catalog.LANGUAGES)
def test_every_name_is_unique_in_every_language(code):
    catalog.use_language(code)
    for name, shown in catalog.LANGUAGES[code]["sets"].items():
        assert catalog.match_set(shown) == (name, 0)
    for name, shown in catalog.LANGUAGES[code]["labels"].items():
        assert catalog.match_label(shown) == (name, 0)


def test_accents_do_not_matter():
    catalog.use_language("fr")
    assert catalog.match_label("Recuperation d'energie")[0] == "Energy Regen"


def test_dropped_letters_are_fine_for_stats_but_not_for_sets():
    catalog.use_language("vi")
    assert catalog.match_label("T L Bao Kích")[0] == "CRIT Rate"
    assert catalog.match_label("T L")[0] is None
    assert catalog.match_set("Metal Cc Da")[0] is None
    catalog.use_language("en")
    assert catalog.match_label("Anomly Prfcncy")[0] is None


@pytest.fixture
def tiny_model(monkeypatch):
    data = b"a small model" * 100
    monkeypatch.setitem(languages.MODELS, "eslav", (len(data), hashlib.sha256(data).hexdigest()))
    return data


def test_model_is_fetched_once(tiny_model, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(languages.urllib.request, "urlopen", lambda *_, **__: calls.append(1) or io.BytesIO(tiny_model))
    assert languages.ready("de") and not languages.ready("ru")
    seen = []
    languages.fetch_model("ru", seen.append)
    languages.fetch_model("ru")
    assert calls == [1] and seen[-1] == 100 and languages.ready("ru")
    assert (tmp_path / "models/eslav.onnx").read_bytes() == tiny_model


@pytest.mark.parametrize("damage", [lambda d: d[:-1], lambda d: d + b"x", lambda d: b"X" + d[1:]])
def test_wrong_download_is_thrown_away(tiny_model, monkeypatch, tmp_path, damage):
    monkeypatch.setattr(languages.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(damage(tiny_model)))
    with pytest.raises(languages.ModelError):
        languages.fetch_model("ru")
    assert not (tmp_path / "models").exists()


# -- new sets
def online(monkeypatch, known="'AstralVoice'"):
    suits = {number: {"Name": f"s{number}"} for number in [*catalog.SUITS, "39900"]}
    texts = {"en": {"s39900": "Neon\xa0Tide & Co"}, "de": {"s39900": "Neonflut"}}

    def get(url, limit=0):
        if "equipments" in url:
            return json.dumps({"Suits": suits}).encode()
        return json.dumps(texts).encode() if "locs" in url else known.encode()

    monkeypatch.setattr(updates, "_get", get)


def test_new_set_is_reported_but_not_added(monkeypatch):
    online(monkeypatch)
    [entry] = updates.find_new_sets()
    assert (entry["name"], entry["key"], entry["confirmed"]) == ("Neon Tide & Co", "NeonTideCo", False)
    assert catalog.match_set("Neon Tide & Co")[0] is None
    online(monkeypatch, known="'NeonTideCo'")
    assert updates.find_new_sets()[0]["confirmed"]


def test_accepted_set_is_known_from_then_on(monkeypatch):
    online(monkeypatch)
    updates.keep_set(updates.find_new_sets()[0])
    assert catalog.SETS["Neon Tide & Co"] == "NeonTideCo" and not updates.find_new_sets()
    catalog.use_language("de")
    assert catalog.match_set("Neonflut")[0] == "Neon Tide & Co"
    del catalog.SETS["Neon Tide & Co"], catalog.SUITS["39900"]
    updates.load_added_sets()
    assert catalog.SETS["Neon Tide & Co"] == "NeonTideCo"


def test_set_check_survives_nonsense(monkeypatch):
    monkeypatch.setattr(updates, "_get", lambda *_: b"<html>")
    assert updates.find_new_sets() == []


# -- showcase
def test_real_showcase_gives_possible_discs():
    worn = showcase.discs(SAMPLE)
    assert len(worn) == 30 and {a for a, _ in worn} >= {"Miyabi"}
    assert all(validate(disc) == [] for _, disc in worn)


def scan_of(worn):
    return [Record(i, 0, i, RawPanel(), copy.deepcopy(disc), image=str(i)) for i, (_, disc) in enumerate(worn)]


def test_comparison_sorts_the_discs():
    worn = [w for w in showcase.discs(SAMPLE) if (w[1].rarity, w[1].level) == ("S", 15)]
    records = scan_of(worn)
    result = showcase.compare(records, worn, True)
    assert len(result["same"]) == len(worn) and not result["different"] and not result["missing"]
    records[3].disc.substats[0].rolls += 1
    del records[5]
    result = showcase.compare(records, worn, True)
    assert len(result["same"]) == len(worn) - 2
    assert [d[2].index for d in result["different"]] == [3] and result["missing"] == [worn[5]]


def test_lower_discs_are_left_out_like_in_the_scan():
    worn = showcase.discs(SAMPLE)
    lower = sum((d.rarity, d.level) != ("S", 15) for _, d in worn)
    assert lower and showcase.compare([], worn, True)["skipped"] == lower
    assert showcase.compare([], worn, False)["skipped"] == 0


def test_requests_are_not_repeated_too_soon(monkeypatch):
    calls = []

    def answer(request, timeout):
        calls.append(request)
        return io.BytesIO(json.dumps(SAMPLE).encode())

    monkeypatch.setattr(showcase.urllib.request, "urlopen", answer)
    showcase.fetch("1300025292")
    showcase.fetch("1300025292")
    assert len(calls) == 1 and "zzz-disc-scanner" in calls[0].get_header("User-agent")


@pytest.mark.parametrize("uid", ["", "12", "13000252921", "1300025292/../x"])
def test_only_uids_are_sent(uid, monkeypatch):
    monkeypatch.setattr(showcase.urllib.request, "urlopen", lambda *_, **__: pytest.fail("sent"))
    with pytest.raises(showcase.ShowcaseError):
        showcase.fetch(uid)


def test_unknown_player_is_explained(monkeypatch):
    def missing(*_, **__):
        raise urllib.error.HTTPError("", 404, "", {}, None)

    monkeypatch.setattr(showcase.urllib.request, "urlopen", missing)
    with pytest.raises(showcase.ShowcaseError, match="No player"):
        showcase.fetch("1300025292")
