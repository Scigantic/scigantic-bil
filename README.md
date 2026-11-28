<h1 align="center">scigantic-bil</h1>

<p align="center">
    <a href="https://github.com/Scigantic/scigantic-bil/actions/workflows/ci.yml">
        <img alt="CI" src="https://github.com/Scigantic/scigantic-bil/actions/workflows/ci.yml/badge.svg" /></a>
    <a href="https://pypi.org/project/scigantic-bil/">
        <img alt="PyPI" src="https://img.shields.io/pypi/v/scigantic-bil" /></a>
    <a href="https://pypi.org/project/scigantic-bil/">
        <img alt="PyPI - Python Version" src="https://img.shields.io/pypi/pyversions/scigantic-bil" /></a>
    <a href="https://github.com/Scigantic/scigantic-bil/blob/main/LICENSE">
        <img alt="License" src="https://img.shields.io/github/license/Scigantic/scigantic-bil" /></a>
</p>

Search the [Brain Image Library](https://www.brainimagelibrary.org/) and read its light-sheet, fMOST, STPT and tracing volumes over HTTP. No download, no account, no local copy.

Browse more open scientific datasets in the [Scigantic catalog](https://scigantic.com).

## Quickstart

```python
import scigantic_bil as bil

cat = bil.BilCatalog.load()             # every BIL dataset, one 5 MB GET
for d in cat.light_sheet()[:5]:         # 808 light-sheet datasets, 278 TB
    print(d.bildid, d.contributor, d.species, f"{d.size_gb:.0f} GB")

img = bil.thumbnail("ace-bin-run")      # middle z-slice of a 27 GB stack, one 16 MB read
```

## Installation

```console
$ pip install scigantic-bil
$ pip install "scigantic-bil[zarr]"     # also open OME-Zarr stores in place
```

## Why this exists

The Brain Image Library is the BRAIN Initiative's repository for whole-brain microscopy: 14,224 datasets and 6 PB as of its 2026-07-31 inventory, including the largest public collection of cleared-tissue light-sheet brains. Everything is served over plain HTTPS with directory listings and range requests, and the metadata API needs no key. That makes it readable in place, but nothing in the ecosystem did so.

BIL's own [`brainimagelibrary`](https://pypi.org/project/brainimagelibrary/) package (py-brain-sdk, 0.0.23, GPL-3.0) wraps the metadata API and downloads datasets, with resumable transfers and citation lookups. Its source (read, not assumed, on 2026-09-08) contains no image reading at all: the only route from a BIL id to pixels is `DatasetInventory.download()`, which fetches the files to disk. For a 27 GB light-sheet stack that is the whole stack, to look at one slice.

This package was then run against the archive rather than a handful of friendly datasets: random samples across every technique, the largest trees (4.7 million files), the largest single files (a 21.7 GB OME-TIFF, a 10 GB single-strip plane, 199 GB TIFFs), paths with `#` and spaces and non-ASCII characters, two-word and one-word dataset ids, stale inventory paths, landing-zone paths, and sixteen threads on a cold cache. What that found is fixed and covered by tests; what it cannot read yet is stated below.

This package is the other half. It reads BIL in place:

- **A typed, in-memory catalog of the whole archive** from BIL's daily inventory TSV, with structured filters and a light-sheet finder that unions the inventory's technique field with BIL's fulltext index. The technique field alone says light sheet for 348 datasets; the union finds 808. The rest are tagged `other` and only say light sheet in their abstract or instrument record.
- **Single-slice TIFF reads** straight from the download server. The dominant BIL layout is one TIFF per z-plane, about 16 MB each; one slice is one request.
- **OME-Zarr stores** opened lazily through zarr's HTTP store, with pyramid levels checked against what the server actually has (one BIL store declares eight levels and serves seven).
- **Thumbnails that read as little as possible**: the middle slice of a TIFF stack, or the coarsest level of a zarr pyramid.
- **JPEG 2000 sections read in place** (5,787 datasets, `.jp2`): exact decode through imagecodecs' OpenJPEG, reduced-resolution previews through Pillow for the large RGB sections.
- **Bounded previews of files of any size.** `preview_plane()` reads the coarsest pyramid level, or every k-th row by offset from an uncompressed plane, or a sample of strips, or a centre region of a tiled page. A 10 GB single-strip MERFISH mosaic previews from 63 MB of reads; `asarray()` would fetch all 10 GB.
- **fMOST TeraFly trees** (`RES_<x>x<y>x<z>_/` folders, 985 datasets) previewed from the coarsest resolution folder, stitched. The full-resolution folder of one such brain holds 1.6 million files and is never listed.
- **A seekable HTTP file object** (`HttpFile`) so tifffile fetches only the IFDs, pages, tiles or regions you ask for from a large TIFF, with `read_region()` for a rectangle of a tiled page.
- **BIL's BrAinPI views**: the OME-Zarr and Neuroglancer URLs BIL serves on the fly for Imaris, `.omehans`, TeraFly and OME-Zarr files, from the metadata record, with `thumbnail()` and `open_zarr()` falling back to them for datasets this package cannot otherwise read.
- **BIL's per-dataset manifest** (path, size, MD5, URL for every file) as one gzipped GET, so a deep tree lists in one request. Guarded by size: a 4.7 million file dataset's manifest is 710 MB gzipped, and `walk()` crawls instead of downloading that, with a directory budget (`WALK_MAX_DIRS`) so a million-file tree stops with a clear error rather than crawling for an hour.

Measured on 2026-09-08 from a residential connection, against the live archive:

| | measured |
|---|---|
| Load the full catalog (14,224 datasets) | 1.0 s cold, 0.3 s from the on-disk copy |
| Light-sheet datasets found | 348 by technique field, 808 with fulltext union |
| Read one 16 MB light-sheet slice (4501 x 3828 uint16) | 0.40 s, 45 MB/s single stream |
| Thumbnail of a 1,923-slice, 27 GB stack | 0.3 s, one file read |
| Thumbnail of a 50 GB OME-Zarr store (848 x 6300 x 9600) | 0.65 s, coarsest level only |
| Thumbnail of a 4.5 TB fMOST TeraFly brain | 4 to 5 s, coarsest resolution folder, about 25 small block reads |
| Preview of a 10 GB single-strip plane (84289 x 61974 uint16) | 11 s, 512 rows fetched by offset |
| Read a 12 MB JPEG 2000 STPT section (11377 x 8557 uint16) | 0.4 s fetch, 1.5 s decode |
| Preview a 75 MB JPEG 2000 RGB tracing section | 5 s at 1/4 resolution, 10 s for a full decode |
| Open a 21.7 GB, 92-page BigTIFF OME-TIFF and read a 512 x 512 region | 7 s to walk the IFDs, 1.3 s for the region |
| Read one full 1 GB page of that file | 27 s at 38 MB/s in 6 range requests |
| Eight parallel streams on 16 MB slices | 32 MB/s aggregate against 39 MB/s for one stream |
| Manifest for a 1,923-file dataset | 352 KB gzipped, one request |
| 1,000 full metadata records | 1.4 s via batched POST |

Bulk transfers are sequential because parallel streams measured slower. Sampling reads (rows 20 MB apart, TeraFly blocks) are latency-bound and go through a small pool: 512 sequential range requests took 68 s for 63 MB, eight workers take a few seconds.

Dependencies are `requests`, `numpy`, `tifffile`, `imagecodecs` (LZW and Deflate strips are common in BIL TIFFs) and `pillow` (a second decoder for ImageJ Deflate stacks that libdeflate rejects). zarr and pandas are extras.

## Data license

BIL data is distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); some datasets additionally carry the Allen Institute Terms of Use, recorded per dataset in `DatasetDetail.rights`. This package's code is MIT-0. The permissive code license does not extend to the data: anything you derive from BIL images and redistribute needs attribution and the same license. Cite the dataset's DOI (`DatasetDetail.doi`) and its publications (`DatasetDetail.publications`).

## Catalog

```python
cat = bil.BilCatalog.load()                     # newest daily inventory
cat = bil.BilCatalog.load(date="20260731")      # a specific snapshot
len(cat), cat.date                              # (14224, '20260731')

cat.summary()                                   # datasets, files, TB, rows without a size, top modality/technique/species/extensions
cat["ace-cup-eel"]                              # one Dataset by id
cat.filter(technique="fMOST", species="mouse")  # case-insensitive substring match, any combination
cat.filter(extension=".swc")                    # datasets shipping neuron reconstructions (dot optional)
cat.filter(max_size_gb=2)                       # small enough to pull whole
cat.search("iDISCO")                            # BIL's fulltext index, joined to inventory rows
cat.light_sheet()                               # technique field + fulltext, deduplicated
cat.to_dataframe(cat.filter(technique="STPT"))  # pandas, with pip install "scigantic-bil[pandas]"
```

A `Dataset` carries what the inventory indexes: contributor, affiliation, award, project, consortium, modality, technique, species, genotype, file count, size, and a per-extension file histogram (`extensions`). `Dataset.url` is the dataset's root on the download server.

## Metadata

The full record lives on the metadata API and is fetched on demand:

```python
d = bil.retrieve("ace-cup-eel")
d.title, d.abstract, d.rights_identifier        # 'Light-sheet imaged brain ...', ..., 'CC-BY-SA-4.0'
d.microscope_type, d.species                    # 'Light-sheet', 'mouse'
d.instrument                                    # {'microscopetype': 'Light-sheet', 'microscopemanufacturerandmodel': 'Zeiss Z.1', ...}
d.specimen, d.images                            # specimen record; per-image axes, step sizes, channels
d.contributors, d.publications, d.funders
d.is_light_sheet                                # checks technique, instrument and free text together

bil.retrieve_many(["ace-cup-eel", "ace-bin-run"])   # batched POST, unknown ids dropped (an all-unknown batch is empty)
bil.fulltext("CLARITY")                             # BIL ids only
bil.query("specimen", species="mouse")              # one structured element=value pair
```

Structured queries match exactly (`query("instrument", microscopetype="Light-sheet")` found 6 datasets on 2026-09-08 where `fulltext("light sheet")` found 777), so use fulltext for discovery and the catalog's filters for structure.

## Files

```python
bil.list_files("ace-bin-run")            # one directory: name, size, modified, url
bil.manifest("ace-bin-run")              # every file, with relative path and MD5, one gzipped GET
list(bil.walk("ace-cup-eel"))            # recursive; a zarr store appears once, as a directory
bil.find("ace-bin-run", suffix=".tif")   # natural sort, so Z00002 follows Z00001
bil.find_zarr("ace-cup-eel")             # ['https://download.brainimagelibrary.org/.../subject_5.zarr/']
bil.download(entry, "out/")              # the one function that writes image bytes to disk
```

Any of these accept a BIL id, a `Dataset`, a `/bil/data/...` path from the metadata, or a download-server URL. Paths are percent-encoded for you: 39 inventory paths carry spaces, `#` or non-ASCII characters, and an unencoded `#` is a URL fragment. Two things the inventory gets wrong are reported rather than hidden: a directory renamed on the server since the inventory was built (the error names the parent to list) and a dataset still under BIL's landing zone, which is not public.

BIL's nginx renders a directory listing in full before sending the first byte, so a directory of tens of thousands of entries can take minutes (44,744 entries: 120 s). `list_files()` waits `LISTING_TIMEOUT` (300 s) and raises `BilError` once if the server stays silent that long; a read timeout is never retried, because the second attempt is no faster than the first. Connection errors and 5xx responses are retried with backoff.

## Images

```python
stack = bil.slices("ace-bin-run")        # 1,923 FileEntry in z order, nothing fetched yet
img = bil.read_tiff(stack[961])          # (4501, 3828) uint16, one request
vol = bil.read_stack("ace-bin-run", start=900, stop=960, step=10)   # (6, 4501, 3828)
bil.thumbnail("ace-bin-run", max_size=512)                          # middle slice, stride-downsampled
bil.thumbnail("ace-bin-run", index=100, channel="ch02")
```

### Previews of large files

```python
bil.tiff_info(entry)                     # pages, shape, dtype, tiled, pyramid levels, from the IFDs only
bil.preview_plane(entry, max_size=512)   # bounded read whatever the file size, see the table above
bil.read_region(entry, rows=(16000, 18048), cols=(7000, 9048), page=0)   # tiles covering a rectangle, [zarr] extra
bil.terafly_levels("ace-cap-cop")        # [((793, 1268, 350), url), ...] coarsest first, for fMOST trees
bil.terafly_thumbnail("ace-cap-cop")     # one stitched plane through the middle of the coarsest level
bil.first_images("ace-owl-cot")          # the first folder of TIFFs by bounded descent, never a crawl
```

`thumbnail()` tries these in order: a TeraFly tree, an OME-Zarr store, then the first folder of TIFFs. It never lists a whole tree; the unbounded version sat on a 1.6 million file fMOST dataset for over twenty minutes before the bound existed.

### JPEG 2000

5,787 datasets are `.jp2`: most STPT sections and nearly all the viral tracing and enhancer-labelling brains from the Dong lab. They read in place through imagecodecs' bundled OpenJPEG, no system library:

```python
bil.read_jp2(entry)              # exact: a 12 MB STPT section -> (11377, 8557) uint16 in 1.5 s
bil.read_jp2(entry, reduce=3)    # 1/8 resolution through Pillow, 8-bit, for the 75 to 550 MB RGB sections
bil.read_image(entry)            # read_tiff or read_jp2 by extension; slices()/read_stack() accept both
```

`thumbnail()` and `preview_plane()` handle `.jp2` folders: small sections decode fully, large ones at reduced resolution (a 75 MB tracing section previews in about 5 s instead of 10 s of full decode; a 460 MB enhancer section is dominated by its own transfer). Two limits, both checked live: BIL's codestreams do not decode truncated, so the whole file is always fetched (a preview refuses files over `PREVIEW_MAX_BYTES`, 512 MB, unless `max_bytes=None`), and Pillow's reduced decode does not take 16-bit single-channel files, which fall back to a full decode.

### What it does not read

Formats this package does not decode raise `UnsupportedFormatError` naming what does: Imaris `.ims` (HDF5, h5py, or a BrAinPI view when BIL lists one), NIfTI (nibabel), MERFISH `.dax` frames (raw uint16, numpy), SWC morphologies (navis), and tables (pandas).

### OME-Zarr

```python
g = bil.open_zarr("ace-cup-eel")         # lazy; nothing read until sliced
bil.zarr_levels(g)                       # ['0', ..., '6'], as served, not as declared
g["6"][0, 0, 400]                        # one plane of the coarsest level, a few chunks
bil.zarr_thumbnail(g, max_size=512)
```

A zarr store is a directory, so it never shows in the inventory's extension histogram; `find_zarr()` is how to know a dataset ships one. Requires `pip install "scigantic-bil[zarr]"` (zarr 3, fsspec, aiohttp) and Python 3.11 or newer, which is zarr 3's own floor; on 3.10 the extra installs nothing and `open_zarr()` raises a clear ImportError.

## BrAinPI views: OME-Zarr and Neuroglancer on the fly

BIL runs [BrAinPI](https://github.com/CBI-PITT/BrAinPI), which serves Imaris `.ims`, `.omehans`, TeraFly and OME-Zarr files as OME-Zarr pyramids, Neuroglancer precomputed and OpenSeadragon tiles without converting anything on disk. Which files are eligible is in each metadata record (`DatasetDetail.brainpidata`); 28 percent of datasets have entries, mostly Imaris.

```python
d = bil.retrieve("ace-bet-fox")
d.has_brainpi, d.brainpidata               # True, ('0539046893.omehans',)
views = bil.brainpi_views(d)               # one BrainpiViews per listed file, first 32 by default
views[0].omezarr                           # https://brainapi.brainimagelibrary.org/omezarr/....omehans.ome.zarr
views[0].neuroglancer                      # precomputed source: open as precomputed://<url> in Neuroglancer
g = bil.open_zarr(views[0].omezarr)        # 13 levels, (1, 3, 140, 12000, 16000) uint16
bil.brainpi_links(entry)                   # ask about any file or store; every field None when not served
bil.thumbnail("ace-can-elk")               # Imaris-only dataset: previews from the BrAinPI pyramid
```

`open_zarr()` and `thumbnail()` use the first BrAinPI view when a dataset has nothing on the download server this package reads itself. The view URLs come from the service, never from string assembly: `/bil/data/...` is served under a `bil_data/` prefix while `/bil/assets/...` is not. The listed files are BIL's curation, not the service's limit: BrAinPI also serves a single TIFF (a 2-D pyramid of that slice) and an existing OME-Zarr store whether or not BIL lists them, and nothing for a directory of slices, so `brainpi_links()` asks about the exact path. JPEG 2000 views did not answer within seven minutes when checked; the link is returned, opening it is up to you.

```console
$ scigantic-bil views ace-bet-fox
```

## On the microscope: scigantic-edge

[scigantic-edge](https://github.com/Scigantic/scigantic-edge) is a static Go daemon that watches the directory a microscope writes into and decodes each new file's header, including what a light-sheet rig writes: SmartSPIM `metadata.txt`, Zeiss CZI, Luxendo and mesoSPIM sidecars, lattice `Settings.txt`, BigDataViewer XML, Micro-Manager metadata, Imaris, KLB, BigTIFF OME-TIFF, ND2. This package connects that box to a BIL deposit in both directions.

```python
bil.write_prior("ace-cup-eel", "prior.b64")      # the lab's last deposit, as an edge prior
# on the box: scigantic-trend -context-dir ./ctx -seed-from prior.b64
# -> one alert per directory and key when a session's voxel size, channel count,
#    objective, magnification or NA disagrees with the deposit

drafts = bil.submission_drafts("./ctx")           # from the box's index.jsonl
drafts["SmartSPIM_000393"]["instrument"]          # BIL Instrument sheet columns, filled from metadata.txt
drafts["SmartSPIM_000393"]["image"]               # stepsizex/y/z, channels, ysize ...
```

```console
$ scigantic-bil edge-prior ace-cup-eel prior.b64
$ scigantic-bil submission-draft ./ctx            # one draft per acquisition directory, blank where the box did not say
```

The prior is the same base64 capsule the edge's own `-export-prior` writes; its card holds one `bil-image` context record per Image row of the BIL record, with the Instrument sheet folded in. The draft uses BIL's own column names, so a row pastes into the submission spreadsheet. Measured on 2026-10-17: of 1,004 light-sheet records on BIL, 849 have an Instrument block and about half of those name an objective, detector or wavelength; 808 are LifeCanvas SmartSPIM, whose `metadata.txt` carries every one of those values.

OME-Zarr stores are drafted from the edge's `ome-zarr` records: step sizes from the level-0 scale transform (converted to micrometres from whatever unit the axes name), channels, slices and array size from the shape, `dimensionorder` from the axes names (`CZYX`, `TCZYX`). An acquisition written by the Allen Institute's `voxel` engine is one store per volume and channel under `<root>/volumes/NNNNNN/<profile>/<channel>.ome.zarr` beside a `manifest.json`; those stores collapse into one draft per manifest (matched through the store's sidecar, the manifest's store paths, or the `/volumes/` prefix), with `channels` counted as the distinct `<channel>.ome.zarr` names across volumes. The manifest's `voxel-manifest` record fills the Instrument sheet (instrument name, objective, laser lines, emission bands, camera) and the draft's `acquisition` block carries what the sheets have no column for: store and volume counts, channel names, status, revision and timestamps. The microscope type is set to light-sheet only when the instrument's name says so; voxel's template instrument is a simulator. `fixtures/edge/voxel_run1_index.jsonl` is the edge decoder's own `index.jsonl` over one such run (2 tiles x 2 channels, 10 frames of 128 x 192 uint16), `exaspim_public_index.jsonl` holds hand-written records for two public exaSPIM tiles, and `tests/test_edge.py` reads both.

## Caching

On by default. Metadata responses, directory listings and manifests are cached to `~/.cache/scigantic-bil` (macOS: `~/Library/Caches/scigantic-bil`; override with `SCIGANTIC_BIL_CACHE` or `enable_cache(cache_dir=...)`) and expire after 7 days, since BIL republishes its inventory every few days. Inventory snapshots are immutable once published and are kept as plain TSV files without expiry. Image bytes are never cached.

```python
bil.disable_cache()
bil.enable_cache(ttl_days=1)
bil.clear_cache()
```

## Command line

```console
$ scigantic-bil summary
$ scigantic-bil light-sheet --limit 20
$ scigantic-bil search "iDISCO" --json
$ scigantic-bil filter --technique fMOST --species mouse --max-gb 100
$ scigantic-bil info ace-cup-eel
$ scigantic-bil files ace-bin-run --zarr
$ scigantic-bil thumbnail ace-bin-run slice.png --size 512
$ scigantic-bil views ace-bet-fox
```

## Testing

Every test runs live against BIL, no mocks, the same philosophy as the rest of the scigantic-* packages. The suite takes two to five minutes on a good day and longer when BIL is slow, and includes the stress cases above: the 21 GB OME-TIFF, the 10 GB plane, the `#` path, the 4.7 million file manifest guard, the TeraFly tree, the Pillow fallback, six threads loading the catalog cold. Bounds are on requests and bytes, not seconds, so a slow server fails nothing that a fast one would pass. CI runs Python 3.10 through 3.14 plus `mypy --strict`.

## License

MIT-0 for the code. See [Data license](#data-license) for the data.
