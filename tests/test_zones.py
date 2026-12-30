"""Zones à ignorer par caméra."""

import pytest

from app import zones
from tests.test_library import add, lib, verdicts  # noqa: F401

LEFT = [0.0, 0.0, 0.4, 1.0]


def test_half_of_the_box_decides():
    assert zones.ignored([0.1, 0.2, 0.3, 0.6], [LEFT])
    assert not zones.ignored([0.35, 0.2, 0.6, 0.6], [LEFT])
    # Deux zones voisines s'additionnent, deux zones superposées ne comptent qu'une fois.
    assert zones.ignored([0.2, 0, 0.8, 0.5], [[0.2, 0, 0.4, 1], [0.6, 0, 0.8, 1]])
    assert not zones.ignored([0.2, 0, 0.8, 0.5], [[0.2, 0, 0.4, 1], [0.2, 0, 0.4, 1]])


def test_other_detections_still_count():
    boxes = [["person", 0.9, 0.1, 0.1, 0.2, 0.3], ["person", 0.6, 0.7, 0.1, 0.8, 0.3], ["vehicle", 0.3, 0.6, 0.6, 0.9, 0.9]]
    raw = {"person": 0.9, "vehicle": 0.3, "animal": 0.02}
    hidden = zones.adjust(raw, boxes, [LEFT])
    assert hidden == {"person": 0.6, "vehicle": 0.3, "animal": 0.02}
    assert zones.adjust(hidden, boxes, []) == raw  # retirer la zone rétablit le score


def test_zones_reclassify_a_camera(lib):  # noqa: F811
    seen, other = add(lib, "A26010508000010.jpg", 250), add(lib, "B26010508000010.jpg", 250)
    lib.scan()
    camera = next(c["name"] or c["source"] for c in lib.cameras() if c["source"].startswith("A"))
    assert lib.set_zones(camera, [[0, 0, 1, 1]]) == 1
    assert verdicts(lib)[seen.name] == "false" and verdicts(lib)[other.name] == "keep"
    assert lib.list("false")["items"][0]["boxes"][0][6] == 1
    assert lib._known()[0][seen.name]["model"] == ""  # un sujet sûr est masqué : l'image sera relue
    later = add(lib, "A26010509000010.jpg", 250)  # une nouvelle image respecte la zone
    lib.scan()
    assert verdicts(lib)[later.name] == "false"
    # Les zones suivent le nom de la caméra, et les réglages ne les effacent pas.
    source = next(c["source"] for c in lib.cameras() if (c["name"] or c["source"]) == camera)
    lib.rename_cameras({source: "Jardin"})
    lib.save_settings({"low": 0.25})
    assert lib.zones() == {"Jardin": [[0, 0, 1, 1]]}
    assert lib.set_zones("Jardin", []) == -2 and verdicts(lib)[seen.name] == "keep"
    for wrong in ([[0.5, 0.5, 0.5, 0.9]], [[0, 0, 1, 1]] * 21):
        with pytest.raises(ValueError):
            lib.set_zones("Jardin", wrong)
    with pytest.raises(ValueError):
        lib.set_zones("Absente", [LEFT])


def test_suggestions():
    day, flag, car = 86400, [0.1, 0.1, 0.2, 0.3], [0.6, 0.5, 0.9, 0.8]
    near = lambda b, k: [v + k * 0.004 for v in b]
    rejected = [(i * 4000, near(flag, i % 3)) for i in range(5)]
    steady = [(i * day / 2, near(car, i % 2 / 4)) for i in range(12)]
    found = zones.suggest(rejected, steady, [], [])
    assert [(f["reason"], f["count"]) for f in found] == [("fixed", 12), ("corrections", 5)]
    assert all(zones.ignored(b, [f["zone"]]) for f, b in zip(found, (car, flag)))
    # Rien là où un sujet a été confirmé, ni là où une zone existe déjà.
    assert not zones.suggest(rejected, [], [flag], []) and not zones.suggest(rejected, [], [], [flag])
    assert not zones.suggest([(i, flag) for i in range(9)], [], [], [])  # une seule rafale


def test_tiny_detections_do_not_count():
    rules = zones.Rules([LEFT], 0.08)
    tiny, thin, near = [0.6, 0.5, 0.62, 0.55], [0.6, 0.5, 0.62, 0.6], [0.05, 0.5, 0.07, 0.55]
    assert [zones.hidden(b, rules) for b in (tiny, thin, near)] == [2, 0, 1]
    boxes = [["person", 0.9, *tiny], ["person", 0.3, *thin]]
    small = zones.adjust({"person": 0.9}, boxes, rules)
    assert small == {"person": 0.3} and zones.adjust(small, boxes, zones.Rules()) == {"person": 0.9}
