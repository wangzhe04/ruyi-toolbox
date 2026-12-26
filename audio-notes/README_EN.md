# audio-notes: long recordings to text

[中文](README.md) · **English**

Turns recordings of meetings, interviews and lectures into timed text and subtitles. Everything happens on your PC, without a network and without a graphics card.

## What it does

- Recordings of up to two hours: wav, mp3, m4a, aac, flac, wma, and the sound of mp4 and mov videos.
- Chinese, English, Japanese, Korean and Cantonese, also mixed.
- Full text (txt), data (json) and subtitles (srt and vtt, two common kinds of subtitle file). Recordings longer than 20 minutes are also split into parts of 15 to 20 minutes, cut at pauses.
- You may shut down the PC or close Ruyi at any time. Ask for the same job again and it goes on where it stopped.
- You can stop it at any time. The text recognised so far is then deleted. A finished transcript is not touched.
- You may rename or move the recording while it is being worked on. The job is finished all the same.

## What it does not do

- It **does not tell speakers apart**.
- Times are the approximate start and end of each sentence, not of each word.
- Nobody has checked the text. Look at names, numbers and special terms yourself. Words spoken softly or far from the microphone can be missed, and several people talking at once cause many mistakes.
- You cannot give it a list of names or terms in advance: the model does not support that.
- A half-copied recording can only be noticed if the file itself states its full length: WAV, m4a and mp3 with a length table do. For others you are told that completeness could not be checked.
- **Its accuracy on real meetings has not been measured.** The numbers below come from synthetic speech and from short samples that ship with the models.

## Installing

Use the [component manager](../manager/README_EN.md), reopen Ruyi and say, for example: "Turn D:\Recordings\weekly.m4a into text."

The program needs about 80 MB and the speech model 229 MB. If live speech recognition is installed, the model is shared and takes no extra space. While working it uses about 0.7 GB of memory and at most four processor threads.

## Where your recordings and texts are

- The recording stays where it is. The component only reads it.
- The text is stored in the open in `%LOCALAPPDATA%\RuyiToolbox\work\audio-notes\jobs\<id>\notes\`. "In the open" means not encrypted. To open it, paste `%LOCALAPPDATA%\RuyiToolbox\work\audio-notes\jobs` into the address bar of File Explorer and press Enter; you see folders named by id, one for each job.
- A transcription that failed, for example because the USB stick was pulled out, leaves the finished part behind. Hand in the same recording again and it goes on from there, or tell Ruyi to stop this transcription to delete it.
- Removing the component keeps these texts unless you choose to move them to the Recycle Bin as well.
- When Ruyi reads the text, it goes to the model you selected, under your current settings. A cloud model receives it.

## Measured

2026-12-23, AMD Ryzen 5 5500, using four threads. The PC was doing other work during the tests, and its processor was fully busy most of the time.

| Test | Result |
|---|---|
| An m4a of 118.9 minutes, joined from the short real speech samples that ship with the models | 17.7 minutes, 1371 sentences, 7 parts. None of the 967 samples is missing. At most about 0.7 GB of memory, no network connection at any time |
| Accuracy of the times | The average offset is the same in the first and in the last half hour, so the times do not drift |
| 40 synthetic sentences, 777 characters, joined to 3.8 minutes | 1.80% of the characters wrong; 1.54% when each sentence is recognised on its own. 1.93% with strong noise added |
| 17 sentences with every pause removed, 69.5 seconds without a stop | 3.0% wrong, nothing missing |
| Five minutes each of white noise, mains hum, clicks and a melody | None was taken for speech |
| A recording of 21 minutes, ended by force four times and continued | 225 sentences, the same as without interruption. Times differ by less than 0.2 seconds, a few words come out differently |
| Stopping | Usually within half a second; at most 4.7 seconds on a very busy PC |

Synthetic speech and short samples are much easier than a real meeting. Do not read these numbers as the accuracy for meetings.

## For developers

| Tool | Does |
|---|---|
| `notes_transcribe` | Submits and returns an id at once. Arguments: `path`, `language`, `idempotencyKey` |
| `notes_status` | Progress, or the files and the receipt when it is done |
| `notes_cancel` | Stops within five seconds. While a backup, sync or virus scanner holds the files, it answers `notes.busy` (nothing was deleted) or `notes.text_kept` (the partial text is still there); try again a little later |
| `notes_read` | Reads the text in pieces, also for a time range |

- Sound is decoded by Media Foundation, which is part of Windows. There is no third-party decoder: the PyAV wheels contain x264 and x265, which are GPL.
- Silero VAD finds the places where somebody speaks, then SenseVoice recognises them one by one. Places without speech are not recognised, so silence does not turn into text.
- When somebody talks without a pause, a piece is at most 25 seconds long. It is cut at the quietest place between 10 and 25 seconds, and the next piece begins exactly there.
- A piece is divided into sentences by the punctuation and the times that the model gives. Sentences longer than 12 seconds are divided again at a comma.
- Every finished piece is written to `log.jsonl` and flushed. After an interruption the sound is decoded again from the start, but only the missing part is recognised.
- An mp3 does not state its length, and the estimate of Windows can be several times too long. So the component counts the frames first.
- The server and the worker are two processes, so the server always answers. When Ruyi closes, the worker ends too.
- The receipt holds digests, times and file names only: no text, and not the name of the recording.

```powershell
cd audio-notes
python -m pytest -q
```

The tests use a stand-in for the speech model and make their own sounds. One of them ends the process by force again and again and then compares the result byte by byte with an undisturbed run.
Packing: `python manager\pack.py audio-notes`.
