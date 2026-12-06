# The pairs of the rows the baseline names (K-509; the last clause of K-504's accept)

The baseline `k504_baseline` (results/loop_baseline.md) names nine rows as worse than their last judged sample beyond the spread the row has shown. Each gets ONE pair: the state of that last sample and the baseline's state (`tmp/checker-b/k504_kept`, engine 9e0fc0367398), the row started on both in the same second, nothing tried on the baseline side (`tmp/checker-b/pair_runs.py pair --state ..`; run ids `k504p_<row>_<side>`). A side on K-501's tree runs with K-501's own judge; its numbers below are those of the same board judged again by today's judge (`<run>.rejudged`). **No verdict hangs on a pair** and nothing of the loop starts by it; what lies between two states (L-726 reverted, L-734 kept, the moves M1 - M3) is named, not taken apart.

## `multichannel_mixer.route`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 99.50 -> 97.00 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 89.961 | 1 | 99.50 | 0 | 0 | 207 of 1800 | - | b13cda8ff7c4 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_multichannel_mixer.route_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 89.961 | 1 | 99.50 | 0 | 0 | 164 of 1800 | last board accepted | b13cda8ff7c4 |
| THE PAIR: the baseline state | `k504p_multichannel_mixer.route_off` | 9e0fc0367398 | 3419885f7c60 | 81.121 | 6 | 97.00 | 0 | 0 | 238 of 1800 | last board accepted | d8fdbeeae83e |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 81.121 | 6 | 97.00 | 0 | 0 | 220 of 1800 | last board accepted | d8fdbeeae83e |

`multichannel_mixer.route`: the two states differ under one load by 2.50 points of routed % to the baseline state's loss - routed 99.50 % on the old state and 97.00 % on the baseline state, open 1 and 6, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.

## `pw_foc_drive.place`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 86.46 -> 85.42 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 81.254 | 13 | 86.46 | 0 | 0 | 305 of 3600 | - | 0730b945d109 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_pw_foc_drive.place_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 81.254 | 13 | 86.46 | 0 | 0 | 314 of 3600 | last board accepted | 9e7ba3ddcad6 |
| THE PAIR: the baseline state | `k504p_pw_foc_drive.place_off` | 9e0fc0367398 | 3419885f7c60 | 77.869 | 14 | 85.42 | 0 | 0 | 392 of 3600 | last board accepted | c0fba11a87b0 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 77.869 | 14 | 85.42 | 0 | 0 | 360 of 3600 | last board accepted | c0fba11a87b0 |

`pw_foc_drive.place`: the two states differ under one load by 1.04 points of routed % to the baseline state's loss - routed 86.46 % on the old state and 85.42 % on the baseline state, open 13 and 14, DRC errors 0 and 0, hard rules 0 and 0. The old state under this load: 86.46 % / 13 open / DRC 0 against its sample's 86.46 % / 13 / DRC 0 (k501_all.rejudged). The baseline side published the baseline run's board again, byte for byte.

## `public_motormonster.route`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 83.67 -> 83.27 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 73.820 | 40 | 83.67 | 0 | 0 | 664 of 1800 | - | 665ec8148a57 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_public_motormonster.route_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 73.820 | 40 | 83.67 | 0 | 0 | 662 of 1800 | last board accepted | 665ec8148a57 |
| THE PAIR: the baseline state | `k504p_public_motormonster.route_off` | 9e0fc0367398 | 3419885f7c60 | 73.488 | 41 | 83.27 | 0 | 0 | 695 of 1800 | last board accepted | bb8bd5345639 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 73.488 | 41 | 83.27 | 0 | 0 | 666 of 1800 | last board accepted | bb8bd5345639 |

`public_motormonster.route`: the two states differ under one load by 0.40 points of routed % to the baseline state's loss - routed 83.67 % on the old state and 83.27 % on the baseline state, open 40 and 41, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.

## `automation.place`

The old state: the frozen tree of batch 1 with L-722, L-725, L-726 on (tmp/checker-b/batch1_kept). In the baseline's END line: routed % 90.43 -> 68.99 (spread 12.47).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `batch1_on_three` | 117bca2133fa | 3419885f7c60 | 74.445 | 33 | 90.43 | 1 | 0 | 6678 of 7200 | last board accepted | c179d3be2e63 |
| THE PAIR: the old state (today's judge) | `k504p_automation.place_b1on` | 117bca2133fa | 3419885f7c60 | 73.514 | 35 | 89.86 | 1 | 0 | 6653 of 7200 | last board accepted | 152e42910571 |
| THE PAIR: the baseline state | `k504p_automation.place_off` | 9e0fc0367398 | 3419885f7c60 | 57.538 | 111 | 67.83 | 2 | 0 | 6749 of 7200 | it returned its checkpoint | 67e44ad1adef |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 58.161 | 107 | 68.99 | 2 | 0 | 6784 of 7200 | it returned its checkpoint | 4e03c900a29e |

`automation.place`: the two states differ under one load by 22.03 points of routed % and 1 DRC error(s) to the baseline state's loss - routed 89.86 % on the old state and 67.83 % on the baseline state, open 35 and 111, DRC errors 1 and 2, hard rules 0 and 0. The old state under this load: 89.86 % / 35 open / DRC 1 against its sample's 90.43 % / 33 / DRC 1 (batch1_on_three). The baseline state under this load: 67.83 % / 111 open / DRC 2 against the baseline run's 68.99 % / 107 / DRC 2.

## `foc_g431.route`

The old state: the second step's state, kept L-722 L-725 (tmp/checker-b/step2_kept). In the baseline's END line: DRC errors 4 -> 11 (spread 0); against side b (L-734 on): DRC errors 0 -> 11 (spread 0).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `step2_foc_g431.route_off` | 207cea6a7fcb | 3419885f7c60 | 40.413 | 122 | 49.38 | 4 | 0 | 1448 of 1800 | last board accepted | d4968de4e308 |
| THE PAIR: the old state (today's judge) | `k504p_foc_g431.route_step2` | 207cea6a7fcb | 3419885f7c60 | 38.663 | 122 | 49.38 | 11 | 0 | 1593 of 1800 | it returned its checkpoint | 6e5619e61996 |
| THE PAIR: the baseline state | `k504p_foc_g431.route_off` | 9e0fc0367398 | 3419885f7c60 | 37.186 | 127 | 47.30 | 11 | 0 | 1622 of 1800 | it returned its checkpoint | a6199b759de6 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 37.186 | 127 | 47.30 | 11 | 0 | 1649 of 1800 | it returned its checkpoint | a6199b759de6 |

`foc_g431.route`: the two states differ under one load by 2.08 points of routed % to the baseline state's loss - routed 49.38 % on the old state and 47.30 % on the baseline state, open 122 and 127, DRC errors 11 and 11, hard rules 0 and 0. The old state under this load: 49.38 % / 122 open / DRC 11 against its sample's 49.38 % / 122 / DRC 4 (step2_foc_g431.route_off). The baseline side published the baseline run's board again, byte for byte. THE DRC ERRORS THE ROW WAS NAMED FOR stand on both sides alike under one load (11 and 11): that loss is not the state's.

## `h743_fc.route`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 79.03 -> 77.02 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 79.898 | 104 | 79.03 | 0 | 0 | 3214 of 3600 | - | dd8c30dea478 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_h743_fc.route_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 79.898 | 104 | 79.03 | 0 | 0 | 2262 of 3600 | last board accepted | dd8c30dea478 |
| THE PAIR: the baseline state | `k504p_h743_fc.route_off` | 9e0fc0367398 | 3419885f7c60 | 77.111 | 114 | 77.02 | 0 | 0 | 2212 of 3600 | last board accepted | cecf22a323f7 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 77.111 | 114 | 77.02 | 0 | 0 | 2326 of 3600 | last board accepted | cecf22a323f7 |

`h743_fc.route`: the two states differ under one load by 2.01 points of routed % to the baseline state's loss - routed 79.03 % on the old state and 77.02 % on the baseline state, open 104 and 114, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.

## `h743_fc.place`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 73.99 -> 72.18 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 68.090 | 129 | 73.99 | 0 | 0 | 3597 of 7200 | - | 19e4c9e9444f |
| THE PAIR: the old state (judged again by today's judge) | `k504p_h743_fc.place_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 68.090 | 129 | 73.99 | 0 | 0 | 3246 of 7200 | last board accepted | 19e4c9e9444f |
| THE PAIR: the baseline state | `k504p_h743_fc.place_off` | 9e0fc0367398 | 3419885f7c60 | 66.720 | 138 | 72.18 | 0 | 0 | 3234 of 7200 | last board accepted | 67d654e84916 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 66.720 | 138 | 72.18 | 0 | 0 | 3080 of 7200 | last board accepted | 67d654e84916 |

`h743_fc.place`: the two states differ under one load by 1.81 points of routed % to the baseline state's loss - routed 73.99 % on the old state and 72.18 % on the baseline state, open 129 and 138, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.

## `automation.route`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 83.19 -> 82.03 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 74.995 | 58 | 83.19 | 0 | 0 | 3466 of 3600 | - | e856f67c4917 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_automation.route_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 74.995 | 58 | 83.19 | 0 | 0 | 3465 of 3600 | last board accepted | 66b917c58c74 |
| THE PAIR: the baseline state | `k504p_automation.route_off` | 9e0fc0367398 | 3419885f7c60 | 72.633 | 62 | 82.03 | 0 | 0 | 2747 of 3600 | last board accepted | a675ea2f0a39 |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 72.633 | 62 | 82.03 | 0 | 0 | 2844 of 3600 | last board accepted | a675ea2f0a39 |

`automation.route`: the two states differ under one load by 1.16 points of routed % to the baseline state's loss - routed 83.19 % on the old state and 82.03 % on the baseline state, open 58 and 62, DRC errors 0 and 0, hard rules 0 and 0. The old state under this load: 83.19 % / 58 open / DRC 0 against its sample's 83.19 % / 58 / DRC 0 (k501_all.rejudged). The baseline side published the baseline run's board again, byte for byte.

## `public_motormonster.place`

The old state: K-501's tree (tmp/checker-b/k501_kept). In the baseline's END line: routed % 81.78 -> 81.38 (spread 0.00).

| What | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| its last judged sample, as it was | `k501_all.rejudged` | 09a3535b1256 | 3419885f7c60 | 74.391 | 45 | 81.78 | 0 | 2 | 2047 of 3600 | - | f6bdf67e0086 |
| THE PAIR: the old state (judged again by today's judge) | `k504p_public_motormonster.place_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 74.391 | 45 | 81.78 | 0 | 2 | 1865 of 3600 | last board accepted | 29ec60acca54 |
| THE PAIR: the baseline state | `k504p_public_motormonster.place_off` | 9e0fc0367398 | 3419885f7c60 | 74.391 | 45 | 81.78 | 0 | 2 | 1812 of 3600 | last board accepted | 005905763f2f |
| the baseline run itself | `k504_baseline` | 9e0fc0367398 | 3419885f7c60 | 74.641 | 46 | 81.38 | 0 | 2 | 1984 of 3600 | last board accepted | 119c47319e57 |

`public_motormonster.place`: both sides lie within 0.00 points of routed % of each other and the baseline side is not the worse one (routed 81.78 % on the old state and 81.78 % on the baseline state, open 45 and 45, DRC errors 0 and 0, hard rules 2 and 2): the loss of the baseline against the row's last sample is not the state's. The old state under this load: 81.78 % / 45 open / DRC 0 against its sample's 81.78 % / 45 / DRC 0 (k501_all.rejudged). The baseline state under this load: 81.78 % / 45 open / DRC 0 against the baseline run's 81.38 % / 46 / DRC 0.

## The two rows of P1 on four states (the coordinator's addition of 09:11: in which stretch the connections went)

P1 showed the loss of these two rows to be the state's. Each ran once more on the two states between K-501's tree and the baseline, side by side (pair id `k504m`; its side `off` is the frozen tree of batch 1 with nothing on, its side `step2` the second step's state; both carry today's judge). Diagnosis for the report to the owner: nothing is tried, no verdict.

### `multichannel_mixer.route`

| State | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| K-501's tree (judged again by today's judge; P1's pair) | `k504p_multichannel_mixer.route_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 89.961 | 1 | 99.50 | 0 | 0 | 164 of 1800 | last board accepted | b13cda8ff7c4 |
| the frozen tree of batch 1, nothing on (the middle pair) | `k504m_multichannel_mixer.route_off` | 117bca2133fa | 3419885f7c60 | 81.121 | 6 | 97.00 | 0 | 0 | 227 of 1800 | last board accepted | d8fdbeeae83e |
| the second step's state, kept L-722 L-725 (the middle pair) | `k504m_multichannel_mixer.route_step2` | 207cea6a7fcb | 3419885f7c60 | 81.121 | 6 | 97.00 | 0 | 0 | 229 of 1800 | last board accepted | d8fdbeeae83e |
| the baseline state (P1's pair) | `k504p_multichannel_mixer.route_off` | 9e0fc0367398 | 3419885f7c60 | 81.121 | 6 | 97.00 | 0 | 0 | 238 of 1800 | last board accepted | d8fdbeeae83e |

`multichannel_mixer.route` on the four states in their order (K-501's tree / batch 1 / the second step / the baseline): open 1 / 6 / 6 / 6, routed 99.50 % / 97.00 % / 97.00 % / 97.00 %. WHERE IT MOVED - between K-501's tree and the frozen tree of batch 1 (what went into the tree on 2026-12-02 after K-501's snapshot, until the batch's freeze): open 1 -> 6, routed 99.50 -> 97.00 %. (Two pairs, each under its own load: K-501's tree beside the baseline, batch 1 beside the second step's state.)

### `pw_foc_drive.place`

| State | Run | Engine | Judge | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| K-501's tree (judged again by today's judge; P1's pair) | `k504p_pw_foc_drive.place_k501.rejudged` | 09a3535b1256 | 3419885f7c60 | 81.254 | 13 | 86.46 | 0 | 0 | 314 of 3600 | last board accepted | 9e7ba3ddcad6 |
| the frozen tree of batch 1, nothing on (the middle pair) | `k504m_pw_foc_drive.place_off` | 117bca2133fa | 3419885f7c60 | 81.254 | 13 | 86.46 | 0 | 0 | 306 of 3600 | last board accepted | 0e7cc9be3e7e |
| the second step's state, kept L-722 L-725 (the middle pair) | `k504m_pw_foc_drive.place_step2` | 207cea6a7fcb | 3419885f7c60 | 81.254 | 13 | 86.46 | 0 | 0 | 307 of 3600 | last board accepted | 459c4586f003 |
| the baseline state (P1's pair) | `k504p_pw_foc_drive.place_off` | 9e0fc0367398 | 3419885f7c60 | 77.869 | 14 | 85.42 | 0 | 0 | 392 of 3600 | last board accepted | c0fba11a87b0 |

`pw_foc_drive.place` on the four states in their order (K-501's tree / batch 1 / the second step / the baseline): open 13 / 13 / 13 / 14, routed 86.46 % / 86.46 % / 86.46 % / 85.42 %. WHERE IT MOVED - between K-501's tree and the frozen tree of batch 1 (what went into the tree on 2026-12-02 after K-501's snapshot, until the batch's freeze): the same numbers on another board; between the frozen tree of batch 1 and the second step's state (L-722 and L-725 kept, and what went into the tree until 2026-12-03 10:27): the same numbers on another board; between the second step's state and the baseline (L-734 kept, L-726 reverted, the moves M1 - M3, and what else went into the tree until 2026-12-04 02:51): open 13 -> 14, routed 86.46 -> 85.42 %. (Two pairs, each under its own load: K-501's tree beside the baseline, batch 1 beside the second step's state.)

## One sentence a row

- `multichannel_mixer.route`: the two states differ under one load by 2.50 points of routed % to the baseline state's loss - routed 99.50 % on the old state and 97.00 % on the baseline state, open 1 and 6, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.
- `pw_foc_drive.place`: the two states differ under one load by 1.04 points of routed % to the baseline state's loss - routed 86.46 % on the old state and 85.42 % on the baseline state, open 13 and 14, DRC errors 0 and 0, hard rules 0 and 0. The old state under this load: 86.46 % / 13 open / DRC 0 against its sample's 86.46 % / 13 / DRC 0 (k501_all.rejudged). The baseline side published the baseline run's board again, byte for byte.
- `public_motormonster.route`: the two states differ under one load by 0.40 points of routed % to the baseline state's loss - routed 83.67 % on the old state and 83.27 % on the baseline state, open 40 and 41, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.
- `automation.place`: the two states differ under one load by 22.03 points of routed % and 1 DRC error(s) to the baseline state's loss - routed 89.86 % on the old state and 67.83 % on the baseline state, open 35 and 111, DRC errors 1 and 2, hard rules 0 and 0. The old state under this load: 89.86 % / 35 open / DRC 1 against its sample's 90.43 % / 33 / DRC 1 (batch1_on_three). The baseline state under this load: 67.83 % / 111 open / DRC 2 against the baseline run's 68.99 % / 107 / DRC 2.
- `foc_g431.route`: the two states differ under one load by 2.08 points of routed % to the baseline state's loss - routed 49.38 % on the old state and 47.30 % on the baseline state, open 122 and 127, DRC errors 11 and 11, hard rules 0 and 0. The old state under this load: 49.38 % / 122 open / DRC 11 against its sample's 49.38 % / 122 / DRC 4 (step2_foc_g431.route_off). The baseline side published the baseline run's board again, byte for byte. THE DRC ERRORS THE ROW WAS NAMED FOR stand on both sides alike under one load (11 and 11): that loss is not the state's.
- `h743_fc.route`: the two states differ under one load by 2.01 points of routed % to the baseline state's loss - routed 79.03 % on the old state and 77.02 % on the baseline state, open 104 and 114, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.
- `h743_fc.place`: the two states differ under one load by 1.81 points of routed % to the baseline state's loss - routed 73.99 % on the old state and 72.18 % on the baseline state, open 129 and 138, DRC errors 0 and 0, hard rules 0 and 0. The old state published its sample's board again, byte for byte. The baseline side published the baseline run's board again, byte for byte.
- `automation.route`: the two states differ under one load by 1.16 points of routed % to the baseline state's loss - routed 83.19 % on the old state and 82.03 % on the baseline state, open 58 and 62, DRC errors 0 and 0, hard rules 0 and 0. The old state under this load: 83.19 % / 58 open / DRC 0 against its sample's 83.19 % / 58 / DRC 0 (k501_all.rejudged). The baseline side published the baseline run's board again, byte for byte.
- `public_motormonster.place`: both sides lie within 0.00 points of routed % of each other and the baseline side is not the worse one (routed 81.78 % on the old state and 81.78 % on the baseline state, open 45 and 45, DRC errors 0 and 0, hard rules 2 and 2): the loss of the baseline against the row's last sample is not the state's. The old state under this load: 81.78 % / 45 open / DRC 0 against its sample's 81.78 % / 45 / DRC 0 (k501_all.rejudged). The baseline state under this load: 81.78 % / 45 open / DRC 0 against the baseline run's 81.38 % / 46 / DRC 0.

The two rows on four states:

- `multichannel_mixer.route` on the four states in their order (K-501's tree / batch 1 / the second step / the baseline): open 1 / 6 / 6 / 6, routed 99.50 % / 97.00 % / 97.00 % / 97.00 %. WHERE IT MOVED - between K-501's tree and the frozen tree of batch 1 (what went into the tree on 2026-12-02 after K-501's snapshot, until the batch's freeze): open 1 -> 6, routed 99.50 -> 97.00 %. (Two pairs, each under its own load: K-501's tree beside the baseline, batch 1 beside the second step's state.)
- `pw_foc_drive.place` on the four states in their order (K-501's tree / batch 1 / the second step / the baseline): open 13 / 13 / 13 / 14, routed 86.46 % / 86.46 % / 86.46 % / 85.42 %. WHERE IT MOVED - between K-501's tree and the frozen tree of batch 1 (what went into the tree on 2026-12-02 after K-501's snapshot, until the batch's freeze): the same numbers on another board; between the frozen tree of batch 1 and the second step's state (L-722 and L-725 kept, and what went into the tree until 2026-12-03 10:27): the same numbers on another board; between the second step's state and the baseline (L-734 kept, L-726 reverted, the moves M1 - M3, and what else went into the tree until 2026-12-04 02:51): open 13 -> 14, routed 86.46 -> 85.42 %. (Two pairs, each under its own load: K-501's tree beside the baseline, batch 1 beside the second step's state.)

9 of 9 pairs have run. Made 2026-12-04T13:36:57 by `python tmp/checker-b/k509_pairs.py`.
