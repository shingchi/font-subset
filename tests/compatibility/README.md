# Font compatibility matrix

The tests in this directory use generated, tiny TTF files. They are deterministic,
small, and do not depend on downloading third-party font binaries.

## Coverage

| Fixture | Main regression target |
|---|---|
| `static-basic` | Static cmap, glyph closure, exact cmap, WOFF2 round trip |
| `variable-wght` | `fvar` axis metadata and min/default/max coordinates |
| `uvs-non-default` | cmap format 14 default and non-default mappings, alternate glyph retention |
| `gsub-gpos-latin` | GSUB `fi` ligature and GPOS `AV` kerning after subsetting |
| `font-capability-inspection` | Automatic detection of static/variable, UVS, GSUB/GPOS, cmap formats, and script tags |

`uharfbuzz` is a required project dependency. The complex-shaping test is skipped
when it is absent in a developer environment, but GitHub Actions installs the pinned
requirement before running the suite, so CI executes the HarfBuzz assertions.

## Adding a font

1. Add the font and its source definition to the root `fonts.json`.
2. The real-font regression runner automatically includes every entry in `fonts.json`; no duplicate font list is maintained in this manifest.
3. `config/versions.json` supplies the pinned regression baseline when a version is already recorded. For a newly added font without a recorded version, the runner resolves the latest published release tag and uses it for that run/cache key.
4. Add an entry under `real_font_regression.font_overrides` only when the font needs a stricter pinned baseline, explicit required codepoints, an expected static/variable class, required capabilities, or known UVS sequences.
5. Fonts without overrides still receive automatic representative cmap checks, capability detection, WOFF2 subset/round-trip validation, and HarfBuzz shaping checks. If UVS is present, representative sequences are selected automatically.
6. If a new font exposes a capability not covered by the generic tests, add a small synthetic fixture and regression test before relying on that capability.
7. Let the production builder validate the real source and every generated WOFF2 subset before the font directory is atomically replaced.
