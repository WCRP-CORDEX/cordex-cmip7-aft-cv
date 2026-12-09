# CORDEX-CMIP7-AFT esgvoc vocabulary

This branch contains esgvoc collections. The conventional CORDEX-CMIP7-AFT
JSON CVs are maintained on `main`.

## Synchronizing collections from main

Use Python 3.12 or newer with esgvoc installed and an available universe
snapshot (for example, `esgvoc use universe@latest`). Update your local `main`
ref first, then from the repository root run:

```sh
python _scripts/sync_main_cvs.py
```

The script reads a single commit from the local `main` ref and resolves terms
against the active esgvoc universe. It reports additions, metadata updates,
extra entries, and unresolved terms without changing files. Use
`--ref origin/main` to read another local ref, or repeat `--collection NAME` to select
individual collections.

After reviewing the report, add `--write` to apply additions and updates.
Unresolved or ambiguous terms prevent all writes. Existing unrelated metadata is
preserved, and extra entries are reported but never removed automatically.
Review and remove obsolete entries separately. The sync covers activity, domain,
frequency, source type, source, institution and driving collections; it does
not synchronize variable tables or all source metadata.

`driving_source_id` synchronization is currently blocked: CMIP7 driving models
and ERA5 refer to different universe descriptors, and their shared collection
representation needs to be resolved. Some driving institutions also exist only
as universe `institution` terms, not `organisation` terms; corresponding
organisation terms are needed to retain them in this collection. Other
collections can be synchronized separately using `--collection`.

## Rebuilding main from esgvoc

`_scripts/esgvoc_to_main.py` rebuilds the JSON CV files of `main`
(`CORDEX-CMIP7-AFT_<collection>.json`, `mip_era.json`) in their current format,
from the esgvoc snapshot of the project only. The tooling of `main` (`create-cv`,
`create-json-schema`, HTML pages) then runs unchanged on them:

```sh
uv run _scripts/esgvoc_to_main.py -o <main checkout>                       # latest release
uv run _scripts/esgvoc_to_main.py -o <main checkout> --version dev-latest  # esgvoc_dev
```

## Registration and release

The project refers to the proposed WCRP-universe `mip_era` term
`cordex_cmip7_aft`, with DRS name `CORDEX-CMIP7-AFT`. This term must be
registered in the universe before the reference can resolve. The project must
also be registered in the esgvoc registry before registry-dependent publishing
workflows can be used. The development build workflow will also need these
dependencies resolved before it can pass. The existing CMIP6 variable generators
and their mapper dependency require separate adaptation when AFT CMOR tables
are available.
