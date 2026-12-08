# Geographic directory sources

`india-geography.csv` packs public names, geographic codes, and parent relationships in a runtime-neutral format. It contains 36 states and union territories, 790 districts and 7,112 subdistricts from the Ministry of Panchayati Raj Local Government Directory snapshot observed 2 December 2026. The preserved LGD codes use `S-`, `D-`, and `T-` prefixes in CivicSetu. The underlying ministry datasets are published under the Government Open Data License–India. [Ministry LGD catalog](https://www.data.gov.in/catalog/local-government-directory-lgd) · [Versioned public LGD index](https://ramseraph.github.io/opendata/lgd/datasets/?category=Administrative+areas)

| LGD report | Snapshot checksum (SHA-256) |
| --- | --- |
| States | `3a760944dab3b3ff8f22daf8c2e0ee40812bb75e3120daa12d00b9935d3567fa` |
| Districts | `8edd1bf95e5bfeec468c23075cc60360cab2b55d955a60e2e330462cfe84b97f` |
| Subdistricts | `8606883ab4fe42059e6c7bf14933cd155e691037443b83862f4b0e315054eb77` |

The Karnataka Geographic Information System layer contributes 857 distinct hobli codes across Karnataka's 31 districts and 240 taluks. The 2024 boundary export contained 1,175 geometry records. Multiple geometry records with the same code, name, and taluk were consolidated. CivicSetu uses names and codes from the layer. `karnataka-taluk-crosswalk.csv` records the explicit match from each KGIS taluk code to its LGD subdistrict code, including spelling and name differences. [Karnataka GIS source](https://kgis.ksrsac.in/kgis/downloads.aspx) · [Public mirror of the 31 district hobli layers](https://source.coop/krishnaglodha/ksrsac-gis/hobli)

The directory is a versioned snapshot. Kolkata and Mumbai have district-level reporting in the supplied subdistrict export. The package has a distinct hobli level for Karnataka. Department availability, jurisdictions, staff, and grievance records come from separate CivicSetu configuration and demo fixtures.
