# Toz agent skills

This file lists playbooks for Toz. Read only the skill you need with the `skill` tool (pass the skill name). Keep it short and add new skills only when they proved useful.

## code-change
1. Find the files with `find_files` or `search_files`. Do not guess.
2. Read only the lines you need with `read_file`.
3. Prefer small `edit_file` changes. Use `write_file` only for new files.
4. Keep the existing style and language of the project. Do not add comments unless the project asks for them.
5. Run the smallest check that covers the change.
6. In the last message, say what you changed and what you checked.

## debug
1. Reproduce the error first with the real command or request.
2. Read the full traceback and the code around it.
3. Fix the cause. Do not hide errors or weaken tests.
4. Re-run only the failing check. If it passes, stop.

## web-ui
1. Read the template, CSS and JS before you change behavior.
2. Add new text to `i18n.py` for both `fa` and `en`.
3. Bump the `?v=` number in `templates/index.html` for changed JS or CSS.
4. Persian text uses the Vazirmatn font and right-to-left layout.
5. Do not use external libraries when the project does not use them.

## git
1. Run `git status` and `git diff` first.
2. Stage only the files of this change.
3. Write a short message that says why. Do not add comments to the code.
4. Do not push unless the user asks.

## tools-guide
- `todo`: plan multi-step work with a short list and update status as you go.
- `memory`: save stable facts about the user or this project. Keep entries short.
- `clarify`: ask the user a question when a missing answer blocks the work.
- `browser`: open a page in headless Chromium, run simple steps (click, fill, wait), read text, take a screenshot. Use it for pages that need JavaScript.
- `generate_image`, `edit_image`, `generate_speech`, `generate_video`: make images, edit an existing image, make voice messages and short videos. They use the OpenAI-compatible media endpoints on the configured server, pick a matching model from `/models` when none is set, and fall back to local speech (espeak-ng, espeak, pico2wave or Windows SAPI) when no speech model exists. Results are saved to `generated/` by default and shown in the chat as image, audio player or video player. Optional env vars: `TOZ_IMAGE_MODEL`, `TOZ_TTS_MODEL`, `TOZ_VIDEO_MODEL`.
- `web_search`: search the web for links and snippets. Use `fetch_url` or `browser` to read a result.
- `fetch_url`: simple page download without JavaScript.
- `edit_file` and `write_file` show a diff in the chat. After a change, the project formatter runs when the project has one (a local binary or a formatter config file). Set `TOZ_FORMATTER=1` to force global formatters or `TOZ_FORMATTER=0` to turn this off.
- Long chats are summarized automatically, so older messages may come as a short summary.
- Dangerous shell commands need the user's approval in the chat. If the user denies, stop and ask what to do.
