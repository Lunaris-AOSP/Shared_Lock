# Shared Lock

Lock screens and clocks shared by Lunaris AOSP users.

## Use a design

1. Open **LockStyles** and go to **All lock screens**.
2. Tap the compass button to open **Explore**.
3. Pick a design and tap **Add**. Tap **Star** if you like it, no account needed.

Sort by **Most downloaded** or **Most starred** to see what is popular. New numbers can take about half an hour to show up.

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
- **Downloads and stars:** the `Stats` workflow counts them with the three `counter-` releases and writes `stats.json` to the `stats` branch. Don't delete those releases or their files, the totals would be lost. Counting is anonymous, so treat the numbers as a guide.
- **Feature:** set `"featured": true` in the design's `meta.json` to show it first.
- **Remove:** delete the design's folder.
- **New app version:** when LockStyles raises its export version, raise it in `FORMATS` in `tools/gallery.py` too.
