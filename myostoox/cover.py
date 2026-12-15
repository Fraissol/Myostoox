# -*- coding: utf-8 -*-
"""Gestion des pochettes pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import base64
import os
import sys
from collections import OrderedDict

import gi
for _ns, _ver in (("Gtk", "3.0"), ("GdkPixbuf", "2.0"), ("Gio", "2.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, GdkPixbuf, Gio, GLib


trim_memory = None
# Valeurs par défaut identiques à celles de Myostoox.py ; bind() les remplace.
COVER_DECODE_MAX_PX = 256
COVER_PIXBUF_CACHE_MAX = 24

_MAIN_NAMES = (
    "trim_memory",
    "COVER_DECODE_MAX_PX",
    "COVER_PIXBUF_CACHE_MAX",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals())."""
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


_VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mpeg", ".mpg", ".webm", ".mov", ".m4v", ".ts", ".wmv", ".flv", ".ogv"}
_ICON_CACHE = {}
_ICON_PNG = {
    "audio": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAExklEQVR4nO3dPVLbQBzGYZnJHSjoKLgGp+IUnIprULhz4VOQgkmCHX/o45W0u3qeOmOLmf3xX62I3XXAZLu1L+Dx6flr7WugfsfDftW1vPibC4clLB3WIm8mHta0RFSzvoGAKMmcQc3ywgKiZHMEFX1BAVGTZFAPqRcSEbVJrtnJRQqIFkydTpMmkohoxdS1PDokEdGaKWt6VEgiolVj1/bgkERE68as8UEhiYitGLrWe4ckIrZmyJrvFZKI2Kq+a/9uSCJi6/o0EPvLBtiymyGZRvDtXgtXQxIRnLrVhK0dBFwMyTSCy661YSJBwH8hmUZw26VGTCQIOAnJNIJ+zlsxkSBASBDwNyTbOhjmZzMmEgQICQKEBAEPXef+CMb6046JBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEicePl4W/sSqvRr7QtgPaLJ2XXdv684p11Do/l8fZ/pStpzPOx3QmpQetKI6rbjYb+ztauc7VkZhFQJwZRNSAUSTX2EtDLRtEFICyolmkuHB6VcW62E1DgnbssQ0oI+X99n+80vmHUJaQGe67RPSIUTTR2EVBDR1EtIKxNPG/w3CggQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQJ89vdG3PpqGZ8/Pp2QGtfnu5l87eV0tnYNE8hyhNQoES1LSA0S0fKE1BgRrUNIEODUriF9ptHPo27TK0dIAbU8ozm/ls/XdzGF2NpN8PLxdnchlrJQrwVdUug1E9JIpQRCGYQ0wpYiMrH6EdJAtUZ07bpr/XlKI6QBal9059df+89TEqd2DelzCjckHtu6/oTUk2c03GJrF3LpGU0J17H262yFkAJKe0Yz9X1FNJyQGjU2BhGNI6QVzb1oh76+iMYTUkDJz2g+X9/vBtLn33CbU7uQl4+3ok/thDKvXdd13ePT89faF1KDZBwWdjuOh/3O1g4ChDSAZzRcI6SBPKPhEiGN4BkN54Q0kmc0/OTULqCWz2xgHsfDfickmMjxN4QICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBwEPXfX8r89oXAjX6046JBAFCggAhQcDfkNwnwTA/mzGRIEBIEHASku0d9HPeiokEAf+FZCrBbZcaMZEg4GJIphJcdq0NEwkCroZkKsGpW03cnEhigm/3WrC1g4C7IZlKbF2fBnpNJDGxVX3Xfu+tnZjYmiFrftA9kpjYiqFrffBhg5ho3Zg1PurUTky0auzaHn38LSZaM2VNT3qOJCZaMXUtx0J4fHr+Sr0WLCU1DGJ/2WA6UZvkmp1l8ZtOlGyOX/qzThFBUZI5d02LbMcExZqWuO1Y/L5GVCxh6Xv21Q8IhEWCwy5owG+aVFec1BgRtwAAAABJRU5ErkJggg==",
    "video": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAEbklEQVR4nO3czXHaYBSGUeFJD15454XbSFWpIlWljSzYsaAKZ+FJJthCSOhF34/OKQA0mvtwJcEwDMBqh9IH8Pzy+l76GGjf+XQsOsubv7lw2MLWYW3yZuKhpC2ieugbCIiaPDKoh7ywgKjZI4KKvqCAaEkyqKfUC4mI1iRndnWRAqIHa7fTqo0kInqxdpbvDklE9GbNTN8Vkojo1b2zvTgkEdG7e2Z8UUgiYi+WzvrskETE3iyZ+VkhiYi9mjv7N0MSEXs3p4HYLxtgzyZDso3gw60WroYkIrg01YRLOwgYDck2gnHX2rCRIOBLSLYRTBtrxEaCgIuQbCOY53MrNhIECAkC/oXksg6W+b8ZGwkChAQBQoKAp2FwfwT3+tuOjQQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAg4FvpA2jJ268fpQ9hc7+//yx9CE04DMMwPL+8vpc+kJrtMaDPBHXd+XQ8uLS7QUQfnIdpQppgeC45H9cJ6QpDM855GSckCBDSCJ+605yfrzz+XmhPT68EM5+NBAFCggAhQYCQIEBIECAkCBASBAipMN/V9EFIFXj79UNQjRNSRQTVLiFVSFDtEVLFBNUOITVAUPUTUkMEVS8hNUhM9RFSo2ynugipcYKqg5A6IaiyhNQZQZUhpE4JaltC6pygtuFfhDq3p389KklInRLQtoTUGQGVIaROCKgsITVOQHUQUoPEUx8hNURA9RJSAwRUPyFVTEDtEFKFBNQeIVVEQO0SUgUE1D4/Wi1MRH0QEgQICQKEBAFCggAhQYCQIEBIECAkCPDLhoX8Iw9jbKQRfm0wzfn5SkgQIKQrfOqOc17GCWmCobnkfFwnpBsMzwfnYdphGIbh+eX1vfSBtGCPT+wEdNv5dDwICVY6n44Hl3YQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBDwNwzCcT8dD6QOBFv1tx0aCACFBgJAg4F9I7pNgmf+bsZEgQEgQcBGSyzuY53MrNhIEfAnJVoJpY43YSBAwGpKtBOOutWEjQcDVkGwluDTVxORGEhN8uNWCSzsIuBmSrcTezWlg1kYSE3s1d/ZnX9qJib1ZMvOL7pHExF4snfXFDxvERO/umfG7ntqJiV7dO9t3P/4WE71ZM9OrvkcSE71YO8uxEJ5fXt9TrwVbSS2D2C8bbCdak5zZhwy/7UTNHvGh/9AtIihq8sirpk0uxwRFSVvcdmx+XyMqtrD1PXvxBwTCIsHDLujAHzX6H8bIIxXZAAAAAElFTkSuQmCC",
    "radio": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAE2ElEQVR4nO3dO27bQBiFUcrIHly4c5FteFVZRVaVbaRQp0KrcArBgWWTFB+Xr5lz2gASQcznfziSkKYBZjttfQHPL6/vW18Dx3e9nDddy6u/uXBYw9phrfJm4mFLa0S16BsIiD1ZMqhFXlhA7NkSQUVfUEAcSTKop9QLiYijSa7Z2UUKiBLMnU6zJpKIKMXctTw5JBFRmjlrelJIIqJUU9f26JBEROmmrPFRIYmIWoxd64NDEhG1GbPmB4UkImo1dO0/DElE1G5IA7FvNkDNekMyjeDmUQudIYkI7vU1YWsHAa0hmUbQrqsNEwkCvoVkGkG/tkZMJAi4C8k0gmG+tmIiQYCQIOB/SLZ1MM7nZkwkCBASBAgJAp6axvMRTPXRjokEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChFS4n39+bX0JVfix9QWwDAGt69Q0/uvLknQF9Pft98pXUo/r5XwykQphAm3LM1IBRLQ9W7sDGxuQ7d0ybO0OygTaHyEdyNSATKLlCekABLR/QtoxAR2HU7udEtGxmEg7I6BjEtJOCOjYhLQxAZVBSBsRUFmEtDIBlUlIKxFQ2Rx/r0BE5TORFiSgeghpAQKqj5CCBFQvIW1IQOXww76wIVNJQGW5Xs4np3YrE1GZTKQRavxlqvAfu17OJyENUGNAXwmqm63dACK6cR/6CamHxXPP/egmpA4WTTv3pZ2QIEBILfzV7ef+fOebDSPVdHolmOFMJAgQEgQICQKEBAFCggAhQYCQIEBIEOAD2YW0fZhZ04e5tRFSWN+3AT7+LR3UEt9AEP04tnZBQxe0r96UR0ghY+MQU1mEFDA1CjGVQ0gQIKSZ5k4VU6kMTu0W9PnkSzBlE1IBHFVvz9YOAkykBdnO1cNEmmnutsq2rAxCggBbu4C/b78nbeNS02jL9+bGRAoZuzAt5LIIKWhoHCIqj61d2Eckfo9UFyEtRDR1sbWDACFBgK1dAWwjt2ciQYCQIEBIECAkCBASBDi1G8lvjGhjIrVwnNzP/flOSBAgpA7+6rZzX9oJqYdFc8/96CakByyeG/eh36lpmub55fV96ws5ghpP7AT02PVyPgkJZrpezidbOwgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAg4KlpmuZ6OZ+2vhA4oo92TCQIEBIECAkC/ofkOQnG+dyMiQQBQoKAu5Bs72CYr62YSBDwLSRTCfq1NWIiQUBrSKYStOtqw0SCgM6QTCW419dE70QSE9w8asHWDgIehmQqUbshDQyaSGKiVkPX/uCtnZiozZg1P+oZSUzUYuxaH33YICZKN2WNTzq1ExOlmrq2Jx9/i4nSzFnTsz5HEhOlmLuWYyE8v7y+p14L1pIaBrFvNphOHE1yzS6y+E0n9myJP/qLThFBsSdL7ppW2Y4Jii2t8dix+nONqFjD2s/smx8QCIsEh11QgH/m+Wjmm6SJKAAAAABJRU5ErkJggg==",
    "tv": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAEMklEQVR4nO3dMXLaCBSAYeHZO7hw52KvsafKKXKqvcYW7lz4FN7Ck0ywhZDgRxj0fW1mQKN5P0/IEIYBONvu2gfw+PT8fu1j4Pa9vb5cdZZXf3LhsIa1w1rlycTDNa0R1UWfQEB8J5cM6iIPLCC+s0sElT6ggLglZVAP1QOJiFtTzuzZRQqIe3DudjprI4mIe3HuLJ8ckoi4N+fM9EkhiYh7depsLw5JRNy7U2Z8UUgiYiuWzvrskETE1iyZ+VkhiYitmjv7R0MSEVs3p4Hskw2wZZMh2Ubw4VgLB0MSEeybasKlHQRGQ7KNYNyhNmwkCHwJyTaCaWON2EgQ2AvJNoJ5PrdiI0FASBD4HZLLOljmz2ZsJAgICQJCgsDDMHh/BKf61Y6NBAEhQUBIEBASBIQEASFBQEgQEBIEhAQBIUFASBAQEgSEBAEhQUBIEBASBIQEASFBQEgQEBIEhAQBIUFASBAQEgSEBAEhQUBIEBASBIQEASFBQEgQEBIEhAQBIUFASBD469oHwLi///1x8N/+++fnikfCHDYSBIQEASFBQEgQEBIEhAQBIUFASBAQEgSEBAEhQUBIENgNwzA8Pj2/X/tAbsHUB0nvlQ/IHvf2+rIT0gxbDOgzQR329vqyc2l3hIg+OA/ThDTB8OxzPg4T0gGGZpzzMk5IEBDSCK+605yfr/yfDQtt6e6VYOazkSAgJAgICQJCgoCQICAkCAgJAkKCgJAgICQICAkCQoKAkCAgJAgICQJCgoCQICAkCAgJAkKCgJAgICQICAkCQoKAkCAgJAgICQJCgoCQICAkCAgJAkKCgJAgICQI+OnLhfwcJGNspBFb+p3YUzg/XwkJAkI6wKvuOOdlnJAmGJp9zsdhQjrC8HxwHqbthmEYHp+e3699ILdgi3fsBHTc2+vLTkhwprfXl51LOwgICQJCgoCQICAkCAgJAkKCgK9RXNh3+SOuP6xelo0EASFBQEgQEBIEhAQBIUHA1yjgTL5GAREhQUBIEBASBIQEASFBQEgQEBIEhAQBIUFASBAQEgSEBAEhQUBIEBASBIQEASFBQEgQEBIEhAQBIUFASBAQEgSEBAEhQUBIEBASBIQEASFBQEgQEBIEHobh44eSrn0gcIt+tWMjQUBIEBASBH6H5H0SLPNnMzYSBIQEgb2QXN7BPJ9bsZEg8CUkWwmmjTViI0FgNCRbCcYdasNGgsDBkGwl2DfVxORGEhN8ONaCSzsIHA3JVmLr5jQwayOJia2aO/uzL+3ExNYsmflF75HExFYsnfXFNxvExL07ZcZPumsnJu7VqbN98u1vMXFvzpnps/6OJCbuxbmznIXw+PT8Xj0WrKVaBtknG2wnbk05sxcZftuJ7+wSL/oX3SKC4ju55FXTKpdjguKa1njbsfr7GlGxhrXfs1/9BoGwKLjZBXfgfx7B9POpB6ZMAAAAAElFTkSuQmCC",
    "disc": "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",
    "stream": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAE7ElEQVR4nO3du5HTYBiGUXmHHgjICGiDqqiCqmiDwJkDVwEBY2bt9UWX979IOidmbDHzPftJWtk7DMBih9YH8PnL1z+tj4H1O5+OTWe5+psLhxpqh1XlzcRDSzWiKvoGAqInJYMq8sIComclgoq+oIBYk2RQb6kXEhFrk5zZxUUKiC1Yup0WbSQRsRVLZ3l2SCJia5bM9KyQRMRWzZ3tySGJiK2bM+OTQhIRezF11keHJCL2ZsrMjwpJROzV2Nl/GZKI2LsxDcSebIA9exqSbQT/vGrhYUgigmvPmnBqBwF3Q7KN4L5HbdhIEPAhJNsInrvXiI0EAVch2UYwzm0rNhIECAkC/ofktA6med+MjQQBQoIAIUHA2zC4PoK5Lu3YSBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQcCn1gfAtW+/foz6d7+//yx8JExxGAZ/aKylseG8Iqx2zqfjQUgNpOJ5RFR1Camy0gHdElQd59Px4GZDJbUjavWee2UjFdbLMNtO5dhIhfUS0TD0dSxbZCMVMndwx26O0q/PeG42FDJ1yJcOd+3345qQCpgy1OmBbvneeyaksF6eSujlOPbCzYagnoa39HUWH9lIAWMGstVP/56PbStspEpaDqpI6hDSQq9+4vcwyK+OwSneckJaYEsDuKX/SwtCKqiHbXTR07FskZBmWsMp3S2neOUICQKEVECP2+ji2bH1fNy9850NM70furWfEgloOb+QhYX8QhZChAQBrpE6tMZb63vnGqkTPvG6Xj6P1AFfELl+bjY0lrxtvvZb8GsnpEZKDL6Y2hFSAyUHXkxtCKmyGoMupvrcbKgo8S0/vimoP+7aVZT+cpSevmxl786n48EvZDsxdeAv/95pXB9cI1VQ8kkFH9brg5A2zqldHa6RKrvdEKlBL/W6vOYaqYGSHwgUTzs2EizkWTsIERIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAGe/u6Yj0ash6e/O+S7v9fF098dGvMZJR8f74+QIEBIHZmyaWylvggJAoQEAUKCACF1ZMptbbfA+yIkCBBSZ8ZsGtuoP55s6JhHhNbBn3WBAI8IQYiQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIOBtGIbhfDoeWh8IrNGlHRsJAoQEAUKCgP8huU6Cad43YyNBgJAg4Cokp3cwzm0rNhIEfAjJVoLn7jViI0HA3ZBsJbjvURs2EgQ8DMlWgmvPmni6kcQE/7xqwakdBLwMyVZi78Y0MGojiYm9Gjv7o0/txMTeTJn5SddIYmIvps765JsNYmLr5sz4rLt2YmKr5s727NvfYmJrlsz0ot8jiYmtWDrLsRA+f/n6J/VaUEtqGcSebLCdWJvkzBYZftuJnpX4oV90iwiKnpQ8a6pyOiYoWqpx2VH9ukZU1FD7mr35DQJhkeBmF2zAX1TNpLD6fJ6UAAAAAElFTkSuQmCC",
    "none": "iVBORw0KGgoAAAANSUhEUgAAANIAAADSCAYAAAA/mZ5CAAAFl0lEQVR4nO3dO1LcWhSGUTV150BARuBpMCqPglF5GgRkBIwCBy58ATfdevznoaO14lv0uVX705YErp4mYLNT6wPc3t2/tT4D+/f68tx0lqt/uHCooXZYVT5MPLRUI6qiHyAgelIyqCI/WED0rERQ0R8oIPYkGdRN6geJiL1JzuzmIgXECLZup00bSUSMYussrw5JRIxmy0yvCklEjGrtbC8OSUSMbs2MLwpJRBzF0lmfHZKIOJolMz8rJBFxVHNn/2pIIuLo5jQQ+8sGOLKLIdlG8Me1Fr4NSUTw2aUm3NpBwNmQbCM477s2bCQI+Cck2wguO9eIjQQBn0KyjWCer63YSBAgJAj4G5LbOljmYzM2EgQICQKEBAE30+T5CNZ6b8dGggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkC/mt9AP7349fPRf/908NjoZOw1Gmapun27v6t9UGOaGk41wirjdeX55OQGkgH9JWg6hJSRaXj+Y6oynt9eT552VBBq4haf/aR2EgF9TbEtlMZNlJBvUU0TX2eaRQ2UtjWYZ27NWp9Dtd52RC2ZrhTA93ys49OSEG9/DK1l3MciZBClgxvrcHt8UyjElLA3IFtNay9n28E3tpttIchrfXy4uiEVFgPV/oezjA6Ia005wre0wDPOYuttJ6QVthbRO/EVI6QCugxonc9n23PhLTQtSv2Hgb12hltpeWEtMAIEb0TU5aQIEBIIWu3Ucsr/542aO+ENFPJgf/x62eXt1I9nqlXQgpI/gV37eG1lTKENEPt4e5pQ/Vyjt4JaaOSV/RaQdlK2wlpB3raUJwnpB0RVL+EdEWPg9vimY3LhLRBy2eL9HbynLSNkHbO7V4fhDQIQbUlpMEIqg0hDUpQdQlpcIKqwzf2Dc7buDqENCgB1SWkwQioDSENQkBtedmwQQ8P8U8Pj5GIevh/2TMb6Yqnh8fuhqz29rHtrhPSjhjofglpBwTUP89IG5W87Us9/1zT263rHglphhbPJL1soV7O0TshBaSu6C0Cso0yhDRTyQHvaQN91OOZeiWkkLVX9tb/ypYMIUGAkBYY6RscRvpmjR4IaaERYhJRnpAK6Dmmns+2Z0JaYa/fxbrX777dAyGttLeYRFSWkArrIaYezjA6IW0w9wrecpDnfrZttM1pmqbp9u7+rfVB9mxJKLUGtsczjer15fkkpJClW6fU8PZyjiMRUtiaW7jk12a2+uyjE1IBW5+Haj13iShHSAX1+qZMQHmvL88nb+0K6XFgezzTKGykClpvJwGVZSNV0nKQRVSHjdRA6Q0lnrq8bGgsHZSA2hBSZ/wydZ+EBAFeNkCIkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEAUKCACFBgJAgQEgQICQIEBIECAkChAQBQoIAIUGAkCBASBAgJAgQEgQICQKEBAFCggAhQYCQIEBIECAkCBASBAgJAoQEATfTNE2vL8+n1geBPXpvx0aCACFBgJAg4G9InpNgmY/N2EgQICQI+BSS2zuY52srNhIE/BOSrQSXnWvERoKAsyHZSnDed23YSBDwbUi2Enx2qYmLG0lM8Me1FtzaQcDVkGwljm5OA7M2kpg4qrmzP/vWTkwczZKZX/SMJCaOYumsL37ZICZGt2bGV721ExOjWjvbq19/i4nRbJnpTb9HEhOj2DrLsRBu7+7fUj8Lakktg9hfNthO7E1yZosMv+1Ez0pc9ItuEUHRk5J3TVVuxwRFSzUeO6o/14iKGmo/szd/QSAsErzsggH8BoWeFes0JXc1AAAAAElFTkSuQmCC"
}


def _media_kind(app):
    if getattr(app, "current_radio_name", None):
        return "radio"
    if getattr(app, "current_tv_name", None):
        return "tv"
    path = getattr(app, "current_path", None)
    if not isinstance(path, str) or not path:
        return "none"
    low = path.lower()
    if low.startswith(("cdda://", "dvd://", "bluray://", "bd://")):
        return "disc"
    if low.startswith(("http://", "https://", "rtsp://", "mms://", "rtp://")):
        return "stream"
    if os.path.splitext(low)[1] in _VIDEO_EXT:
        return "video"
    return "audio"


def _icon_pixbuf(app, kind):
    try:
        size = max(64, int(app._ui_s(105)))
    except Exception:
        size = 105
    key = (kind, size)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    raw = base64.b64decode(_ICON_PNG.get(kind) or _ICON_PNG["none"])
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(raw)
    loader.close()
    pix = loader.get_pixbuf()
    if pix is not None and (pix.get_width() != size or pix.get_height() != size):
        pix = pix.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    _ICON_CACHE[key] = pix
    return pix


def set_default_cover(app):
    try:
        pix = _icon_pixbuf(app, _media_kind(app))
        if pix is not None:
            app.cover.set_from_pixbuf(pix)
            return
    except Exception:
        pass
    try:
        app.cover.set_from_icon_name("audio-x-generic", Gtk.IconSize.DIALOG)
    except Exception:
        try:
            app.cover.clear()
        except Exception:
            pass


def set_cover(app, data, for_path=None):
    if not data:
        app.set_default_cover()
        return
    try:
        if isinstance(data, memoryview):
            data = data.tobytes()
        elif isinstance(data, bytearray):
            data = bytes(data)
        elif not isinstance(data, bytes):
            data = bytes(data)
    except Exception:
        app.set_default_cover()
        return
    if not data:
        app.set_default_cover()
        return
    if for_path:
        try:
            cache = getattr(app, "_cover_pixbuf_cache", None)
            if cache is not None and for_path in cache:
                try: cache.move_to_end(for_path)
                except Exception: pass
                try:
                    app.cover.set_from_pixbuf(cache[for_path])
                    return
                except Exception: pass
        except Exception: pass
    pixbuf = None
    try:
        target_px = max(64, int(COVER_DECODE_MAX_PX))
    except Exception:
        target_px = 256
    try:
        gbytes = GLib.Bytes.new(data)
        stream = Gio.MemoryInputStream.new_from_bytes(gbytes)
        pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
            stream, target_px, target_px, True, None
        )
    except Exception:
        pixbuf = None
    if pixbuf is None:
        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.write(data)
            loader.close()
            pixbuf = loader.get_pixbuf()
            if pixbuf is not None:
                w, h = pixbuf.get_width(), pixbuf.get_height()
                if max(w, h) > target_px:
                    sc = float(target_px) / float(max(w, h))
                    pixbuf = pixbuf.scale_simple(
                        max(1, int(w * sc)),
                        max(1, int(h * sc)),
                        GdkPixbuf.InterpType.BILINEAR,
                    )
        except Exception:
            pixbuf = None
    if pixbuf is None:
        mime_guess = None
        if data[:3] == b"\xff\xd8\xff":
            mime_guess = "image/jpeg"
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            mime_guess = "image/png"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime_guess = "image/webp"
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            mime_guess = "image/gif"
        mimes = []
        if mime_guess:
            mimes.append(mime_guess)
        for m in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            if m not in mimes:
                mimes.append(m)
        for mime in mimes:
            try:
                loader = GdkPixbuf.PixbufLoader.new_with_mime_type(mime)
                loader.write(data)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf is not None: break
            except Exception:
                pixbuf = None
    if pixbuf is None:
        app.set_default_cover()
        return
    try:
        width = pixbuf.get_width()
        height = pixbuf.get_height()
        if width <= 0 or height <= 0:
            app.set_default_cover()
            return
        size = min(width, height)
        x = max(0, (width - size) // 2)
        y = max(0, (height - size) // 2)
        if size > 0:
            pixbuf = pixbuf.new_subpixbuf(x, y, size, size)
        cs = app._ui_s(105)
        pixbuf = pixbuf.scale_simple(cs, cs, GdkPixbuf.InterpType.BILINEAR)
        app.cover.set_from_pixbuf(pixbuf)
        try:
            if for_path:
                if not hasattr(app, "_cover_pixbuf_cache") or app._cover_pixbuf_cache is None:
                    app._cover_pixbuf_cache = OrderedDict()
                app._cover_pixbuf_cache[for_path] = pixbuf
                try: app._cover_pixbuf_cache.move_to_end(for_path)
                except Exception: pass
                while len(app._cover_pixbuf_cache) > COVER_PIXBUF_CACHE_MAX:
                    try:
                        app._cover_pixbuf_cache.popitem(last=False)
                    except Exception:
                        break
        except Exception: pass
        try:
            if data is not None and len(data) > 512 * 1024:
                GLib.idle_add(lambda: (trim_memory(force=True, full=True), False)[1])
        except Exception: pass
    except Exception as exc:
        print("set_cover:", exc, file=sys.stderr)
        app.set_default_cover()

