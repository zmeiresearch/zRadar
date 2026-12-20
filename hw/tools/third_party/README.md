# Third-party data

| File | Source | Licence | Used by |
|---|---|---|---|
| `fabrication_toolkit_transformations.csv` | [bennymeg/Fabrication-Toolkit](https://github.com/bennymeg/Fabrication-Toolkit), `plugins/transformations.csv` at commit `038cd1ddbe36c1e013aa3b4f284b0326cc4bdb77` (2024-02-27), unmodified | Apache-2.0, Copyright Benny Megidish | `jlc_export.py`: advisory rotation check only (report lines, never applied to the CPL) |

The rotation database lists JLC rotation offsets by footprint-name regex. JLC sets a part's orientation per part number, so an entry can be wrong for a given part (the AFE5801 QFN-64 needs no offset although the database says +90): only the rules in `jlc_corrections.toml` and `jlc.toml`, confirmed in JLC's preview, are applied.
