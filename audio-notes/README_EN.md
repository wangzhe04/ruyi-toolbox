# audio-notes: long recordings to text

[中文](README.md) · **English**

Turns recordings of meetings, interviews and lectures into timed text and subtitles. Everything happens on your PC, without a network and without a graphics card.

## What it does

- Recordings of up to two hours: wav, mp3, m4a, aac, flac, wma, and the sound of mp4 and mov videos.
- Chinese, English, Japanese, Korean and Cantonese, also mixed.
- Full text (txt), data (json) and subtitles (srt, vtt). Recordings longer than 20 minutes are also split into parts of 15 to 20 minutes, cut at pauses.
- You may shut down the PC or close Ruyi at any time. Ask for the same job again and it goes on where it stopped.
- You can stop it at any time. The text recognised so far is then deleted.

## What it does not do

- It **does not tell speakers apart**.
- Times are the start and end of each sentence, not of each word.
- Nobody has checked the text. Look at names, numbers and special terms yourself. Words spoken softly or far from the microphone can be missed.
- You cannot give it a list of names or terms in advance: the model does not support that.
- **Its accuracy on real meetings has not been measured.** The numbers below come from synthetic speech and from short samples that ship with the models.

## Installing

Use the [component manager](../manager/README_EN.md), reopen Ruyi and say, for example: "Turn D:\Recordings\weekly.m4a into text."

The program needs about 80 MB and the speech model 229 MB. If live speech recognition is installed, the model is shared and takes no extra space. While working it uses about 0.7 GB of memory and at most four processor threads.

## Where your recordings and texts are

- The recording stays where it is. The component only reads it.
- The text is stored in the open in `%LOCALAPPDATA%\RuyiToolbox\work\audio-notes\jobs\<id>\notes\`.
- Removing the component keeps these texts unless you choose to move them to the Recycle Bin as well.
- When Ruyi reads the text, it goes to the model you selected, under your current settings. A cloud model receives it.

## Measured

2026-12-23, AMD Ryzen 5 5500, using four threads. Other programs kept the PC fully busy during the tests; normally it is faster.

| Test | Result |
|---|---|
| An m4a of 118.9 minutes, joined from the short real speech samples that ship with the models | 37.6 minutes, 1318 sentences, 7 parts. At most about 0.7 GB of memory, no network connection at any time |
| Accuracy of the times | The average offset in the first and in the last half hour differs by 2 milliseconds |
| 40 synthetic sentences, 777 characters, joined to 3.8 minutes | 1.80% of the characters wrong; 1.54% when each sentence is recognised on its own. 1.93% with strong noise added |
| Five minutes each of white noise, mains hum, clicks and a melody | None was taken for speech |
| Ended by force on the way, then continued | Every finished sentence is kept, the rest is added |
| Stopping | Within 0.2 seconds; at most 4.7 seconds on a very busy PC |

Synthetic speech is much easier than a real meeting. Do not read these numbers as the accuracy for meetings.

## For developers

| Tool | Does |
|---|---|
| `notes_transcribe` | Submits and returns an id at once. Arguments: `path`, `language`, `idempotencyKey` |
| `notes_status` | Progress, or the files and the receipt when it is done |
| `notes_cancel` | Stops within five seconds |
| `notes_read` | Reads the text in pieces, also for a time range |

- Sound is decoded by Media Foundation, which is part of Windows. There is no third-party decoder: the PyAV wheels contain x264 and x265, which are GPL.
- Silero VAD finds the places where somebody speaks, then SenseVoice recognises them one by one. Places without speech are not recognised, so silence does not turn into text.
- Every finished sentence is written to `log.jsonl` and flushed. After an interruption the sound is decoded again from the start, but only the missing part is recognised.
- The server and the worker are two processes, so the server always answers. When Ruyi closes, the worker ends too.
- The receipt holds digests, times and file names only: no text, and not the name of the recording.

```powershell
cd audio-notes
python -m pytest -q
```

The tests use a stand-in for the speech model and make their own sounds. One of them ends the process by force again and again and then compares the result byte by byte with an undisturbed run.
Packing: `python manager\pack.py audio-notes`.
