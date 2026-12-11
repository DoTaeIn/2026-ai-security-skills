# RefineryWatch presentation

The English PDF has seven spoken slides and three backup slides. Submit the PDF only. Open the PDF in Adobe Acrobat Reader and save the **RefineryWatch-demo.zip** attachment. Unzip it and open **index.html** in a browser.

## Regenerate the PDF

Use Python 3.10 or later with Arial or Liberation Sans installed.

```sh
python -m pip install "reportlab>=4.4,<5" "pypdf>=6.2,<7" "Pillow>=11,<14"
python presentation/build_deck.py
```

The builder reads the locked experiment summary, validation grid, and per-duration test metrics under `experiment/results/`. It embeds the actual `demo/index.html` and displays the verified `demo/console.png` screenshot. Keep `demo_notes.json` aligned with the screenshot’s focus window when changing the demo.
