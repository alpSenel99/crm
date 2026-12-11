"""Bölge yardımcı verisi: ilçelere göre mahalle listeleri (app/seed/data/mahalleler.json).

NOT: Dosyadaki mahalle listeleri belediye listesiyle doğrulanmalı (Bakırköy: 15 mahalle, Bakırköy Belediyesi'nin
güncel listesiyle karşılaştırılmadı). Listesi olmayan ilçelerde mahalle serbest metin olarak kabul edilir.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources


@lru_cache(maxsize=1)
def _load_neighborhoods() -> dict[str, list[str]]:
    raw = resources.files("app.seed").joinpath("data", "mahalleler.json").read_text(encoding="utf-8")
    return json.loads(raw)


def neighborhoods_for(province_name: str, district_name: str) -> list[str] | None:
    """İlçenin mahalle listesini döner; liste tanımlı değilse None."""
    return _load_neighborhoods().get(f"{province_name}/{district_name}")
