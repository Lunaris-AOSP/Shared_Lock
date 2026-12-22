# Share a design

> **Submissions are closed for now.** Only people with access to this repository can send designs.

## 1. Save it

- **Lock screen:** open LockStyles, go to **All lock screens** and swipe down on the one you want to share.
- **Clock only:** open the clock in Clock Maker and share or save it.

## 2. Take a screenshot

Take it on your real lock screen, with notifications hidden. Don't crop it.

## 3. Send it

[Fill in this form](https://github.com/Lunaris-AOSP/Shared_Lock/issues/new?template=design.yml) and attach the file and the screenshot. Your design is checked and published automatically, usually within a few minutes. If something is wrong, you get a comment that says what to fix. Edit the issue and it is checked again.

## Before you send it

- Everyone can see and download your wallpaper, images, fonts and text, so leave out anything private.
- Only share things you made or have permission to share.
- Keep it suitable for all ages and under 10 MB.

## Prefer a pull request?

Fork this repository and run:

```sh
pip install -r requirements.txt
python tools/gallery.py add Ice.lockscreen.zip screenshot.jpg \
    --name "Ice" --author "Your name" --category anime
```

Commit the new folder in `designs/` and open a pull request. See [`designs/ice`](designs/ice) for an example. You don't need to change `index.json`.

You can also add `--description "..."` and up to eight `--tag` options. The categories are `minimal`, `photo`, `depth`, `dark`, `colourful`, `nature`, `anime` and `clocks`.

## If the check fails

| Message | What to do |
| --- | --- |
| contains EXIF metadata | An image in your clock may include your location. Take a screenshot of that image, use it in the clock instead and save the design again |
| a font is missing | The font was deleted from your phone. Choose another one and save the design again |
| larger than 10 MB | Use fewer or smaller images |
| must be a full portrait screenshot | Use an uncropped screenshot |
