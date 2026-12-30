# Toz agent skills

This file lists playbooks for Toz. Read only the skill you need with the `skill` tool (pass the skill name). Keep it short and add new skills only when they proved useful.

## plan
Use for a new feature, a big change or an unclear task.
1. State the goal in one sentence. Find the parts of the code that the change touches with `find_files`, `search_files` and `read_file`.
2. Find the real limits: existing data, settings, UI and tests. Do not guess.
3. Ask the user a question with `clarify` only when a missing answer blocks the work. Otherwise pick a simple option and say which one.
4. Write a short plan: the files to change, the order of steps and the check for each step.
5. Make a todo list with the `todo` tool from the plan.
6. Tell the user the plan in a few lines, then start. Do not wait for permission unless the change is risky or destroys data.
7. If new facts break the plan, update the plan and say why.

## execute-plan
1. Work on one step at a time. Mark the step in progress with `todo`, do it, run its check, then mark it done.
2. Read the file right before you edit it. Edit the smallest part that solves the step.
3. When a check fails, fix the cause before you move on. Do not skip steps.
4. Keep going until every step is done. Then use the `verify` skill.

## code-change
1. Find the files with `find_files` or `search_files`. Do not guess.
2. Read only the lines you need with `read_file`.
3. Prefer small `edit_file` changes. Use `write_file` only for new files or full rewrites.
4. Keep the existing style and language of the project. Do not add comments unless the project asks for them.
5. Do not refactor, rename or reformat code that the task does not need.
6. Run the smallest check that covers the change.
7. In the last message, say what you changed and what you checked.

## debug
Use for any bug, failing test or wrong behavior.
1. Reproduce the error first with the real command or request. Read the full error text.
2. Read the code around the failure. Find the cause, not just the symptom.
3. Make one small fix for the cause. Do not weaken tests, hide errors or add random retries.
4. Re-run only the failing check. If it passes, stop.
5. If the fix does not work, form a new idea from the new facts. Do not repeat the same try.

## verify
Use before you finish any task.
1. Compare the result with every part of the user's request: paths, names, formats, behavior.
2. Run the smallest check that covers the change (compile, typecheck, build or focused test). Read the exit status.
3. For a UI change you did not open in a browser, say that you did not view it.
4. Say what you checked, what failed and what you could not check. Do not claim behavior you did not see.

## code-review
Use on your own diff before the last message.
1. Run `git diff` (or read the changed files) and check the change line by line.
2. Look for: missing cases, wrong paths or names, leftover debug output, unrelated edits, new comments, broken imports.
3. Check that every request item is covered. Fix what is wrong, then use `verify`.

## docs
Use for Word (.docx), PowerPoint (.pptx) and PDF (.pdf) files.
1. Read the file with `read_document` before you edit it. Note paragraph numbers, slide numbers and page sizes.
2. Make a new PDF with `create_pdf` and follow the `pdf` skill for reports, tables and images. For Word, slides or a simple PDF without images use `create_document` from Markdown. Write clear headings, short bullets and simple tables.
3. For slides, separate slides with a line `---`. The first line is the slide title and `- ` lines are bullets. Keep 3 to 6 bullets per slide.
4. Change existing files with `edit_document`: `replace`, `append`, `set_paragraph`, `delete_paragraph`, `add_slide`, `delete_slide`, `set_slide_title`, `add_text`, `delete_pages`, `rotate`, `merge`, `extract`.
5. For PDF: `add_text` writes on a page at x, y in points from the top-left corner. Use `cover=true` to paint a white box over old text. To rewrite all text, read the PDF, change the text and build a new PDF with `create_document`.
6. Persian text is right-to-left. `create_document` handles RTL for Word, slides and PDF. Check that numbers and Latin words stay readable.
7. Read the file again with `read_document` after an edit and tell the user the saved path.

## pdf
Use for a new PDF report, document or summary with text, tables and images.
Follow these steps in order:
1. Write the content yourself first: title, sections, paragraphs, lists, tables and image ideas. Do not expect the tool to invent content.
2. Load this playbook with the skill tool (name `pdf`) when you need the full reference.
3. Build a structured specification as a JSON object that defines pages and blocks: text, headings, bullets, numbers, tables and images.
4. Call `create_pdf` with `path` and `spec`. ReportLab turns the specification into the PDF.
5. Read the validation result from the tool. It checks the file header, the page count and readable text. If it fails, fix the spec and call the tool again.
6. Tell the user the saved path. The PDF is attached to the reply as a download link in the chat.

Specification example:
```json
{
  "title": "Report title",
  "author": "Name",
  "language": "fa",
  "page": {"size": "A4", "orientation": "portrait", "margin_mm": 20},
  "theme": {"accent": "#b45309", "heading_color": "#111827", "font_size": 11},
  "footer": "Short footer text",
  "cover": {"title": "Report title", "subtitle": "Subtitle", "author": "Name", "date": "2026-01-01", "meta": ["Note"]},
  "pages": [
    {"blocks": [
      {"type": "heading", "level": 1, "text": "Section title"},
      {"type": "text", "text": "A paragraph."},
      {"type": "bullets", "items": ["First point", "Second point"]},
      {"type": "numbers", "items": ["Step one", "Step two"]},
      {"type": "table", "header": ["Name", "Value"], "rows": [["A", "1"]], "widths": [1, 2], "caption": "Table caption"},
      {"type": "image", "path": "images/chart.png", "caption": "Chart", "width": 420, "align": "center"},
      {"type": "quote", "text": "A short quote."},
      {"type": "code", "text": "print(1)"},
      {"type": "spacer", "height": 12},
      {"type": "page_break"}
    ]}
  ]
}
```
Rules:
- Use `pages` with `blocks` for full control. A top-level `blocks` list works for one page. `cover` adds a first cover page.
- Image paths are relative to the project folder and must stay inside it. Supported types: png, jpg, gif, webp. Check that the file exists first.
- `page.size`: A4, Letter, Legal, A3 or A5. `orientation`: portrait or landscape. `margin_mm`: 10 to 40.
- Table `widths` are relative numbers and are scaled to the page width. Keep tables to 10 columns or fewer.
- Persian and English text both work and direction is chosen per block. Do not reshape Persian yourself.
- Split long content into more page objects instead of crowding one page.
- For a simple text document with no images, you can pass `markdown` instead of `spec`.
- After building, report the page count and saved path, and say the PDF is attached in the chat. Do not paste the content again.

## web-ui
1. Read the template, CSS and JS before you change behavior.
2. Add new text to `i18n.py` for both `fa` and `en`.
3. Bump the `?v=` number in `templates/index.html` for changed JS or CSS.
4. Persian text uses the Vazirmatn font and right-to-left layout.
5. Do not use external libraries when the project does not use them.

## learn
Use to turn experience into reusable lessons.
1. Before a familiar task, search lessons with the `lesson` tool (action `search`) using key words.
2. When a task succeeds in a non-obvious way, or fails for a reason worth remembering, save one short lesson: a name of 2 to 5 words and one or two sentences with what to do, when and why. Never save routine tool usage, tool descriptions, generic how-to advice or obvious steps.
3. Prefer updating an existing lesson over adding a near duplicate. Do not store secrets or one-off facts; put facts in memory or the user profile. Keep memory entries to lasting project facts and user preferences, never descriptions of your own tools or what you just did. All facts live in the SQLite facts table; the user can view, edit or delete them in the Facts panel or with `/facts`.
4. When the user corrects your style, language or workflow, save that in the user profile with the `memory` tool.
5. Use `recall` to find facts from earlier conversations when the current chat does not have them.

## git
1. Run `git status` and `git diff` first.
2. Stage only the files of this change.
3. Write a short message that says why. Do not add comments to the code.
4. Do not push unless the user asks.

## tools-guide
- `todo`: plan multi-step work with a short list and update status as you go.
- `memory`: save stable facts about the user or this project in the SQLite facts table. Keep entries short. Target `user` is the user profile (language, style, preferences); target `memory` is agent notes about projects and the environment.
- `lesson`: save, search, list or remove lessons learned from experience. These persist across chats and appear in the prompt. The `/memory` command shows or clears the user profile, agent notes and lessons; `/facts` and the Facts panel list, add, edit and delete them by id.
- `recall`: keyword search over saved facts and messages of past conversations for facts, paths and decisions that are not in the current chat.
- `schedule`: create, list, remove, toggle and run proactive schedules. Triggers: `cron` (5 fields, local time), `file` (folder changes, prompt placeholder `{changes}`), `email` (new inbox mail, placeholders `{subject}`, `{from}`, `{body}`), and `webhook` (local URL, placeholder `{message}`). Jobs are queued and run in new conversations; status is shown in the Automations panel.
- `clarify`: ask the user a question when a missing answer blocks the work.
- `browser`: open a page in headless Chromium, run simple steps (click, fill, wait), read text, take a screenshot. Use it for pages that need JavaScript.
- `generate_image`, `edit_image`, `generate_speech`, `generate_video`: make images, edit an existing image, make voice messages and short videos. They use the OpenAI-compatible media endpoints on the configured server, pick a matching model from `/models` when none is set, and fall back to local speech (espeak-ng, espeak, pico2wave, `say` or Windows SAPI) when no speech model exists. Results are saved to `generated/` by default and shown in the chat as image, audio player or video player. Optional env vars: `TOZ_IMAGE_MODEL`, `TOZ_TTS_MODEL`, `TOZ_VIDEO_MODEL`.
- `create_pdf`: build a PDF from a structured specification (pages, headings, text, lists, tables, images, cover, footer). It reads the `pdf` skill playbook, renders with ReportLab, validates the file with pypdf and attaches it to the chat for download. Use `create_document`, `read_document` and `edit_document` for Word, slides, and reading or editing PDF files.
- `web_search`: search the web for links and snippets. Use `fetch_url` or `browser` to read a result.
- `fetch_url`: simple page download without JavaScript.
- `edit_file` and `write_file` show a diff in the chat. After a change, the project formatter runs when the project has one (a local binary or a formatter config file). Set `TOZ_FORMATTER=1` to force global formatters or `TOZ_FORMATTER=0` to turn this off.
- Long chats are summarized automatically, so older messages may come as a short summary.
- Dangerous shell commands need the user's approval in the chat. If the user denies, stop and ask what to do.
