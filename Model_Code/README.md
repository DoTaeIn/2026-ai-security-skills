# Team 5 | Beyond Detection
## Reducing Alert Fatigue in Industrial IoT

### Watch the demonstration

Open [Refinery_3D.html](../Refinery_3D.html) in a desktop browser. The HTML file includes the replay data and JavaScript. Press **Play**. The default is 2×. Click **2×** once to switch to **3×** for the 30-second demonstration. The [MP4 recording](../Refinery_3D_3x_30s.mp4) shows the same sequence with sound.

In the pump and boiler room, the pipe vibration sensor triggers the first alert. The pump vibration and acoustic sensors join the same group silently. When the scan reaches the steam leak sensor, the operator hears a second alarm. The screen shows a simulated network event. It does not confirm a steam leak. The operator controls in this replay affect only the simulation.

### Data and model

The data source is the University of New Brunswick’s [CIC IIoT Dataset 2025](https://www.unb.ca/cic/datasets/iiot-dataset-2025.html). The refinery layout, device roles and alert policy are simulation assumptions.

- [Model source](system/src/) includes training, preprocessing, inference and evaluation. [Staged detection](system/src/staged.py) extends uncertain observations up to 10 seconds. [Alert grouping](system/src/alerting.py) uses the area, attack type and device importance.
- [Saved models](models/) contains a binary detector and a type classifier for each of the ten window lengths. Keep this folder beside `system`. The simulation metrics use cross-validated predictions.
- [Scenario results](system/artifacts/scenario/mass/summary.csv) cover the 300-scenario evaluation. The slide uses the `known,approx` row. Approximate windows can include later traffic. Live latency is unverified.
- [Alarm comparison](final/rehearsal/paired.csv) covers one separate simulated hour. The same 57 first appearances of critical devices under simple grouping are tracked across policies. Silent events fell from 38 to 11. The experiment measured alarm counts. Operator fatigue and worker safety still require field evaluation.

### Reproduce the checks

From this folder, use a fresh Python 3.12 environment and run the following commands. Only load model files from a trusted source.

```sh
python -m pip install -r system/requirements.txt
python system/src/inference.py --k 1 --csv system/sample/attack_1sec.csv --nrows 200
python final/analysis/audit.py
python final/rehearsal/paired.py
```

The last two commands regenerate the comparison CSVs. In the approximate one-hour replay, expect 468 audible alarms without grouping, 61 with simple grouping and 86 with the critical-device rule.

The full raw dataset is external. To retrain, obtain the windowed CSVs from the dataset source and place `attack_samples_{k}sec.csv` under `system/attack_data/` and `benign_samples_{k}sec.csv` under `system/benign_data/` for k = 1 through 10. See the [system guide](system/README.md) and [technical report](docs/REPORT.md) for the longer research workflows. The separate research dashboard in `system/dashboard/` displays a full hour. Use the standalone HTML above for the presentation.

