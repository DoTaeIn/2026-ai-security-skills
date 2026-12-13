# EDA report — 1s window

- shape: {'attack': [90391, 94], 'benign': [136800, 94], 'merged': [227191, 94]}
- numeric features: 71

## label distribution
| label1   | label2     |   rows |   n_label3 |   n_label4 |   n_label_full |   n_device |   pct |   attack_pct |
|:---------|:-----------|-------:|-----------:|-----------:|---------------:|-----------:|------:|-------------:|
| benign   | benign     | 136800 |          1 |          1 |              1 |         38 | 60.21 |       nan    |
| attack   | recon      |  33648 |          9 |          9 |            233 |         38 | 14.81 |        37.22 |
| attack   | dos        |  18420 |         37 |         37 |            320 |         34 |  8.11 |        20.38 |
| attack   | ddos       |  18056 |         25 |         25 |            294 |         33 |  7.95 |        19.98 |
| attack   | mitm       |   8062 |          3 |          3 |             60 |         26 |  3.55 |         8.92 |
| attack   | malware    |   7541 |          2 |          2 |             16 |          9 |  3.32 |         8.34 |
| attack   | web        |   2796 |          5 |          5 |              5 |          1 |  1.23 |         3.09 |
| attack   | bruteforce |   1868 |          2 |          2 |              8 |          5 |  0.82 |         2.07 |

## missing / inf
none

## leakage candidates (non-KEEP)
| column                            |   nunique |   unique_ratio | rule                            |   H(label2|x)/H(label2) |   pure_value_share |   single_feat_macroF1 |   benign_nonzero_rate |   attack_nonzero_rate_min |   attack_nonzero_rate_max | verdict                      |
|:----------------------------------|----------:|---------------:|:--------------------------------|------------------------:|-------------------:|----------------------:|----------------------:|--------------------------:|--------------------------:|:-----------------------------|
| log_data-types                    |         7 |         0      | log type list (device-specific) |                  0.9772 |             0      |              nan      |               nan     |                   nan     |                   nan     | DROP (collection artifact)   |
| timestamp_start                   |     92136 |         0.4055 | timestamp                       |                 -0      |             1      |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| timestamp_end                     |     92136 |         0.4055 | timestamp                       |                 -0      |             1      |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| device_name                       |        38 |         0.0002 | device identifier               |                  0.8672 |             0      |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| device_mac                        |        38 |         0.0002 | device identifier               |                  0.8672 |             0      |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ips_all                   |     20004 |         0.088  | IP/MAC/port/protocol list       |                  0.3863 |             0.1577 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ips_dst                   |     19141 |         0.0843 | IP/MAC/port/protocol list       |                  0.3904 |             0.1509 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ips_src                   |     19119 |         0.0842 | IP/MAC/port/protocol list       |                  0.3581 |             0.1885 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_macs_all                  |     19416 |         0.0855 | IP/MAC/port/protocol list       |                  0.3972 |             0.1369 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_macs_dst                  |     18124 |         0.0798 | IP/MAC/port/protocol list       |                  0.3978 |             0.1217 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_macs_src                  |     17291 |         0.0761 | IP/MAC/port/protocol list       |                  0.36   |             0.1544 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ports_all                 |     64550 |         0.2841 | IP/MAC/port/protocol list       |                  0.2698 |             0.5089 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ports_dst                 |     57883 |         0.2548 | IP/MAC/port/protocol list       |                  0.2879 |             0.4747 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ports_src                 |     64015 |         0.2818 | IP/MAC/port/protocol list       |                  0.2712 |             0.5071 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_protocols_all             |      2423 |         0.0107 | IP/MAC/port/protocol list       |                  0.6124 |             0.0234 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_protocols_dst             |      1670 |         0.0074 | IP/MAC/port/protocol list       |                  0.7133 |             0.0145 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_protocols_src             |       913 |         0.004  | IP/MAC/port/protocol list       |                  0.6577 |             0.0191 |              nan      |               nan     |                   nan     |                   nan     | DROP (meta/identifier)       |
| network_ttl_avg                   |     37173 |         0.1636 |                                 |                  0.4063 |             0.2016 |                0.3816 |                 0.399 |                     0.754 |                     0.946 | REVIEW (host/OS fingerprint) |
| network_window-size_min           |       859 |         0.0038 |                                 |                  0.6285 |             0.167  |                0.3272 |                 0.326 |                     0.362 |                     0.718 | REVIEW (host/OS fingerprint) |
| network_window-size_avg           |     42748 |         0.1882 |                                 |                  0.3894 |             0.3936 |                0.3233 |                 0.326 |                     0.624 |                     0.902 | REVIEW (host/OS fingerprint) |
| network_ttl_min                   |        44 |         0.0002 |                                 |                  0.6611 |             0.091  |                0.3086 |                 0.399 |                     0.754 |                     0.946 | REVIEW (host/OS fingerprint) |
| network_window-size_max           |       458 |         0.002  |                                 |                  0.6691 |             0.058  |                0.2897 |                 0.326 |                     0.624 |                     0.902 | REVIEW (host/OS fingerprint) |
| network_window-size_std_deviation |     42085 |         0.1852 |                                 |                  0.4179 |             0.4029 |                0.2505 |                 0.324 |                     0.469 |                     0.885 | REVIEW (host/OS fingerprint) |
| network_ttl_std_deviation         |     45398 |         0.1998 |                                 |                  0.529  |             0.2186 |                0.2485 |                 0.325 |                     0.432 |                     0.828 | REVIEW (host/OS fingerprint) |
| network_ttl_max                   |        49 |         0.0002 |                                 |                  0.8419 |             0.0014 |                0.1982 |                 0.399 |                     0.754 |                     0.946 | REVIEW (host/OS fingerprint) |

## segments per label2
| label2     |   label_full |   devices |   segments |   rows |   median_seg_rows |   median_span_min |   zero_row_rate |   log_nonzero_rate |
|:-----------|-------------:|----------:|-----------:|-------:|------------------:|------------------:|----------------:|-------------------:|
| benign     |            1 |        38 |         38 | 136800 |              3600 |              60   |           0.506 |              0.252 |
| bruteforce |            8 |         5 |          8 |   1868 |               301 |               5   |           0.219 |              0     |
| ddos       |          294 |        33 |        294 |  18056 |                61 |               1   |           0.079 |              0.076 |
| dos        |          320 |        34 |        320 |  18420 |                61 |               1   |           0.04  |              0.031 |
| malware    |           16 |         9 |         46 |   7541 |               156 |               2.6 |           0.046 |              0.085 |
| mitm       |           60 |        26 |        106 |   8062 |                61 |               1   |           0.065 |              0.236 |
| recon      |          233 |        38 |        566 |  33648 |                61 |               1   |           0.173 |              0.284 |
| web        |            5 |         1 |          5 |   2796 |               384 |               6.4 |           0.142 |              0     |

## duplicates
```json
{
  "exact_dup_rows_excl_time": 78570,
  "feature_dup_rows (numeric features only)": 79794,
  "feature_dup_rows_same_label2": 79755,
  "feature_vectors_with_conflicting_label2": 22,
  "rows_in_conflicting_vectors": 79131,
  "all_zero_or_nan_feature_rows": 78859,
  "nonzero_rows": 148332,
  "nonzero_feature_dup_rows": 936,
  "nonzero_conflicting_vectors": 21,
  "nonzero_rows_in_conflicting_vectors": 272
}
```

## proposed group-stratified split (simulation)
| y          |   train |   val |   test |   train_pct |   train_groups |   val_pct |   val_groups |   test_pct |   test_groups |
|:-----------|--------:|------:|-------:|------------:|---------------:|----------:|-------------:|-----------:|--------------:|
| benign     |   49053 |  8350 |   9545 |        73.3 |             88 |      12.5 |           15 |       14.3 |            17 |
| bruteforce |     910 |   272 |    277 |        62.4 |             44 |      18.6 |           10 |       19   |            12 |
| ddos       |   12053 |  2400 |   2125 |        72.7 |            546 |      14.5 |          115 |       12.8 |           100 |
| dos        |   12318 |  2512 |   2832 |        69.7 |            557 |      14.2 |          112 |       16   |           119 |
| malware    |    5212 |  1102 |    868 |        72.6 |             70 |      15.3 |           14 |       12.1 |            11 |
| mitm       |    5441 |  1023 |    919 |        73.7 |            143 |      13.9 |           25 |       12.4 |            26 |
| recon      |   18753 |  4741 |   4270 |        67.5 |            419 |      17.1 |           91 |       15.4 |            83 |
| web        |    1712 |   408 |    279 |        71.4 |             67 |      17   |           16 |       11.6 |            11 |
| TOTAL      |  105452 | 20808 |  21115 |        71.6 |           1934 |      14.1 |          398 |       14.3 |           379 |
