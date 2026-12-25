# Shared Lock

Lock screens and clocks shared by Lunaris AOSP users.

## Use a design

1. Open **LockStyles** and go to **All lock screens**.
2. Tap the compass button to open **Explore**.
3. Pick a design and tap **Add**.

## Share yours

Save your lock screen, take a screenshot and [send us both](https://github.com/Lunaris-AOSP/Shared_Lock/issues/new?template=design.yml). The [guide](CONTRIBUTING.md) shows each step.

## For maintainers

```sh
pip install -r requirements.txt

python tools/gallery.py add Ice.lockscreen.zip screenshot.jpg \
    --name "Ice" --author "Ghosuto" --category anime --tag winter
python tools/gallery.py review ice
python tools/gallery.py check
```

- **Issues:** a design sent with the form is checked, published and closed by the `Submit` workflow, without a review. To retry one, run the workflow with its issue number. To pause this, disable the workflow in the Actions tab.
- **Review:** `review` lists the text and files inside a design. Run it before you merge a pull request, and look at the photos too.
- **Publish:** `index.json` updates itself after a merge to `main`. Phones can take about five minutes to see the change. GitHub Actions needs permission to push to `main`.
- **Feature:** set `"featured": true` in the design's `meta.json` to show it first.
- **Remove:** delete the design's folder.
- **New app version:** when LockStyles raises its export version, raise it in `FORMATS` in `tools/gallery.py` too.
