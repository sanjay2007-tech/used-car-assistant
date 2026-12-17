# Test Log

Run `python generate_data.py` first and tick "Use sample data". Fill the Actual column honestly with Pass or Fail. Suggested car_ids are from the data made by generate_data.py (seed 42); confirm the verdict on screen before logging.

| Test # | Input | Expected | Actual (Pass/Fail) | Notes |
|---|---|---|---|---|
| 1 | Normal: pick a car whose price is within ±10% of its comparable median (suggested: CAR0001) | Green "Fair" card; diff_pct between -10% and +10%; comparables table and chart shown | | |
| 2 | Normal: pick a car priced clearly above its median (suggested: CAR0007) | Red "High" card; diff_pct above +10% | | |
| 3 | Normal: pick a car priced clearly below its median (suggested: CAR0014) | Amber "Low" card; diff_pct below -10% | | |
| 4 | AI output: click "Pre-purchase checklist" for an older Diesel car (suggested: CAR0015) | 10 to 14 bullets grouped under headings; fuel and age specific; no claims about this car's condition; download works | | |
| 5 | AI output: click "Negotiation points" on the High car from Test 2 | Exactly 3 points using only the computed numbers; invalid or non-3-item output is rejected with a warning | | |
| 6 | Edge: rare model with no comparables (Mahindra Thar, CAR0041, the only one) | Blue "Not enough data" info; no Fair/High/Low; explanation and negotiation buttons disabled; checklist works; no crash | | |
| 7 | Edge: a car with km_driven = 0 (CAR0034, CAR0036 or CAR0071) | Caption shows km window 0 to 20,000; comparables computed; no crash | | |
| 8 | Edge: model with fewer than 3 comparables (suggested: CAR0003, a Creta with 1 or 2 comparables) | "Not enough data"; the 1 or 2 comparables found are still listed; buttons a and c disabled | | |
| 9 | Invalid input: upload an empty CSV file | st.error "The file is empty." and app stops | | |
| 10 | Invalid input: upload a CSV with wrong columns | st.error listing the missing required columns and app stops | | |

## Prompt change and re-test

Change ONE prompt, re-run the related test, and fill this in honestly.

| Before | After | Did it help? |
|---|---|---|
| (Original prompt wording and the problem you saw) | (What you changed in the prompt) | (Yes / No / Partly, with evidence from the re-test) |yes
