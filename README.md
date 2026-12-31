# MemoryData M4 · Duplicate writes on retry

SAWM ran this synthetic check on 31 December 2026 for [OpenDataBox/MemoryData #6](https://github.com/OpenDataBox/MemoryData/issues/6). The question is whether five correct answers can hide a duplicate write.

A meeting moves from Friday to Monday in session 6. The caller retries that session if the write times out. The fixture has ten sessions and one write per session.

| Scenario | Write attempts | Stored rows | Copies of session 6 | Monday reads |
| --- | ---: | ---: | ---: | ---: |
| No failure | 10 | 10 | 1 | 5/5 |
| Timeout before writing, then retry | 11 | 10 | 1 | 5/5 |
| Acknowledgement lost after writing, then append | 11 | 11 | 2 | 5/5 |
| Same lost acknowledgement, deduplicate by session ID | 11 | 10 | 1 | 5/5 |

After a lost acknowledgement, both policies return Monday at every checkpoint. The stored ID sequence shows exactly where session 6 was duplicated. Sessions 3 and 8 have identical text but distinct IDs. Both must remain. Multiple writes per session would need a stable ID for each operation.

## Reproduce the four cases

Use a fresh directory. The first step needs Git and network access to download the two branches. The check itself runs offline with the Python standard library. The recorded outputs matched byte for byte on Python 3.11.14, 3.13.7 and 3.14.4.

```sh
git clone --single-branch --branch m4-retry-evidence https://github.com/ulookme/MemoryData.git evidence
cd evidence
shasum -a 256 -c SHA256SUMS
git clone --single-branch --branch m4-correction-retry-check https://github.com/ulookme/MemoryData.git MemoryData
git -C MemoryData checkout --detach 5386ce41655a76eddd13a6e3c50f2d71fd6be466
(cd MemoryData && python3 -B -S -m benchmark.microbenchmarks.revision_retry) > observed.jsonl
cmp observed.jsonl m4-results.jsonl
```

Compare [the four records](m4-results.jsonl) with your output. A successful `cmp` is silent. The [patch](memorydata-m4.patch) also applies to [the upstream base](https://github.com/OpenDataBox/MemoryData/tree/facf8696bc92b12aa8dfd58087c0f7c335babd6a).

## Cross-check the ingestion path

From the same directory, use Python 3.14.4 in a virtual environment with PyYAML 6.0.3 and tqdm 4.67.3. These dependencies are only needed for this additional check.

```sh
python3 -B verify_ingestion.py > observed-ingestion.jsonl
cmp observed-ingestion.jsonl ingestion-results.jsonl
```

The [cross-check](verify_ingestion.py) regenerates the four cases and calls MemoryData’s [ingestion helper](https://github.com/OpenDataBox/MemoryData/blob/facf8696bc92b12aa8dfd58087c0f7c335babd6a/utils/initialization.py#L758-L794). It stubs two unused imports, simulates transport, storage and recall, and resumes from the last completed checkpoint after a timeout. It compares all four write traces and read sequences with the example. The [recorded traces](ingestion-results.jsonl) include the saved checkpoint indices.

This is a diagnostic of the fixture’s two write policies. No live memory provider, Basira API, model, official dataset or scoring code was used. The result does not establish how any provider handles retries. Independent reproduction is welcome.
