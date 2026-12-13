# Beyond Detection: Reducing Alert Fatigue in Industrial IoT

**Artificial Intelligence & Security Technology · Team 5**  
Ahn, Jin · Park, Younghyeon · Shim, Sungmin · Jeong, Jiyun

[Presentation (PDF)](./Beyond%20Detection_%20Reducing%20Alert%20Fatigue%20in%20Industrial%20IoT%20%E2%80%94%20Team%205.pdf) · [PowerPoint](./Beyond%20Detection_%20Reducing%20Alert%20Fatigue%20in%20Industrial%20IoT%20%E2%80%94%20Team%205.pptx) · [30-second video](./Refinery_3D_3x_30s.mp4) · [Interactive demo](./Refinery_3D.html) · [Model code](./Model_Code/)

**When should a repeated warning sound again?** A network scan reaches four sensors in a simulated refinery. Sounding an alarm for every sensor interrupts the operator four times. Grouping all four warnings into one alarm leaves the operator without a new audible warning when the scan reaches the steam leak sensor.

Our policy sounds **two alarms**. The first announces the scan. The second tells the operator that a critical device has joined the group.

## Run the demo

1. Download [Refinery_3D.html](./Refinery_3D.html) from GitHub and open the saved file in a desktop browser. The replay runs offline without Python or a server.
2. Click **2×** once to select **3×**, then press **Play**. Press **F** for full screen. The 90-second simulation takes 30 seconds at this speed.
3. Watch the lower-right panel, **When does the alarm sound?** It compares three policies on the same four warnings.

| Video time | What to watch for |
| --- | --- |
| 0:04 | The pipe vibration sensor triggers the first alarm. |
| 0:06–0:10 | The pump vibration and acoustic sensors appear in the log without another sound. |
| 0:18 | An uncertain reading gets one more second of observation. |
| 0:23 | The map zooms in on the steam leak sensor and a second alarm sounds. |

The alert prompts the operator to check the sensor. A network scan alone cannot establish whether steam is leaking. The operator decides how to respond, and all controls in the demo are simulated.

## How the model works

- **Detect and classify.** Each observation starts with one second of traffic. A binary detector scores the traffic, and a classifier identifies the attack type or rechecks an uncertain result. If the result remains uncertain, the system extends the window one second at a time, up to ten seconds. [Detection code](./Model_Code/system/src/staged.py)
- **Decide when to sound.** Among warnings that qualify for an audible alarm, the system groups repeats by zone and attack type for ten minutes after the last sound. It sounds again when a critical device first appears in the group. [Alarm policy](./Model_Code/system/src/alerting.py)

## Results

### One simulated hour

We replayed the same detections under three policies. To compare them fairly, we tracked the same 57 events where a critical device first appeared in a group under simple grouping.

| Policy | Audible alarms in one hour | Silent events among the 57 |
| --- | ---: | ---: |
| No grouping | 468 | 0 |
| Simple grouping | 61 | 38 |
| **Grouping with critical-device alerts** | **86** | **11** |

Compared with simple grouping, **25 additional alarms** meant **27 fewer silent events** across the 57 cases. The replay measured alarm counts. Whether this reduces operator fatigue or improves worker safety still requires field testing.

[Policy comparison](./Model_Code/final/rehearsal/paired.csv) · [Event-level results](./Model_Code/final/rehearsal/entries_approx.csv)

### Detection across 300 simulations

In a separate evaluation of 38 devices and seven attack categories, the model detected **81.5%** of 172,886 attack intervals. Of the 140,876 detected intervals, **87.8%** were flagged in the first second and **97.1%** received the correct attack type. These [simulation results](./Model_Code/system/artifacts/scenario/mass/summary.csv) use approximate windows that may include later traffic. Live detection latency remains unverified.

## Data and reproducibility

The project uses the University of New Brunswick’s [CIC IIoT Dataset 2025](https://www.unb.ca/cic/datasets/iiot-dataset-2025.html). Team 5 defined the simulated refinery layout, sensor roles and alarm policy. The package includes sample data, trained models and evaluation outputs. The full dataset is available from the source above.

See the [model guide](./Model_Code/README.md) for Python setup, sample inference, alarm-count checks and the file layout for retraining.
