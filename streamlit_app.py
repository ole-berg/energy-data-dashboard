import streamlit as st
from streamlit_autorefresh import st_autorefresh
import psycopg2
import pandas as pd
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, date, time


def close_database_session(conn):
    try:
        conn.close()
    except Exception as e:
        print(f"Error closing database session: {e}")


def get_database_session():
    return psycopg2.connect(st.secrets["DATABASE_URL"])


@st.cache_data(ttl="10m")
def load_data():
    conn = get_database_session()
    cur = conn.cursor()
    cur.execute("SELECT timestamp, price FROM day_ahead ORDER BY timestamp ASC")
    results = cur.fetchall()
    try:
        conn.close()
    except Exception as e:
        print(f"Error closing database session: {e}")
    data = pd.DataFrame(results, columns=["timestamp", "price"])
    data["price"] = data["price"].astype(float)
    data["timestamp"] = pd.to_datetime(data["timestamp"]).dt.tz_convert(
        tz=ZoneInfo("Europe/Berlin")
    )
    data["working_price"] = data["price"].apply(
        lambda x: min(
            round(x / 10, 2) + st.secrets["ADDITIONAL_COSTS"], st.secrets["MAX_COSTS"]
        )
    )
    return data


def get_cheapest_price(duration: int = 4):
    next_prices = (
        (
            data[
                (data["timestamp"] > current_time)
                & (data["timestamp"].dt.hour < 22)
                & (data["timestamp"].dt.hour > 7)
            ]
        )
        .sort_values(by="timestamp", ascending=True)
        .reset_index(drop=True)
    )
    len_prices = len(next_prices)
    current_min = [datetime.now(tz=ZoneInfo("Europe/Berlin")), 1000]
    pure_next_prices = next_prices["working_price"].tolist()
    for idx, row in next_prices.iterrows():
        if idx <= len_prices - duration:
            cum_price = sum(pure_next_prices[idx : idx + duration]) * 0.25
            if cum_price < current_min[1]:
                current_min = [row["timestamp"], cum_price]
        else:
            return current_min
    return current_min


st_autorefresh(interval=60000)

data = load_data()
current_time = datetime.now(tz=ZoneInfo("Europe/Berlin"))
current_prices = data[data["timestamp"] < current_time].sort_values(
    by="timestamp", ascending=True
)
current_price = current_prices.iloc[-1]["working_price"]
previous_price = current_prices.iloc[-2]["working_price"]
next_price = (
    data[data["timestamp"] > current_time]
    .sort_values(by="timestamp", ascending=True)
    .iloc[0]["working_price"]
)
tomorrow = datetime.combine(
    date.today(), time(12, 0, 0), tzinfo=ZoneInfo("Europe/Berlin")
) + timedelta(hours=24)
data_tomorrow_available = not data[data["timestamp"] > tomorrow].empty
if data_tomorrow_available:
    st.success("Data for the next day is available.")
else:
    st.warning("No data available for the next day.")

st.metric(
    "Current Price",
    value=str(round(current_price, 2)) + " ct",
    delta=round(current_price - previous_price, 2),
    delta_color="inverse",
    delta_description="vs. 15 min ago",
    chart_data=current_prices["working_price"][-5:],
    chart_type="area",
)


duration = st.slider("Duration in quarters", min_value=1, max_value=12, value=4)
cheapest_price = get_cheapest_price(duration)
time_to_wait = int((cheapest_price[0] - current_time).total_seconds() / 60)
st.metric(
    f"Cheapest price for {duration} quarters",
    value=str(round(cheapest_price[1], 2))
    + " ct/kW at "
    + str(cheapest_price[0].strftime("%H:%M")),
)
if time_to_wait < 15:
    st.markdown(":loudspeaker: :shimmer[CHEAPEST PRICE NOW]")
else:
    st.markdown(
        f":alarm_clock: Next cheapest price in {str(timedelta(minutes=time_to_wait))[:-3]} hours."
    )
data_for_chart = data[
    data["timestamp"]
    > datetime.combine(date.today(), time(0, 0, 0), tzinfo=ZoneInfo("Europe/Berlin"))
].sort_values(by="timestamp", ascending=True)
data_for_chart["price"] = (data_for_chart["price"] / 10.0).round(2)
if data_tomorrow_available:
    st.subheader(
        "Price on "
        + str(
            current_time.strftime("%d.%m.%Y")
            + " and "
            + str((current_time + timedelta(days=1)).strftime("%d.%m.%Y"))
        )
    )
else:
    st.subheader("Price on " + str(current_time.strftime("%d.%m.%Y")))
data_for_chart["ceiling"] = st.secrets["MAX_COSTS"]
st.line_chart(
    data_for_chart[["timestamp", "price", "working_price", "ceiling"]],
    x="timestamp",
    x_label="Time",
    y_label="Price in ct/kWh",
)
with st.expander("Raw data"):
    st.dataframe(
        data_for_chart[["timestamp", "price", "working_price"]]
        .sort_values(by="timestamp", ascending=True)
        .reset_index(drop=True)
    )
with st.expander("Historical data"):
    st.line_chart(data, x="timestamp", y="price", x_label="Time", y_label="Price")
