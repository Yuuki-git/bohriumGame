# Preserved official terminology challenge materials

## Provenance

This directory preserves the files downloaded through the official Playground/Wenyon dataset route on 2026-12-18 for `challenge-4ca18f1d`:

- Dataset ID: `paper2arm-task-challenge-4ca18f1d-03d28a89`
- Dataset version: `1`
- Retrieval reference: `wenyon://dataset/paper2arm-task-challenge-4ca18f1d-03d28a89@1`
- Official `public-manifest.json` SHA-256: `d02a85d02c3bd5cecb028abb3bca26e9f29e6ad2089574af3d3ea6f4b46c32ac`

The downloaded public manifest hash matches the pinned value in `_guides/challenge-4ca18f1d/meta.json`. Each listed resource file is preserved at the exact staged path under `dataset-v1/resources/`; all six file SHA-256 values matched the official public manifest at download time. `challenge.json`, `config.json` and `task.md` preserve the downloaded task envelope. No file from this directory was executed.

An additional read-only inspection through the official CLI (`playground data get`, `bohr wenyon dataset versions`, and `bohr wenyon dataset files --version 1`) confirmed the file dataset is ready but has `parse_state: partial`, lists exactly one version (version 1), and exposes exactly seven files total: `public-manifest.json` plus the six resources below. The listed file manifest contains none of the `materials/` paths named by the three case inputs. Re-pulling the same version cannot retrieve files that are absent from that manifest.

## Files actually present in the published dataset version

- `dataset-v1/resources/cases/C01/input.json`
- `dataset-v1/resources/cases/C02/input.json`
- `dataset-v1/resources/cases/C03/input.json`
- `dataset-v1/resources/common/task-instruction.txt`
- `dataset-v1/resources/common/output-requirements.md`
- `dataset-v1/resources/common/scoring-overview.md`
- `dataset-v1/public-manifest.json`

The three case inputs are real organizer-published case configurations. They are **not** the complete case material. Their referenced material paths are absent from the downloaded version:

- C01: `materials/existing-library.json`, `materials/existing-evidence.json`, `materials/sources.json`, `materials/provenance.json`, `materials/source-cards/`
- C02: `materials/brief.json`, `materials/sources.json`, `materials/source-cards/`
- C03: `materials/existing-library.json`, `materials/existing-evidence.json`, `materials/sources.json`, `materials/change-requests.json`, `materials/source-cards/`

The downloaded public manifest lists only the six resources above; it does not list the referenced `materials/` resources or `environment/resources.yaml`. Therefore the actual terminology audit, glossary construction and maintenance cases remain blocked. No terms, sources, quotes, locators, old values or change-request outcomes have been inferred or fabricated. The existing case output files remain explicit blocked templates, not completed answers.

The challenge guide says article full texts are not distributed; the needed evidence is the authorized source cards/short excerpts, source index, locators and reading-range metadata. Do not search the web or substitute unrelated sources for this offline-only case bundle.
