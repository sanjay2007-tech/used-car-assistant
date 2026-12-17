import os
import random

import pandas as pd

random.seed(42)  # fixed seed -> same file every run
REF_YEAR = 2025

# (brand, model, new price in lakhs, allowed fuels, number of cars)
MODELS = [
    ("Maruti", "Swift", 6.5, ["Petrol", "CNG"], 13),
    ("Maruti", "Baleno", 7.5, ["Petrol", "CNG"], 13),
    ("Maruti", "Brezza", 9.5, ["Petrol", "Diesel", "CNG"], 13),
    ("Hyundai", "i20", 8.0, ["Petrol", "Diesel"], 13),
    ("Hyundai", "Creta", 13.0, ["Petrol", "Diesel"], 13),
    ("Hyundai", "Verna", 11.5, ["Petrol", "Diesel"], 13),
    ("Tata", "Nexon", 10.0, ["Petrol", "Diesel", "EV"], 13),
    ("Tata", "Harrier", 18.0, ["Diesel", "Petrol"], 13),
    ("Honda", "City", 13.0, ["Petrol", "Diesel"], 13),
    ("Honda", "Amaze", 8.0, ["Petrol", "Diesel"], 13),
    ("Toyota", "Innova Crysta", 22.0, ["Diesel", "Petrol"], 13),
    ("Toyota", "Glanza", 8.0, ["Petrol", "CNG"], 13),
    ("Mahindra", "Scorpio", 15.0, ["Diesel"], 13),
    ("Mahindra", "XUV300", 10.0, ["Petrol", "Diesel"], 2),   # only 2 cars
    ("Mahindra", "Thar", 15.0, ["Diesel"], 1),               # rare model: exactly 1 car
]

FUEL_FACTOR = {"Petrol": 1.0, "Diesel": 1.06, "CNG": 0.95, "EV": 1.1}
YEARS = list(range(2012, 2025))
WEIGHTS = [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5]  # more recent cars
ZERO_KM_MODELS = {"Swift", "i20", "Nexon"}          # these get a car with km_driven = 0


def make_price(base, year, km, owners, fuel):
    age = REF_YEAR - year
    p = (
        base
        * (0.88 ** age)
        * max(0.6, 1 - km / 350000)
        * (1 - 0.04 * (owners - 1))
        * FUEL_FACTOR[fuel]
        * random.gauss(1, 0.05)
    )
    return max(round(p, 2), 0.5)


rows = []
for m_idx, (brand, model, base, fuels, n) in enumerate(MODELS):
    for i in range(n):
        fuel = fuels[i % len(fuels)] if i < len(fuels) else random.choice(fuels)
        year = random.choices(YEARS, WEIGHTS)[0]
        owners = random.choices([1, 2, 3, 4], [50, 30, 15, 5])[0]
        age = REF_YEAR - year
        km = int(round(age * random.uniform(7000, 14000), -2))

        if model in ZERO_KM_MODELS:
            if i == 0:                       # brand-new style car with 0 km
                year, km, owners = 2024, 0, 1
            elif i <= 3:                     # recent, low-km neighbours so it has comparables
                year = random.choice([2022, 2023, 2024])
                km = random.randrange(3000, 15001, 100)

        price = make_price(base, year, km, owners, fuel)

        # a few clearly too-high and too-low prices
        if n >= 13 and i == 5:
            price = round(price * (1.4 if m_idx % 2 == 0 else 0.6), 2)
        if n >= 13 and i == 10:
            price = round(price * (0.6 if m_idx % 2 == 0 else 1.4), 2)

        rows.append(
            {
                "brand": brand,
                "model": model,
                "year": year,
                "km_driven": km,
                "fuel": fuel,
                "owners": owners,
                "price_lakhs": price,
            }
        )

random.shuffle(rows)
for n, row in enumerate(rows, 1):
    row["car_id"] = f"CAR{n:04d}"

df = pd.DataFrame(rows)[["car_id", "brand", "model", "year", "km_driven", "fuel", "owners", "price_lakhs"]]
os.makedirs("data", exist_ok=True)
df.to_csv("data/used_cars.csv", index=False)

print(f"Wrote data/used_cars.csv with {len(df)} rows")
print(df["fuel"].value_counts().to_string())
print("Cars with km_driven = 0:", int((df['km_driven'] == 0).sum()))
