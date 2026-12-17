import json
import os
import datetime

import pandas as pd
import streamlit as st
from groq import Groq

# ---------- Constants ----------
YEAR_RANGE = 2          # +/- years
KM_RANGE = 20000        # +/- km
PRICE_BAND = 0.10       # +/- 10% of comparable median
MIN_COMPARABLES = 3     # below this -> "Not enough data"
MODEL_NAME = "openai/gpt-oss-20b"
REQUIRED_COLUMNS = ["car_id", "brand", "model", "year", "km_driven", "fuel", "owners", "price_lakhs"]
SAMPLE_PATH = "data/used_cars.csv"

# ---------- Prompts (stored as named constants) ----------
COMMON_RULES = """You are helping a used-car buyer understand a price check.
Rules you must follow:
- Use ONLY the numbers given in the DATA section. Do not invent prices, averages or any other numbers.
- Do not say anything about the car's condition, accident history or service history, because the data does not show it.
- Describe the result as an estimate, not a valuation.
- Be neutral and concise. Do not give financial or legal advice.
"""

EXPLAIN_PROMPT = COMMON_RULES + """
TASK: In 4 to 6 plain sentences, explain why the asking price is Fair, High or Low compared with the similar cars in DATA.
The verdict was already decided by code. Repeat it exactly and never change it.
Return STRICT RAW JSON only (no code fences, no extra text): an object with exactly two keys:
{"verdict": "<the verdict from DATA, unchanged>", "explanation": "<your explanation>"}
"""

CHECKLIST_PROMPT = """You are helping a used-car buyer prepare for a purchase.
Rules you must follow:
- Use ONLY the facts given in the DATA section. Do not invent prices or other numbers.
- Do not say anything about this car's condition, accident history or service history, because the data does not show it.
  Phrase every item as something for the buyer to check or ask about, never as a claim about this car.
- Describe any price talk as an estimate, not a valuation.

TASK: Write a pre-purchase checklist tailored to the car's fuel type and age (age_years in DATA).
Use 10 to 14 Markdown bullet points grouped under 3 or 4 short bold headings
(for example paperwork, mechanical and fuel-specific checks, test drive, ownership and age-related checks).
Return plain Markdown text only.
"""

NEGOTIATION_PROMPT = COMMON_RULES + """
TASK: Write exactly 3 negotiation points the buyer could raise with the seller.
Each point is one or two sentences and must rely only on the numbers in DATA
(asking price, comparable median, diff_pct, comparable min and max, km_driven, owners).
Return STRICT RAW JSON only (no code fences, no extra text): a list of exactly 3 strings, like
["point one", "point two", "point three"]
"""


# ---------- Helpers ----------
def get_api_key():
    key = None
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:
        key = None
    return key or os.getenv("GROQ_API_KEY")


def load_data(source):
    """Read, validate and clean the CSV. Returns (clean_df, rows_dropped). Stops the app on fatal errors."""
    try:
        if hasattr(source, "seek"):
            source.seek(0)
        df = pd.read_csv(source)
    except pd.errors.EmptyDataError:
        st.error("The file is empty.")
        st.stop()
    except FileNotFoundError:
        st.error(f"Sample file not found at {SAMPLE_PATH}. Run `python generate_data.py` first.")
        st.stop()
    except Exception as e:
        st.error(f"Could not read the file as CSV: {e}")
        st.stop()

    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        st.error("The file has no data rows.")
        st.stop()
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        st.error(f"Missing required column(s): {', '.join(missing)}")
        st.stop()

    df = df[REQUIRED_COLUMNS].copy()
    original_rows = len(df)

    # Safe numeric conversion
    for col in ["year", "km_driven", "owners", "price_lakhs"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["car_id", "brand", "model", "fuel", "year", "km_driven", "owners", "price_lakhs"])
    for col in ["car_id", "brand", "model", "fuel"]:
        df[col] = df[col].astype(str).str.strip()
    df = df[(df[["car_id", "brand", "model", "fuel"]] != "").all(axis=1)]
    df = df[(df["km_driven"] >= 0) & (df["price_lakhs"] >= 0) & (df["owners"] >= 0) & (df["year"] >= 1900)]
    df = df.drop_duplicates(subset="car_id", keep="first")

    dropped = original_rows - len(df)
    if df.empty:
        st.error("No valid rows left after cleaning.")
        st.stop()
    for col in ["year", "km_driven", "owners"]:
        df[col] = df[col].astype(int)
    df["price_lakhs"] = df["price_lakhs"].astype(float)
    return df.reset_index(drop=True), dropped


def find_comparables(df, car):
    """Same brand + model, year within range, km within range, excluding the car itself."""
    km_low = max(0, int(car["km_driven"]) - KM_RANGE)
    km_high = int(car["km_driven"]) + KM_RANGE
    mask = (
        (df["brand"] == car["brand"])
        & (df["model"] == car["model"])
        & (df["car_id"] != car["car_id"])
        & ((df["year"] - int(car["year"])).abs() <= YEAR_RANGE)
        & (df["km_driven"] >= km_low)
        & (df["km_driven"] <= km_high)
    )
    return df[mask].sort_values("price_lakhs"), km_low, km_high


def compute_stats(comp, price):
    n = len(comp)
    if n == 0:
        return {"count": 0, "median": None, "min": None, "max": None, "diff_pct": None}
    median = float(comp["price_lakhs"].median())
    diff = (price - median) / median * 100 if median > 0 else None
    return {
        "count": n,
        "median": median,
        "min": float(comp["price_lakhs"].min()),
        "max": float(comp["price_lakhs"].max()),
        "diff_pct": diff,
    }


def get_verdict(stats, price):
    """The ONLY place the verdict is decided."""
    if stats["count"] < MIN_COMPARABLES or stats["median"] is None or stats["median"] <= 0:
        return "Not enough data"
    if price > stats["median"] * (1 + PRICE_BAND):
        return "High"
    if price < stats["median"] * (1 - PRICE_BAND):
        return "Low"
    return "Fair"


def to_records(frame):
    # to_json gives plain Python numbers (no numpy types)
    return json.loads(frame.to_json(orient="records"))


def strip_fences(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rstrip()
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def ask_groq(client, prompt):
    resp = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    if not resp.choices or not resp.choices[0].message.content:
        return ""
    return resp.choices[0].message.content.strip()


def run_ai(client, prompt, parser):
    """Call Groq, then validate with parser. Returns validated result or None."""
    with st.spinner("Asking Groq..."):
        try:
            raw = ask_groq(client, prompt)
        except Exception as e:
            st.error(f"Groq API call failed: {e}")
            return None
    if not raw:
        st.warning("The AI returned an empty answer. Please try again.")
        return None
    try:
        return parser(raw)
    except (ValueError, TypeError) as e:  # JSONDecodeError is a ValueError
        st.warning(f"The AI output was rejected: {e}")
        return None


def parse_explanation(raw, verdict):
    obj = json.loads(strip_fences(raw))
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object.")
    if str(obj.get("verdict", "")).strip().lower() != verdict.lower():
        raise ValueError("the AI's verdict does not match the pandas verdict.")
    text = obj.get("explanation")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("the explanation is missing or empty.")
    return text.strip()


def parse_negotiation(raw):
    items = json.loads(strip_fences(raw))
    if not isinstance(items, list) or len(items) != 3:
        raise ValueError("expected a JSON list of exactly 3 items.")
    if not all(isinstance(i, str) and i.strip() for i in items):
        raise ValueError("every item must be a non-empty string.")
    return [i.strip() for i in items]


def parse_checklist(raw):
    if not raw.strip():
        raise ValueError("empty checklist.")
    return raw.strip()


# ---------- Page ----------
st.set_page_config(page_title="Used Car Price Insight Assistant", page_icon="🚗", layout="wide")
st.title("🚗 Used Car Price Insight Assistant")
st.caption("Pandas decides the verdict. The AI only explains it in words.")

api_key = get_api_key()
if not api_key:
    st.error("GROQ_API_KEY is missing. Add it to .streamlit/secrets.toml or set it as an environment variable.")
    st.stop()
client = Groq(api_key=api_key)

# ---------- Rule and constants ----------
with st.expander("How the verdict is decided (rule and constants)", expanded=False):
    st.markdown(
        """
**Comparable cars** = same brand and model, year within ±`YEAR_RANGE`, km driven within ±`KM_RANGE`,
excluding the selected car. The verdict uses the **median** price of the comparables:

- fewer than `MIN_COMPARABLES` comparables → **Not enough data**
- price > median × (1 + `PRICE_BAND`) → **High**
- price < median × (1 − `PRICE_BAND`) → **Low**
- otherwise → **Fair**
"""
    )
    st.table(
        pd.DataFrame(
            {
                "Constant": ["YEAR_RANGE", "KM_RANGE", "PRICE_BAND", "MIN_COMPARABLES"],
                "Value": [YEAR_RANGE, KM_RANGE, PRICE_BAND, MIN_COMPARABLES],
            }
        )
    )

# ---------- Data input ----------
st.header("1. Load listings")
uploaded = st.file_uploader("Upload a used-car CSV", type=["csv"])
use_sample = st.checkbox("Use sample data", value=False)
if use_sample:
    st.caption("Sample data selected: uploaded file (if any) is ignored.")
    df, dropped = load_data(SAMPLE_PATH)
elif uploaded is not None:
    df, dropped = load_data(uploaded)
else:
    st.info("Upload a CSV file or tick 'Use sample data' to begin.")
    st.stop()

if dropped > 0:
    st.warning(f"{dropped} row(s) were dropped because of invalid or missing values (or duplicate car_id).")
st.dataframe(df, use_container_width=True)

# ---------- Car selection ----------
st.header("2. Pick a car")
labels = {
    f"{r.car_id} | {r.brand} {r.model} | {r.year} | {r.km_driven:,} km | {r.price_lakhs:.2f} lakhs": r.car_id
    for r in df.itertuples()
}
choice = st.selectbox("Select a car", list(labels.keys()))
car_id = labels[choice]
car = df[df["car_id"] == car_id].iloc[0]
price = float(car["price_lakhs"])
age = max(0, datetime.date.today().year - int(car["year"]))

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Car", f"{car['brand']} {car['model']}")
c2.metric("Year", int(car["year"]))
c3.metric("KM driven", f"{int(car['km_driven']):,}")
c4.metric("Fuel", car["fuel"])
c5.metric("Owners", int(car["owners"]))
c6.metric("Asking price", f"{price:.2f} lakhs")

# ---------- Pandas analysis ----------
comp, km_low, km_high = find_comparables(df, car)
stats = compute_stats(comp, price)
verdict = get_verdict(stats, price)
has_verdict = verdict != "Not enough data"

st.header("3. Price check")
st.caption(
    f"Comparable window: year {int(car['year']) - YEAR_RANGE} to {int(car['year']) + YEAR_RANGE}, "
    f"km {km_low:,} to {km_high:,}, same brand and model."
)

median_txt = f"{stats['median']:.2f} lakhs" if stats["median"] is not None else "n/a"
diff_txt = f"{stats['diff_pct']:+.1f}%" if stats["diff_pct"] is not None else "n/a"
card = (
    f"**Verdict: {verdict}** (estimate, not a valuation)\n\n"
    f"- Asking price: {price:.2f} lakhs\n"
    f"- Comparable median: {median_txt}\n"
    f"- Difference from median: {diff_txt}\n"
    f"- Number of comparables: {stats['count']}"
)
if verdict == "Fair":
    st.success(card)
elif verdict == "High":
    st.error(card)
elif verdict == "Low":
    st.warning(card)
else:
    st.info(
        f"**Not enough data** to give a Fair / High / Low verdict. "
        f"Found {stats['count']} comparable car(s); at least {MIN_COMPARABLES} are needed "
        f"(and the median price must be above 0). Any comparables found are shown below."
    )

st.subheader("Comparable cars")
if comp.empty:
    st.write("No comparable cars found.")
else:
    st.dataframe(comp, use_container_width=True)
    st.subheader("Price position")
    labels_x = list(comp["car_id"]) + [f"{car_id} (SELECTED)"]
    chart_df = pd.DataFrame(
        {
            "Comparable cars": list(comp["price_lakhs"]) + [0.0],
            "Selected car": [0.0] * len(comp) + [price],
        },
        index=labels_x,
    )
    st.bar_chart(chart_df, color=["#4c78a8", "#e45756"])
    m1, m2, m3 = st.columns(3)
    m1.metric("Comparable median", median_txt)
    m2.metric("Comparable min", f"{stats['min']:.2f} lakhs")
    m3.metric("Comparable max", f"{stats['max']:.2f} lakhs")

# ---------- AI features ----------
st.header("4. AI helpers (text only)")
data_key = f"{len(df)}_{df['price_lakhs'].sum():.2f}"
store = st.session_state.setdefault("ai_results", {})

b1, b2, b3 = st.columns(3)
explain_clicked = b1.button("Explain verdict", disabled=not has_verdict)
checklist_clicked = b2.button("Pre-purchase checklist")
negotiate_clicked = b3.button("Negotiation points", disabled=not has_verdict)
if not has_verdict:
    st.info(
        "Verdict explanation and negotiation points are disabled because there are not enough "
        "comparable cars for a reliable verdict. The checklist still works."
    )

if explain_clicked:
    payload = {
        "selected_car": {
            "car_id": car_id,
            "brand": car["brand"],
            "model": car["model"],
            "year": int(car["year"]),
            "km_driven": int(car["km_driven"]),
            "fuel": car["fuel"],
            "owners": int(car["owners"]),
            "price_lakhs": round(price, 2),
        },
        "verdict": verdict,
        "price_band_pct": int(PRICE_BAND * 100),
        "comparable_median_lakhs": round(stats["median"], 2),
        "diff_pct": round(stats["diff_pct"], 1),
        "comparable_count": stats["count"],
        "comparable_cars": to_records(comp[["year", "km_driven", "owners", "price_lakhs"]]),
    }
    prompt = EXPLAIN_PROMPT + "\nDATA:\n" + json.dumps(payload, indent=2)
    result = run_ai(client, prompt, lambda raw: parse_explanation(raw, verdict))
    if result:
        store[f"explain|{data_key}|{car_id}"] = result

if checklist_clicked:
    payload = {
        "brand": car["brand"],
        "model": car["model"],
        "fuel": car["fuel"],
        "year": int(car["year"]),
        "age_years": age,
        "km_driven": int(car["km_driven"]),
        "owners": int(car["owners"]),
    }
    prompt = CHECKLIST_PROMPT + "\nDATA:\n" + json.dumps(payload, indent=2)
    result = run_ai(client, prompt, parse_checklist)
    if result:
        store[f"checklist|{data_key}|{car_id}"] = result

if negotiate_clicked:
    payload = {
        "asking_price_lakhs": round(price, 2),
        "comparable_median_lakhs": round(stats["median"], 2),
        "diff_pct": round(stats["diff_pct"], 1),
        "comparable_min_lakhs": round(stats["min"], 2),
        "comparable_max_lakhs": round(stats["max"], 2),
        "km_driven": int(car["km_driven"]),
        "owners": int(car["owners"]),
    }
    prompt = NEGOTIATION_PROMPT + "\nDATA:\n" + json.dumps(payload, indent=2)
    result = run_ai(client, prompt, parse_negotiation)
    if result:
        store[f"negotiate|{data_key}|{car_id}"] = result

# Show stored results (the pandas verdict is always the one displayed)
explain_text = store.get(f"explain|{data_key}|{car_id}")
if explain_text and has_verdict:
    st.subheader("Verdict explanation")
    st.markdown(f"Verdict (from pandas rule): **{verdict}**")
    st.write(explain_text)
    st.download_button(
        "Download explanation (txt)",
        data=f"Car: {choice}\nVerdict (pandas rule): {verdict}\n\n{explain_text}\n\nThis is an estimate, not a valuation.",
        file_name=f"{car_id}_explanation.txt",
        mime="text/plain",
        key="dl_explain",
    )

checklist_text = store.get(f"checklist|{data_key}|{car_id}")
if checklist_text:
    st.subheader("Pre-purchase checklist")
    st.markdown(checklist_text)
    st.download_button(
        "Download checklist (txt)",
        data=f"Car: {choice}\n\n{checklist_text}",
        file_name=f"{car_id}_checklist.txt",
        mime="text/plain",
        key="dl_checklist",
    )

negotiation_items = store.get(f"negotiate|{data_key}|{car_id}")
if negotiation_items and has_verdict:
    st.subheader("Negotiation points")
    for i, item in enumerate(negotiation_items, 1):
        st.markdown(f"{i}. {item}")
    st.download_button(
        "Download negotiation points (txt)",
        data=f"Car: {choice}\n\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(negotiation_items, 1)),
        file_name=f"{car_id}_negotiation.txt",
        mime="text/plain",
        key="dl_negotiation",
    )

# ---------- Responsible AI note ----------
st.divider()
st.caption(
    "Responsible AI note: The verdict comes only from the coded pandas rule (±10% of the comparable median). "
    "AI writes text only. This is an estimate, not a valuation. The data does not show the car's condition. "
    "Review all AI output before use. Use synthetic or public data only, no personal data."
)
