# SmartCV-SSBU

https://github.com/user-attachments/assets/f1c46930-3639-43b1-b6b0-a7d512f58d5a

SmartCV-SSBU is a tool designed to provide data on Super Smash Bros. Ultimate matches without the need for installing mods on your Nintendo Switch, or the need for a powerful PC to read game data in real time. 

It's a project that uses pixel detection to recognize certain situations in the game to take the opportunity to read data from using OCR. Due to this, it's able to gather enough data to report the results on a match (some assumptions given). Look for the **How does it work?** section to get a more in-depth explanation.

## Requirements
- [OBS (does not necessarily need to be streaming)](https://obsproject.com/download)
- Your copy of Super Smash Bros. Ultimate must be in **English** (other languages coming soon)

## Step 1: Installation
- Download the compiled release.zip [here](https://github.com/skpeter/smartcv-ssbu/releases).
- You can skip to step 2 from here.

### Source install (optional)
- Download **source.zip** from the [latest release](https://github.com/skpeter/SmartCV/releases/latest/download/source.zip). Do not use GitHub's auto-generated "Source code" zip — it is missing the `core` files.
- Install Python if you haven't done so already [here](https://www.python.org/downloads/). **Recommended version is 3.12**.
- Open a command prompt terminal on the installed directory and type `pip install -r core/requirements.txt`
- First run downloads PaddlePaddle into AppData (CPU, or GPU cu126 when an NVIDIA GPU is detected). Optional: install a matching wheel yourself from the [Paddle install docs](https://www.paddlepaddle.org.cn/install/quick) before launch.

## Step 2: Setup
The first time you run SmartCV, it asks whether to capture the game from OBS or from a game window, and then for the name of your OBS source or game window. Your answers are saved to `config.ini`.

If you're using OBS, **make sure OBS Websocket is enabled** (in OBS, under Tools > WebSocket Server Settings). If it has a password, or doesn't use the default port, set `password` and `port` under `[obs]` in `config.ini`.

Optional: `width` and `height` in `config.ini` are the resolution of the image OBS sends. You can lower them to save some CPU usage (keep a 16:9 aspect ratio), but some things may not behave like normal if you do.

### Step 3: Usage
- To run the app, open `smartcv.exe` (release zip) or a launch script (source): `smartcv.bat` (Windows), `smartcv.sh` (Linux), `smartcv.command` (macOS). Git clone: same files live under `core/`.
**From here all you need to do is follow the on-screen instructions for the game detection to start.**
**If using OBS, make sure it is open and do not disable the game capture source!**

## Troubleshooting
- **When I run the app it says a bunch of code that ends with `ModuleNotFoundError: No module named 'paddle'` (or paddleocr)! What do I do?**

First launch needs internet to download PaddlePaddle into `%LOCALAPPDATA%\SmartCV\paddle`. OCR models download into `%LOCALAPPDATA%\SmartCV\paddle\paddlex`. Check the console for setup errors. Delete that paddle folder (and `paddle-cpu` next to it, if present) and rerun to force setup again (wheels and models). For source installs, also confirm `pip install -r core/requirements.txt` completed (`paddleocr` is required; `paddlepaddle` is bootstrapped on first run).

## Where do I use this?
SmartCV opens a websocket server (on port 6565 by default) to send data to.
As of this writing, only [S.M.A.R.T.](https://skpeter.github.io/smart-user-guide) has integrations to it. If you want to integrate SmartCV into your own app, you can look at what the data output looks like on the example JSON files.

## Known Issues

- The app doesn't know how to differentiate handwarmers from actual matches. [S.M.A.R.T.](https://skpeter.github.io/smart-user-guide) (the companion app) has a workaround for this at the moment.

## How does it work?

Explanation coming soon

## Check out also:
- [SmartCV-RoA2 for Rivals of Aether II](https://github.com/skpeter/SmartCV-RoA2)

## Contact

[I am mostly available on my team's Discord Server if you'd like to talk about SmartCV or have any additional questions.](https://discord.gg/zecMKvF8b5)
