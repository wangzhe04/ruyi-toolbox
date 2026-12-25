# Measurements for the toolbox part of Ruyi 3.4 (2026-12-25)

Scripts, texts, truth files and results. Big files are not in Git; each section says how to make them again.
These are working scripts, not product code: they are short, they have no tests, and most print a table.

## Before you run anything

Set these once per terminal (PowerShell: `$env:NAME = "value"`):

| Name | What it points to |
|---|---|
| `RUYI_SRC` | the checkout with the version you want to measure (default: this repository) |
| `RUYI_EVAL` | a folder for data outside Git, for example `D:\ruyi-eval` |
| `RUYI_MODELS` | the folder with `PP-OCRv6_small_det_onnx` and `PP-OCRv6_small_rec_onnx`, each with `inference.onnx` |
| `RUYI_PYTHON` | Python 3.12 with `scan-text/requirements-win.txt` |
| `RUYI_WORKBENCH` | a checkout of `ruyi-workbench-oss`, for `chat-pictures` and two scripts in `searchable-pdf` |

The addresses, sizes and digests of all models stand in `package.json` of each component.
`paths.py` and `paths.cjs` read these names. Folders below `RUYI_EVAL` have to exist before a script writes into them.

## tables-blind: tables from scans, two blind tests

Result: `../document-parser/REPORT.md`, round 6. **The line was missed both times.**

| Folder | What | Used for |
|---|---|---|
| `set-0` | 30 pages of December 24, and two sets of probes (`probes.py`, `probes2.py`) | developing |
| `set-1` | 30 pages, first blind test, code 82b68e6 | known since then |
| `set-2` | 30 other pages, second blind test, code 6ee6e18 | known since then |

- `FROZEN.sha256` lists the digests of the pages, the truth and the rules. `read.json` is what the program read, `score.json` and `score.txt` are the count.
- **All three sets are known now. A new test needs new pages, drawn by somebody who does not work on the reader.**
- Make the pages again: create `RUYI_EVAL/tables/blind/images` (set 1), `RUYI_EVAL/tables/blind2/images` (set 2) and `RUYI_EVAL/tb33/blind-tables/images` (set 0), then run `gen/make.py` of the set. Tried on the same computer: all 90 images and the three `truth.json` came out identical to the frozen digests. The list of set 0 also names its own programs; those lines cannot match any more, because the fixed paths in the programs were replaced. It takes about three minutes a set. The fonts come from `C:/Windows/Fonts`; another version of Windows can draw a few pixels differently, then only the digests of the images differ, not the truth.
- Read a folder of pages, with `RUYI_SCAN_TEXT` set to `scan-text`, `RUYI_SCAN_TEXT_DETECT` and `RUYI_SCAN_TEXT_READ` to the two model folders:
  `python ../document-parser/tables.py read <images> <out.json>`
- Count: `python score.py <truth.json> <out.json> --json <score.json>`. It assumes 200 dpi.
- `development/` holds the scripts of the helper who wrote the reader.

## speech-cuts: where asr-shim cuts long recordings

Result: `asr-shim/README.md` and the commits of `claude/shim-quiet-cuts`.

- `recordings/` makes the synthetic speech with the voices of Windows (Huihui, Zira): `sentences.py` one file per line of `lines.txt`, `mk.ps1` the read paragraphs, `mix.py` the recordings without pauses and with noise. `references/` holds what was said, `SHA256.txt` the digests of the recordings that were measured. Another version of Windows can have other voices, then the numbers move a little.
- `measure.py` runs one model over the recordings with different rules for the cuts (`blind28` is the old one, `new` the one in the code). It needs the environment and the models of asr-shim. `seams.py`, `stops.py` and `recount.py` count. `sim*.py` try rules without a model.
- `results/` holds the readings behind the published numbers.

## searchable-pdf and heic: scan-text 0.2.0

| Script | Question |
|---|---|
| `lines-missing.py` | Is every recognised line found again in the copy? |
| `final-copies.py` | The same for seven very different originals, with size and time |
| `copy-of-a-copy.py` | Is a finished copy recognised as searchable? Run `final-copies.py` first |
| `letters.py` | Do all 18,705 letters of the recogniser come back from PDFium? |
| `speed.py` | How long do 50 and 300 dense pages take? |
| `picture-limits.py` | How far may a picture in the copy differ? This gave the limit of 60 |
| `break-on-purpose.py` | Which deliberate faults do the tests notice? |
| `windows-search.py` | Does the search of Windows find the words? |
| `find-with-ruyi.cjs`, `copy-refused.cjs` | What do the file tools of Ruyi 3.3 do with a copy? |

They read office pages at 200 dpi from `RUYI_EVAL/tb33/scan/img200`. Make them with `../document-parser/generate_corpus.py` and draw the PDFs at 200 dpi.
`heic/wic.py` measured that Windows applies rotation and mirroring itself. `heic/page.heic` and `heic/small.heic` were made with `heic/make.py`.

## chat-pictures: pictures pasted into the chat

`page.cjs` and `pages.cjs` start the workbench with an invented profile, paste drawn pages and show what the model gets. `chain.cjs` does the same without a browser. `break-on-purpose.py` breaks the code and runs the unit test. They need `RUYI_WORKBENCH` on `claude/w34-chat-pictures` or later, and Edge.

## package-trials: the component manager

`pack.sh` and `build-0.1.4.sh` build the package twice and compare. The other scripts were the trials of 0.1.3 on the published archive: update, menu, no network, no graphics card, scans, the user's own script installation. They expect the archives under `RUYI_EVAL`; read a script before you run it. **`realrun.py` and `run_script_user.py` read the real registrations of the person at the computer.** `wheels-SHA256.txt` lists the inputs; `manager/pack.py` fetches them itself.

## earlier-3.3

Loose scripts from the work on 3.3, kept because the report of round 5 was written with them.
