"""Regroupement des images semblables."""
import numpy as np
from PIL import Image

from app import similar
from tests.test_alike import SPOT, lib, reject, settle, shoot  # noqa: F401


def groups(lib, tab, **k):  # noqa: F811
    r = lib.list(tab, grouped=True, **k)
    names = dict(lib.db.execute("SELECT id,path FROM images").fetchall())
    return [sorted(names[i] for i in x.get("ids", [x["id"]])) for x in r["items"]], r


def test_same_scene_same_subject(lib):  # noqa: F811
    empty = [shoot(lib, d) for d in (1, 2, 3)]
    far = shoot(lib, 20)  # plus d'une semaine après
    branch = [shoot(lib, d, ("branche", .8, SPOT)) for d in (1, 2)]
    aside = shoot(lib, 3, ("branche", .8, [.6, .2, .8, .7]))
    other = shoot(lib, 1, camera="B")
    lib.scan()
    found, r = groups(lib, "false")
    assert sorted(found) == sorted([empty, [far], [other]]) and (r["count"], r["groups"], r["ungrouped"]) == (5, 3, 0)
    assert r["items"][-1].get("ids") is None or len(r["items"][-1]["ids"]) == 3
    assert sorted(groups(lib, "keep")[0]) == sorted([branch, [aside]])
    # Les images d'un groupe, et la pagination par groupe.
    top = next(i for i in r["items"] if i.get("ids"))
    assert {i["id"] for i in lib.list("false", batch=top["batch"])["items"]} == set(top["ids"])
    assert len(groups(lib, "false", limit=2)[0]) == 2 and len(groups(lib, "false", limit=2, offset=2)[0]) == 1
    # Un groupe suit les filtres et l'onglet : ce qui part à la corbeille y forme un groupe.
    reject(lib, empty[:2])
    assert [empty[2]] in groups(lib, "false")[0] and groups(lib, "trash")[0] == [empty[:2]]


def test_images_from_an_older_version_are_grouped_later(lib):  # noqa: F811
    names = [shoot(lib, d) for d in (1, 2, 3)]
    lib.scan()
    with lib.db:
        lib.db.execute("UPDATE images SET look=NULL,batch=NULL,leader=NULL")
    (lib.thumbs / f"{lib.list('false')['items'][0]['id']}.jpg").unlink()
    found, r = groups(lib, "false")
    assert len(found) == 3 and r["ungrouped"] == 3
    lib._sorter.submit(lambda: None).result(20)
    found, r = groups(lib, "false")
    assert sorted(found) == [names[:2], names[2:]] and r["ungrouped"] == 0  # sans miniature : seule


def test_light_changes_but_not_scenes():
    y, x = np.mgrid[0:120, 0:160]
    scene = (60 + x * .8).astype(np.uint8)
    looks = [similar.look(Image.fromarray(a)) for a in (scene, scene + 25, scene[:, ::-1].copy())]
    g = similar.Groups()
    assert [g.place(i, [], d, i)[0] for i, d in enumerate(looks)] == [0, 0, 2]
