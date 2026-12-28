# Component manager

[中文](README.md) · **English**

Installs, checks, updates, rolls back and removes the optional components of Ruyi Workbench. It starts with a double click. The PC needs no Python, and no network if the packages and models are at hand. The menu is in Chinese.

## How to use it

1. Extract the whole `RuyiToolbox-<version>-Windows-x64.zip`.
2. Double-click `组件管理器.cmd`. Windows may say "Windows protected your PC" the first time: choose "More info", then "Run anyway".
3. Type a number and press Enter.
4. Reopen Ruyi when it is done.

Later you can start it from `%LOCALAPPDATA%\RuyiToolbox\组件管理器.cmd`. You may delete the extracted folder. For an update, put the new package into the `packages` folder next to it.

| Menu | What it does |
|---|---|
| 1 Install or update | Shows size, graphics card, whether your text is stored on disk, whether anything leaves the computer, and the licenses. Installs after you agree |
| 2 Check | Checks that the files are there and have the right size, and starts each component once. It does not compare their contents: if you suspect a damaged file, install the package again, which does |
| 3 Roll back | Returns to the previous version, or to what you installed yourself before the manager |
| 4 Remove | Three ways: switch off only; delete the program and keep your work; delete the program and move your work to the Recycle Bin |
| 5 Clean up downloads | Deletes interrupted downloads and also removes completed model files from the download cache. Installed components keep their own copies, but reinstalling them or adding models later may download the models again |

## If the power fails or the window is closed

Start it again. A new version is put in place completely and tested before the registration is replaced, so the component you had keeps working.

## If you installed speech recognition yourself before

Choose 1. Your old folder is not touched. Identical models and runtime libraries are reused without a download and take no extra space. As long as the old folder exists, you can switch back to it.

The GPU version of speech recognition (`asr-shim`) can only be taken over this way for now, because its runtime has several GB and is not in the package. On a new PC, install it once as [its guide](../asr-shim/README_EN.md) describes.

## Common messages

| Message | What to do |
|---|---|
| A model is missing | The menu asks whether to download it, and whether from the original site huggingface.co or from ModelScope in China, modelscope.cn (`--from modelscope.cn` on the command line). If the download stops, try again; it continues |
| "… 没有回应，改从 … 下载" (… does not answer, trying …) | Nothing to do: the manager has changed to another site. Every file is compared with the list, wherever it comes from |
| The path is too long | Choose a short, empty place: open a terminal in this folder and run `.\组件管理器.cmd --root D:\RuyiToolbox`. It is remembered |
| The folder already contains other things | Choose a new or empty folder. The manager does not touch what is there |
| Files are in use | Close Ruyi and start the manager again. It finishes the job |
| Update the component manager first | A new package needs a new manager. Download the new `RuyiToolbox` archive, extract it and double-click `组件管理器.cmd` in it. It replaces the copy you have; installed components stay as they are |
| The new version did not pass the check | It was not activated and the old one still works. Please send us the result of the check |

## For developers

The package format, packing and the license check are described in [docs/14](../docs/14-component-packages.md) (Chinese).

```powershell
cd manager
python -m pytest -q
```

The tests end the manager by force at every step and check that the registration Ruyi sees still works and that the next start cleans up and finishes. Standard library only, no network, and your own user folder is not touched.
