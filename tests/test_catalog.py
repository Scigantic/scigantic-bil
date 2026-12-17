from __future__ import annotations

import pytest

import scigantic_bil as bil


def _listed_dates() -> list[str]:
    """The live listing, or a skip while BIL answers 503 for that one
    directory (hours at a time, 2026-12-16): an outage there, not a bug here."""
    try:
        return bil.available_inventory_dates()
    except bil.BilError as exc:
        if "HTTP 503" in str(exc):
            pytest.skip("BIL's inventory listing is answering 503")
        raise


def test_available_dates_are_sorted_yyyymmdd() -> None:
    dates = _listed_dates()
    assert dates == sorted(dates)
    assert all(len(d) == 8 and d.isdigit() for d in dates)
    assert dates[-1] >= "20260731"


def test_catalog_loads_whole_archive(catalog: bil.BilCatalog) -> None:
    # 14,224 datasets on 2026-07-31; the archive only grows.
    assert len(catalog) >= 14_000
    assert catalog.date >= "20260927"
    assert "ace-cup-eel" in catalog
    d = catalog["ace-cup-eel"]
    assert d.url.startswith("https://download.brainimagelibrary.org/42/e4/42e4274e0579397f/")
    assert d.size_bytes and d.size_bytes > 50_000_000_000
    assert d.number_of_files == 15323
    assert d.extensions == {"": 15323}  # zarr chunks are extensionless


def test_second_load_is_served_from_disk(catalog: bil.BilCatalog) -> None:
    path = bil.cache_dir() / f"inventory-{catalog.date}.tsv"
    assert path.exists() and path.stat().st_size > 4_000_000
    again = bil.BilCatalog.load()
    assert len(again) == len(catalog)


def test_filter_is_case_insensitive_and_composes(catalog: bil.BilCatalog) -> None:
    mouse = catalog.filter(species="mouse")
    assert len(mouse) >= 11_000  # 'Mouse' and 'mouse' both appear in the inventory
    assert len(catalog.filter(species="MOUSE")) == len(mouse)
    fmost = catalog.filter(technique="fmost", species="mouse", extension=".tif")
    assert fmost and all("fmost" in d.technique.lower() for d in fmost)
    assert all(".tif" in {k.lower() for k in d.extensions} for d in fmost)
    small = catalog.filter(max_size_gb=1.0)
    assert small and all(d.size_gb is not None and d.size_gb <= 1.0 for d in small)


def test_light_sheet_unions_technique_and_fulltext(catalog: bil.BilCatalog) -> None:
    by_technique = catalog.filter(light_sheet=True)
    union = catalog.light_sheet()
    assert len(by_technique) >= 340
    # 348 by technique vs 808 in the union on 2026-09-08: the technique
    # field alone misses more than half.
    assert len(union) >= len(by_technique) * 2
    ids = {d.bildid for d in union}
    assert {d.bildid for d in by_technique} <= ids
    assert "ace-cup-eel" in ids  # technique 'other', light sheet only in the abstract
    assert "ace-bin-run" in ids  # technique 'light sheet microscopy'


def test_search_joins_fulltext_hits_to_inventory_rows(catalog: bil.BilCatalog) -> None:
    hits = catalog.search("iDISCO")
    assert hits and all(isinstance(h, bil.Dataset) for h in hits)
    assert any(h.bildid == "ace-cup-eel" for h in hits)


def test_summary_shape(catalog: bil.BilCatalog) -> None:
    s = catalog.summary()
    assert s["datasets"] == len(catalog)
    # The inventory's size column is blank for hundreds of rows on some days
    # (492 of 14,233 on 2026-09-24, 208 on 2026-09-27), which moved the total
    # from 6,007 to 4,577 TB between snapshots and failed a fixed "> 5,000"
    # here. Check the arithmetic and the order of magnitude instead.
    sized = [d.size_bytes for d in catalog if d.size_bytes]
    assert s["terabytes"] == round(sum(sized) / 1e12, 1)
    assert s["terabytes"] > 1_000
    assert s["datasets_without_size"] == len(catalog) - len(sized)
    assert "fMOST" in s["technique"] and "STPT" in s["technique"]
    assert ".tif" in s["extensions"] and ".jp2" in s["extensions"]


def test_to_dataframe(catalog: bil.BilCatalog) -> None:
    import pandas as pd

    df = catalog.to_dataframe(catalog.filter(technique="STPT")[:20])
    assert isinstance(df, pd.DataFrame) and len(df) == 20
    assert {"bildid", "size_gb", "url", "technique"} <= set(df.columns)


def test_from_tsv_tolerates_blank_and_na_cells() -> None:
    text = (
        "metadata_version\tbildid\tbildate\tcontributor\taffiliation\taward_number\tproject\tconsortium\t"
        "bildirectory\tgeneralmodality\ttechnique\tspecies\ttaxonomy\tgenotype\tsamplelocalid\t"
        "number_of_files\tsize\tfile_types\tfrequencies\tmime_types\n"
        "2.0\tabc-def-ghi\t2024-01-01\tX\tY\t\t\t\t/bil/data/ab/cd/abcdef/sub\tother\tother\tmouse\t\tNA\t\t"
        "NA\t\t{'images': 3}\tnot a dict\t\n"
    )
    cat = bil.BilCatalog.from_tsv(text, date="20240101")
    d = cat["abc-def-ghi"]
    assert d.number_of_files is None and d.size_bytes is None and d.size_gb is None
    assert d.file_types == {"images": 3} and d.extensions == {}
    assert d.url == "https://download.brainimagelibrary.org/ab/cd/abcdef/sub/"


def test_concurrent_cold_loads_do_not_race(tmp_path: object) -> None:
    import concurrent.futures as cf
    from pathlib import Path

    bil.enable_cache(cache_dir=str(Path(str(tmp_path)) / "race"))
    try:
        with cf.ThreadPoolExecutor(6) as ex:
            sizes = list(ex.map(lambda _: len(bil.BilCatalog.load()), range(6)))
        assert len(set(sizes)) == 1
        assert not list((Path(str(tmp_path)) / "race").glob("*.part"))
    finally:
        bil.enable_cache(cache_dir=str(Path(str(tmp_path)).parent / "bil-cache0"))


def test_from_row_tolerates_a_short_row() -> None:
    # csv.DictReader fills missing trailing columns with None, not "".
    d = bil.Dataset.from_row({"bildid": " abc-def ", "size": None, "frequencies": None})
    assert d.bildid == "abc-def" and d.size_bytes is None and d.extensions == {}
    assert d.contributor == "" and d.url == "https://download.brainimagelibrary.org/"


def test_load_rejects_a_date_that_is_not_eight_digits() -> None:
    with pytest.raises(ValueError):
        bil.BilCatalog.load("../daily/20260923")
    with pytest.raises(ValueError):
        bil.BilCatalog.load("2026-09-23")


def test_filter_extension_dot_is_optional(catalog: bil.BilCatalog) -> None:
    with_dot = catalog.filter(extension=".swc")
    assert with_dot and catalog.filter(extension="swc") == with_dot
    assert catalog.filter(extension="SWC") == with_dot


def _listing_down(monkeypatch: pytest.MonkeyPatch, parent_down: bool = False) -> None:
    """BIL's 503 on the daily listing (2026-12-16); everything else is real."""
    from scigantic_bil import catalog as mod

    real = mod.send
    monkeypatch.setattr(mod, "_listing_failure", None)

    def send(method: str, url: str, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if url == mod._INVENTORY_DIR or (parent_down and url == mod._INVENTORY_PARENT):
            raise bil.BilError(f"HTTP 503 for {url}: Directory temporarily unavailable")
        return real(method, url, *args, **kwargs)

    monkeypatch.setattr(mod, "send", send)


def test_load_survives_listing_outage_via_parent_directory(
    catalog: bil.BilCatalog, monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    from pathlib import Path

    bil.enable_cache(cache_dir=str(Path(str(tmp_path)) / "cold"))  # nothing on disk
    try:
        _listing_down(monkeypatch)
        with pytest.warns(UserWarning, match="parent directory reports"):
            cat = bil.BilCatalog.load()
        assert cat.date == catalog.date and len(cat) == len(catalog)
    finally:
        bil.enable_cache(cache_dir=str(Path(str(tmp_path)).parent / "bil-cache0"))


def test_load_survives_listing_outage_via_cache(
    catalog: bil.BilCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    _listing_down(monkeypatch, parent_down=True)
    with pytest.warns(UserWarning, match="from the local cache"):
        cat = bil.BilCatalog.load()
    assert cat.date == catalog.date and len(cat) == len(catalog)


def test_a_failed_listing_is_not_asked_again_at_once(
    catalog: bil.BilCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scigantic_bil import catalog as mod

    asked: list[str] = []
    real = mod.send

    def send(method: str, url: str, *args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if url == mod._INVENTORY_DIR:
            asked.append(url)
            raise bil.BilError(f"HTTP 503 for {url}: Directory temporarily unavailable")
        return real(method, url, *args, **kwargs)

    monkeypatch.setattr(mod, "send", send)
    monkeypatch.setattr(mod, "_listing_failure", None)
    with pytest.warns(UserWarning):
        bil.BilCatalog.load()
        bil.BilCatalog.load()
    assert len(asked) == 1
    # Once the wait has passed, the listing is asked again.
    failed = mod._listing_failure
    assert failed is not None
    monkeypatch.setattr(mod, "_listing_failure", (failed[0] - 301.0, failed[1]))
    with pytest.warns(UserWarning):
        bil.BilCatalog.load()
    assert len(asked) == 2


def test_load_raises_the_listing_error_when_nothing_else_answers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    from pathlib import Path

    bil.enable_cache(cache_dir=str(Path(str(tmp_path)) / "cold"))
    try:
        _listing_down(monkeypatch, parent_down=True)
        with pytest.raises(bil.BilError, match="inventory/daily/"):
            bil.BilCatalog.load()
    finally:
        bil.enable_cache(cache_dir=str(Path(str(tmp_path)).parent / "bil-cache0"))


def test_parent_listing_date_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    from scigantic_bil import catalog as mod

    class R:
        text = '<a href="daily/">daily/</a>      27-Sep-2026 08:50       -\n<a href="datasets/">datasets/</a>  01-Aug-2026 10:30  -'

    monkeypatch.setattr(mod, "send", lambda *a, **k: R())
    assert mod._date_from_parent_listing() == "20260927"
    R.text = "<html>nothing here</html>"
    assert mod._date_from_parent_listing() is None
