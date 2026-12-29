# توز

[English](README.en.md) | فارسی

توز یک ایجنت هوش مصنوعی محلی است که روی لپ‌تاپ لینوکسی، ویندوزی یا مک تو اجرا می‌شود. ظاهر آن همان وب‌اپ گفتگوی تیره و مینیمال است، اما پشت آن یک ایجنت کامل با ابزار، فرمان و اتصال به هر سرور سازگار با OpenAI کار می‌کند.

## امکانات

- Connect to any OpenAI-compatible server with a server URL (Base URL), API key and model name. Set them in the Settings button in the sidebar or with environment variables.
- Agent tools: run shell commands, read, write and edit files, list folders, search text in files and fetch web pages.
- Live replies and every tool call with its input and result shown in the chat.
- Slash commands with autocomplete in the message box: `/help`, `/models`, `/model`, `/status`, `/tools`, `/workspace`, `/clear`, `/compact`, `/memory`, `/facts`, `/stats`, `/lang`, `/export`.
- Self-evolution and learning from experience: after each important turn, the agent does a short review and saves stable notes in memory or in "learned lessons". On later tasks it searches and uses related lessons first, so it repeats fewer mistakes and takes fewer steps. Set `TOZ_LEARN=0` to turn this off.
- Long-term memory and personalization: chat history, settings and your preferences are stored in SQLite. Facts (your profile, the agent's notes and learned lessons) live in the `facts` table of the same database and are given to the model in every chat. The Facts panel in the sidebar (or `/facts`) shows all of them and lets you add, edit or delete each fact. The `recall` tool uses keyword search over facts and past conversations, and `/memory` shows or clears memory. Old `instance/memories/` files are imported once into the table.
- Proactive work: schedules (cron), file-change triggers, new-email triggers over IMAP and webhook triggers, with a job queue that shows status. Run them from the Automations panel in the sidebar or ask the agent in chat.
- Lower token cost over time: the fixed part of the system prompt is separate from memory so server caching works better, long chats are summarized automatically, the agent reuses memory and learned lessons instead of rediscovering things, and the average tokens per reply is shown in `/stats` and the stats panel with a comparison to last week.
- Send images in chat: paste (Ctrl+V), drag and drop, or pick a file with the image button. Images are resized for the model and sent only with that message; later messages keep a short path so `view_image` can look again.
- Message queue with `/q`: the message is sent after the agent finishes. You can see queued messages and edit or delete them until they are sent. If you send a normal message while the agent is busy, the app asks whether to deliver it now or keep it in the queue.
- Saved conversations in SQLite, rename and delete, stats with a chart.
- In long chats, old messages are summarized automatically so the model always sees only the summary and recent messages. `/compact` does the same by hand. The token count and duration of each reply appear next to its clock time, and `/status` shows the conversation token total and summary state.
- Fully close the app from the "Quit Toz" button in the sidebar. It stops the local server and any running agent work.
- Persian (right-to-left) and English (left-to-right) interface.

## Install with one command

On Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.sh | bash
```

On Windows (in cmd or PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

In PowerShell you can also use:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/install.ps1 | iex
```

In PowerShell the word `curl` points to another command, so write `curl.exe`.

After install, "Toz Agent" appears in your app list: in the applications menu and on the desktop on Linux, in the Start Menu, on the desktop and in installed apps on Windows, and in Launchpad and Spotlight on macOS. Open it, or run `toz` in a new terminal, to start the app and open the browser.

If Toz is already installed and you run the install command again, it only updates Toz and does not install it from scratch.

## Install with pip

You need Python 3.10 or newer and pip. A virtual environment is recommended:

```bash
python3 -m venv toz-env
source toz-env/bin/activate
pip install "git+https://github.com/ShayanCoder710/Toz-Agent.git"
toz
```

On Windows (PowerShell):

```powershell
py -m venv toz-env
.\toz-env\Scripts\Activate.ps1
pip install "git+https://github.com/ShayanCoder710/Toz-Agent.git"
toz
```

You can also clone the repository and run `pip install .` inside the clone.

This installs the `toz` command with these subcommands:

- `toz` — start Toz and open the browser
- `toz help` — show help
- `toz update` — update with `pip install --upgrade` from the GitHub repository
- `toz doctor` — check dependencies
- `toz uninstall` — show the pip uninstall command

With a pip install, chat history, settings, uploads and memory are kept in `~/.toz` (`%USERPROFILE%\.toz` on Windows), not in the repository. Set `TOZ_DATA_DIR` to use another folder. The app still needs `git` for `toz update`, Node.js for the browser tool and `ffmpeg`/`espeak-ng` for local speech if you want those tools.

## Update

After a one-command install, on Linux or macOS (on Windows use `toz` in cmd) run:

```bash
toz update
```

Or run the update script directly.

On Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.sh | bash
```

On Windows (in cmd or PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

In PowerShell you can also use:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/update.ps1 | iex
```

New files are fetched and dependencies are installed again. Then close the app and open it again.

## Commands

After a one-command install these commands are available (in cmd on Windows):

- `toz` — start Toz and open the browser
- `toz help` — show this list
- `toz update` — update Toz
- `toz doctor` — check dependencies
- `toz uninstall` — remove Toz and all its data

With a pip install the subcommands are the same, but `toz update` uses pip.

## Check dependencies

To see which tool works and what is missing, run:

```bash
toz doctor
```

It groups checks under Runtime, Browser and Speech and media, marks each item with ✓ (ready), ○ (optional) or ✗ (missing), uses color in a terminal and ends with a short count and a list of what to install. On Windows run `toz doctor` in cmd.

## Remove

After a one-command install, run `toz uninstall` on Linux or macOS, or in cmd on Windows. It removes everything, including chats and settings.

Or run the uninstall script directly.

On Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.sh | bash
```

On Windows (in cmd or PowerShell):

```powershell
curl.exe -fsSL https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.ps1 | powershell -NoProfile -ExecutionPolicy Bypass -Command -
```

In PowerShell you can also use:

```powershell
irm https://raw.githubusercontent.com/ShayanCoder710/Toz-Agent/main/scripts/uninstall.ps1 | iex
```

This removes the shortcuts, the `toz` command and the `~/Toz-Agent` folder (on Windows `%USERPROFILE%\Toz-Agent`) together with chats and settings. It asks for confirmation first. To skip the question on Linux or macOS use `| bash -s -- --yes`. On Windows you can also remove it from installed apps.

For a pip install run `pip uninstall toz-agent`, and delete `~/.toz` if you also want to remove chats, settings and memory.

## Run from source

On Linux or macOS:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

On Windows (in PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```

Then open `http://127.0.0.1:7171`. On Windows, if Python is not known by `python`, use `py`.

## Connection settings

Enter the server URL, API key, model name and workspace folder in Settings. Use "Load models" to get the server's model list. Pick the model effort next to the input box from low, medium, high, max and ultra; it is sent to the server as `reasoning_effort`. The workspace is the local folder where tools work; the project root is the default for a one-command install, and `~/.toz` for a pip install.

In Settings you can save several model profiles (for example Agnes and GLM, each with its own URL, key and model). Click a profile to activate it. Use the pencil and trash buttons to edit or delete a profile.

You can also set these values with environment variables:

- `TOZ_BASE_URL`
- `TOZ_API_KEY`
- `TOZ_MODEL`
- `TOZ_WORKSPACE`
- `TOZ_SECRET_KEY`
- `TOZ_LEARN` (`0` turns automatic learning off)
- `TOZ_DATA_DIR` (folder for chats, uploads and memory)

## Schedules, triggers and email

Toz can work without a prompt. Open Automations in the sidebar, or ask in chat, for example "every morning summarize this folder":

- Time: a 5-field cron expression in local time, such as `0 8 * * *` for every day at 08:00.
- File change: watches the workspace folder or a subfolder and runs after a short pause when files are added, changed or removed. The prompt can use `{changes}`.
- New email: checks the INBOX over IMAP and runs for each new message, with an optional keyword filter. The prompt can use `{subject}`, `{from}`, `{date}` and `{body}`.
- Webhook: gives a local URL (`/api/triggers/<token>`). A POST to it queues a run and the prompt can use `{message}`.

Every run goes into a job queue and shows its status: queued, running, done, failed or cancelled. From the panel you can run a schedule now, turn it off, cancel or delete a job, and open the conversation a job created. Scheduled runs run on their own: they do not ask questions and never auto-approve a tool.

Email settings are in the Settings panel: address, app password, IMAP server and port. Leave the server empty to use `imap.<your email domain>`, then press "Test email connection". The password is stored in your local database only.

## Tools

- `run_command`: run a shell command in the workspace with a timeout. Bash on Linux/macOS, PowerShell (or cmd) on Windows.
- `read_file`: read a file with line numbers.
- `write_file`: create or overwrite a file.
- `edit_file`: replace exact text in a file.
- `list_directory`: list files and folders.
- `search_files`: search a regular expression in files.
- `find_files`: find files by glob pattern.
- `fetch_url`: fetch the text of a web address.
- `web_search`: search the web for links and snippets.
- `generate_image`: make an image from a text prompt.
- `edit_image`: edit an existing image (change background, remove or add objects, restyle).
- `generate_speech`: make a voice message from text; falls back to a local engine (espeak-ng/espeak/pico2wave on Linux, Windows SAPI on Windows, `say` on macOS).
- `browser`: open a page in headless Chromium, read text or take a screenshot. Needs Node.js, the `playwright` package and a Chromium, Chrome or Edge browser.
- `generate_video`: make a short video from a text prompt.
- `create_document`, `read_document`, `edit_document`: make, read and edit Word (`.docx`), PowerPoint (`.pptx`) and PDF files offline, including right-to-left Persian text.
- `memory`: save, edit or remove stable notes in the user profile (`user`) and agent memory (`memory`) in the `facts` table.
- `lesson`: save, search, list or remove learned lessons that apply in every chat.
- `recall`: keyword search over saved facts and past conversation messages for old decisions, paths and preferences.
- `schedule`: create, list, remove, toggle and run proactive schedules and triggers (cron time, file change, new email, webhook), and queue a run.

Generated images, audio and videos are shown in the chat. Tools only work inside the workspace and reject paths outside it.

## Structure

- `app.py`: app entry point, Socket.IO events and chat logic.
- `toz_cli.py` and `pyproject.toml`: pip package and the `toz` command.
- `config.py`: app settings.
- `extensions.py`: Flask extensions such as the database.
- `models/`: database models.
- `services/`: agent, model client, tools, commands, facts storage (`facts.py`), automation and email (`automation.py`), memory, learning and translations.
- `blueprints/`: Flask blueprints for routes.
- `scripts/`: install, run and launcher scripts.
- `templates/` and `static/`: chat page, CSS and JavaScript.