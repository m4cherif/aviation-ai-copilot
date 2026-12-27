# Third-party data and software

The [MIT License](LICENSE) covers this project's own code and documentation. The items below keep their own terms.

## Data in this repository

| Files | Source | Terms |
|---|---|---|
| `data/samples/flights.parquet` and figures derived from it | US DOT, [Bureau of Transportation Statistics](https://www.transtats.bts.gov/Tables.asp?QO_VQ=EFD), Reporting Carrier On-Time Performance | US government work |
| `data/samples/airports.csv` | [OurAirports](https://ourairports.com/data/) | Public domain, no warranty; credit is optional |
| `data/samples/optimization/`, `data/knowledge/project/` | [AI Flight Operations Optimization](https://github.com/m4cherif/ai-flight-operations-optimization) | MIT, Copyright (c) 2026 Mohamed Cherif |

`data/samples/airlines.csv` lists airline codes with their public names. Airline and airport names identify the reported data only and may be trademarks of their owners.

### Conditions for the BTS data

- The [data.gov catalogue record](https://catalog.data.gov/dataset/bts-flight-data) names BTS as publisher, "public" as access level and [US government works](https://www.usa.gov/government-works) as licence. The readme inside the BTS files states no restrictions.
- US copyright law gives no protection to [works of the US government](https://www.law.cornell.edu/uscode/text/17/105). Rules in other countries can differ.
- Do not suggest endorsement by BTS or DOT, and do not use their logos or seals. This project does neither.
- Name BTS as the source and state changes. The changes made here are listed in [data provenance](docs/data-provenance.md).
- The policy pages of bts.gov and transportation.gov refused automated access during the review on 2026-12-27. Read them before commercial use.

## Software

Dependencies are installed by pip and npm and are not part of this repository. Licences below come from the package metadata of the pinned versions.

| Group | Licences |
|---|---|
| Python runtime | MIT, BSD, Apache-2.0, ISC, PSF-2.0; `certifi`, `tqdm` and `meteorjson` include MPL-2.0 parts |
| Frontend runtime | MIT, ISC, BSD, Apache-2.0; `caniuse-lite` is CC-BY-4.0 |
| `sharp` binaries, an optional Next.js dependency | Include LGPL-3.0-or-later parts. Not used by the static export |
| Development tools | Also MPL-2.0, BlueOak-1.0.0, CC0-1.0, Python-2.0 |

### Parts copied into a frontend build

`npm run build` copies the following into `frontend/out`. Keep their notices if you publish that folder.

- **B612 and B612 Mono** fonts, SIL Open Font License 1.1, Copyright 2012 The B612 Project Authors. The licence text is in `node_modules/@fontsource/b612/LICENSE`.
- **KaTeX** styles and fonts, MIT, Copyright (c) 2013-2020 Khan Academy and other contributors.
- **React, Next.js, Recharts, Lucide, react-markdown** and their dependencies, MIT, ISC or BSD.

### Embedding model

`sentence-transformers/all-MiniLM-L6-v2`, Apache-2.0. It is downloaded from Hugging Face on first use and is not redistributed here.
