# RefineryWatch console

Double-click [index.html](index.html) to open the English console in a current browser. The page includes the trained tree exports and held-out replay rows. No server or internet connection is required. [Console screenshot](console.png)

1. The console opens on **Uncertain traffic for review**, window **05**. The 4-second test row contains one packet and carries the dataset label BENIGN. The binary attack score is **42.04%**. The multiclass model gives BENIGN **40.00%** and ranks RECON highest among the attack classes at **57.60%**. The policy sends the window for simulated review.
2. Click **Acknowledge** and **Release hold**. The operator disposition and original model decision remain visible. Click **Reveal label** in the timeline to compare against the dataset. Window **08** provides a second hold for trying **Escalate**. **Activity log** keeps simulated actions until the page refreshes.
3. Choose **Primary attack alert**, **Benign traffic with a false urgent alert**, or **An attack-labelled window passed the gate** to compare correct and incorrect decisions. **View scores** shows the selected window and the multiclass scores when that model ran.
4. Choose **Same-start windows** to compare independent model decisions for ten overlapping window lengths. **Telemetry unavailable** shows an illustrated failure state with no test record or model scores.

The other measured cases show consecutive records at a fixed observation duration. Playback advances through those records at the selected presentation speed. The plant overview follows the team's `정유공장.pptx` CDU 1 diagrams. Plant locations and signals illustrate where the network records might appear in the UI. The activity log models the alert workflow, with every plant action confined to the browser.

Run the following from the project root after regenerating `experiment/results/replay.json` and `experiment/results/browser_bundle.json`.

```sh
python3 demo/build_demo.py
python3 demo/build_demo.py --check
```

The build uses `src/console.html`, `src/console.js`, and `model_runtime.js`. An offline Chrome check matched the browser’s scores, model calls, route and disposition to all 80 exported test rows across every supported window length.
