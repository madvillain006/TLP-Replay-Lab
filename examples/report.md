# Session review | 2026-12-07 to 2026-12-11

Offline simulation · USD after modeled slippage · one slot at a time

| Day | Baseline picks | Challenger picks | Baseline $ | Challenger $ |
|---|---|---|---:|---:|
| 2026-12-07 | A1 | A1 | -8.00 | -8.00 |
| 2026-12-08 | B1 | B1 | +6.00 | +6.00 |
| 2026-12-09 | C1 | C1 | -5.00 | -5.00 |
| 2026-12-10 | D2, D4 | D2, D4 | +4.00 | +4.00 |
| 2026-12-11 | E1 | E2 | +8.00 | -4.00 |

## Sensitivity

Daily results differ on 1 of 5 days. Removing each policy's best day leaves -3.00 USD for the baseline and -13.00 USD for the challenger.

## Booked exits minus baseline replay

Each partial exit counts as a trade. A dash means no matching record. The difference uses zero for the missing side.

### 2026-12-07

| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |
|---|---|---:|---:|---:|
| AAA-01 | -8.00 | -8.00 | -8.00 | +0.00 |
| **Total** | **1 trades** | **-8.00** | **-8.00** | **+0.00** |

### 2026-12-08

| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |
|---|---|---:|---:|---:|
| AAA-01 | +0.00 | +0.00 | +6.00 | -6.00 |
| BBB-01 | +4.00 | +4.00 | — | +4.00 |
| **Total** | **2 trades** | **+4.00** | **+6.00** | **-2.00** |

### 2026-12-09

| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |
|---|---|---:|---:|---:|
| AAA-01 | -5.00 | -5.00 | -5.00 | +0.00 |
| **Total** | **1 trades** | **-5.00** | **-5.00** | **+0.00** |

### 2026-12-10

| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |
|---|---|---:|---:|---:|
| AAA-01 | +5.00, +1.00 | +6.00 | +7.00 | -1.00 |
| CCC-01 | -3.00 | -3.00 | -3.00 | +0.00 |
| **Total** | **3 trades** | **+3.00** | **+4.00** | **-1.00** |

### 2026-12-11

| Contract | Booked exits $ | Booked $ | Baseline $ | Difference $ |
|---|---|---:|---:|---:|
| AAA-01 | +8.00 | +8.00 | +8.00 | +0.00 |
| **Total** | **1 trades** | **+8.00** | **+8.00** | **+0.00** |
