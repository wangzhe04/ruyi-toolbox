# scan-text: text from scans

[中文](README.md) · **English**

Reads the printed text in scanned PDFs, photos and pictures. Everything happens on your PC, without a network and without a graphics card.

## What it does

- PDF, JPG, PNG, TIFF, BMP and WEBP, and HEIC photos from an iPhone or another phone.
- Up to 50 files at a time, 300 pages in all. You get one text that says which file each part comes from. A file that cannot be read is named with the reason and does not stop the others.
- With a single file you can also choose pages, for example `1-3,8`.
- If you want, it also makes a **searchable PDF** of every file: it looks like the original, but the words in it can be found and copied.
- Chinese, English, Japanese and other languages in Latin letters.
- The text page by page in reading order (`text.txt`), and data with the place of every line and every figure on the page (`text.json`).
- Places the program is not sure of are marked `[?]`.
- Pages scanned sideways, upside down or crooked are straightened by itself, up to a slant of 15 degrees.
- A damaged page is named, and the others are read.
- If a page has a red stamp on it, you are told: print under it may be read wrong or missed. A blue or purple stamp is noticed only where it lies on words that were read; those get a `[?]`. On a black and white copy a stamp cannot be told apart, so there is no warning.
- A PDF page that already has real text is pointed out: reading that text directly is more accurate. Text that a scanner program recognised itself and hid in the page does not count, it can be just as wrong.
- You may shut down the PC or close Ruyi at any time. Ask for the same job again and it goes on where it stopped.
- You can stop it at any time. The text read so far is then deleted. A finished result is not touched.

## Searchable PDF

Say to Ruyi: "Make a searchable PDF of D:\Scans\contract.pdf." A file that was read before is not read again.

- The recognised words lie invisibly on the pages. The original is not touched. Every page of a PDF is compared with the original (with more than 300 pages, a sample of those that were not read); if one looks different in any way, you do not get the copy. Photos and pictures become a PDF and are compared as well, but a colour profile inside a photo is left out, so colours can differ somewhat. The place, time and phone model hidden in a photo are left out. HEIC photos are stored as JPG of high quality in the copy.
- **What you find and copy is what the program recognised. It can be wrong, and the page does not show it.** After copying a figure, look at the page.
- Pages that can already be searched stay as they are; you are told which ones. A PDF with protected permissions, or with a damaged page, gets no copy. If the original has a digital signature, it is not valid in the copy.
- The copy is in the component's own folder, see "Where your files and texts are" below. From Ruyi 3.4 on, you can say "put it into D:\Contracts", and Ruyi copies it there; with an older Ruyi, fetch it yourself.
- While privacy protection is on, Ruyi does not read PDFs with hidden text, and that includes these copies. The original can be read as before.

## What it does not do

- It **does not read tables**. They come as lines of text, and a wide gap on paper stays a wide gap. An empty cell cannot be recognised for sure.
- It **does not read handwriting**, nor stamps or formulas. Vertical Chinese is read, but a horizontal title on the same page may come out garbled.
- Phone photos of bent or folded pages are not promised to work.
- HEIC photos are opened by Windows itself. It needs the HEIF Image Extensions and the HEVC Video Extensions. Some computers with Windows 11 have both, some do not. If they are missing, the component says so; get them from the Microsoft Store, or save the photo as JPG. No photo from a real iPhone was tried.
- A PDF with an opening password has to be unlocked first.
- Files on a network share (`\\server\…`) cannot be read. Copy them to this computer first.
- Nobody has checked the text. Compare figures and names with the page. Places without `[?]` can be wrong too.
- **Its accuracy on real scans has not been measured.** The numbers below come from drawn pages.

## Installing

Use the [component manager](../manager/README_EN.md); Ruyi 3.1 or later is needed. Then reopen Ruyi and say, for example: "Read the text in D:\Scans\contract.pdf."

The download is 22 MB for the program (63 MB on disk) and 30 MB for the models. While working it uses about 0.8 GB of memory and at most four processor threads.

## Where your files and texts are

- The original stays where it is. The component only reads it, and never copies or changes it. Its folder and name are kept in the file `job.json` in the folder of the job (each reading is one job).
- The text is stored in the open in `%LOCALAPPDATA%\RuyiToolbox\work\scan-text\jobs\<id>\text\`. "In the open" means not encrypted. To open it, paste `%LOCALAPPDATA%\RuyiToolbox\work\scan-text\jobs` into the address bar of File Explorer and press Enter; you see folders named by id, one for each job.
- A job that failed, for example because the USB stick was pulled out, leaves the finished part behind. Hand in the same file again and it goes on from there; a file whose content has changed is read from the start. Tell Ruyi to stop this job to delete the part that was left.
- Removing the component keeps these texts unless you choose to move them to the Recycle Bin as well.
- When Ruyi reads the text, it goes to the model you selected, under your current settings. A cloud model receives it.

## Measured

**On drawn pages, not on real scans.** 2026-12-24, AMD Ryzen 5 5500.

| Test | Result |
|---|---|
| 40 pages with known content | All 448 important figures right and in the right place. 0.14% of the characters wrong. The order of neighbouring pieces of text was right in 97.8%, in tables with merged cells only in 92% |
| 20 newer pages | 288 of 289 important figures right, and the wrong one was marked. 0.27% of the characters wrong |
| Marks for uncertain places | 4 of 1972 lines marked, 3 of them really wrong |
| 30 more pages that look like office paper: invoices, delivery notes, payrolls; 10 of them like photos, folded sheets and faxes | 868 of 875 figures and 1259 of 1269 pieces of text read right, 99.2% each. 4 of the 7 wrong figures lie under one red stamp |
| The same figures with the text recognition built into Windows | Only 60% right |
| The same page sideways or upside down, all four directions | The same text |
| Time per page | 90 pages, middle value 2.1 seconds, nine of ten pages under 3 seconds, the slowest 6.4 seconds (an attendance sheet of almost 300 lines). A PDF of 40 pages took 88 seconds from handing it in to the finished text. Other programs were using 53% to 82% of the processor at the time. 60 of them were measured again with other programs above 81%: the middle value was 3 seconds |

Drawn pages are easier than real scans. Do not read these numbers as the accuracy for scans.

## For developers

| Tool | Does |
|---|---|
| `scan_read` | Submits and returns an id at once. Arguments: `paths` (1 to 50 full paths), `pages` (with a single file), `searchablePdf`, `temporary` (deleted once the text was fetched or the job was stopped, otherwise after an hour, or the next time the component starts; for programs that only need the words), `idempotencyKey` |
| `scan_status` | Progress, or the files and the receipt when it is done |
| `scan_cancel` | Stops. While a backup, sync or virus scanner holds the files, it answers `scan.busy` (nothing was deleted) or `scan.text_kept` (the partial text is still there); try again a little later |
| `scan_text` | Reads the text in pieces, also for one file or some pages only. Arguments: `id`, `file`, `fromPage`, `toPage`, `next` |

For temporary jobs, `deletionPending: true` means the text was returned but some files remain. Cleanup will retry.

- Two models by PaddlePaddle, PP-OCRv6 small (Apache-2.0): one finds where the text is, one turns a line into characters.
- The steps around them are our own code, with numpy.
- ONNX Runtime is called through its C interface, using the DLL that sherpa-onnx brings. The Python package of ONNX Runtime needs the Visual C++ runtime, which a fresh Windows does not have.
- The list of characters (18,708) was compared with PaddlePaddle's official `inference.yml` (revision `b8f84f0b`), character by character. They are identical.
- Every finished page is written to `log.jsonl` and flushed. After an interruption, pages already read are not read again.
- Several files are one job with one id. Each has its own ending, and the result is put together when all are done. A file that brings the reader down twice is left out.
- The server and the worker are two processes, so the server always answers. When Ruyi closes, the worker ends too.
- The receipt holds digests, page numbers and file names only: no text, and not the name of the original.
- For the searchable PDF see `searchable.py`. From a PDF: PDFium puts one layer on each page, and the content of the page is not rewritten. From a picture: the PDF is written here, without losing a pixel. The font has no strokes, only sizes. Afterwards the look (scaled down to 700 pixels) and the place of the words are checked page by page; beyond 300 pages, the untouched ones by samples. If it fails, only this copy is missing; the text is delivered.

```powershell
cd scan-text
python -m pytest -q
```

The tests use a stand-in for the models, so no model has to be downloaded.
Packing: `python manager\pack.py scan-text`.
