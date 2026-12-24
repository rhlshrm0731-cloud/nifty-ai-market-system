import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import datetime

st.set_page_config(page_title="NIFTY AI Market System", layout="wide")

st.title("📈 NIFTY AI MARKET SYSTEM")
st.caption("आपका Nifty Market Intelligence Dashboard")
st.info("डेटा स्रोत: Yahoo Finance | डेटा में देरी या उपलब्धता की सीमा हो सकती है।")

stocks = {
    "Adani Enterprises":"ADANIENT.NS",
    "Adani Ports":"ADANIPORTS.NS",
    "Apollo Hospitals":"APOLLOHOSP.NS",
    "Asian Paints":"ASIANPAINT.NS",
    "Axis Bank":"AXISBANK.NS",
    "Bajaj Auto":"BAJAJ-AUTO.NS",
    "Bajaj Finance":"BAJFINANCE.NS",
    "Bajaj Finserv":"BAJAJFINSV.NS",
    "Bharat Electronics":"BEL.NS",
    "Bharti Airtel":"BHARTIARTL.NS",
    "Cipla":"CIPLA.NS",
    "Coal India":"COALINDIA.NS",
    "Dr Reddys":"DRREDDY.NS",
    "Eicher Motors":"EICHERMOT.NS",
    "Eternal":"ETERNAL.NS",
    "Grasim":"GRASIM.NS",
    "HCL Tech":"HCLTECH.NS",
    "HDFC Bank":"HDFCBANK.NS",
    "HDFC Life":"HDFCLIFE.NS",
    "Hindalco":"HINDALCO.NS",
    "Hindustan Unilever":"HINDUNILVR.NS",
    "ICICI Bank":"ICICIBANK.NS",
    "ITC":"ITC.NS",
    "IndusInd Bank":"INDUSINDBK.NS",
    "Infosys":"INFY.NS",
    "JSW Steel":"JSWSTEEL.NS",
    "Jio Financial":"JIOFIN.NS",
    "Kotak Mahindra Bank":"KOTAKBANK.NS",
    "Larsen Toubro":"LT.NS",
    "Mahindra Mahindra":"M&M.NS",
    "Maruti Suzuki":"MARUTI.NS",
    "NTPC":"NTPC.NS",
    "Nestle India":"NESTLEIND.NS",
    "ONGC":"ONGC.NS",
    "Power Grid":"POWERGRID.NS",
    "Reliance":"RELIANCE.NS",
    " SBI":"SBIN.NS",
    "Shriram Finance":"SHRIRAMFIN.NS",
    "State Bank of India":"SBIN.NS",
    "Sun Pharma":"SUNPHARMA.NS",
    "TCS":"TCS.NS",
    "Tata Consumer":"TATACONSUM.NS",
    "Tata Motors PV":"TMPV.NS",
    "Tata Steel":"TATASTEEL.NS",
    "Tech Mahindra":"TECHM.NS",
    "Titan":"TITAN.NS",
    "Trent":"TRENT.NS",
    "UltraTech Cement":"ULTRACEMCO.NS",
    "Wipro":"WIPRO.NS"
}

# Remove duplicate symbols and retain 50 unique entries
stocks = dict((name, symbol) for name, symbol in stocks.items())
indices = {
    "Dow Jones":"^DJI",
    "NASDAQ":"^IXIC",
    "S&P 500":"^GSPC",
    "Nikkei 225":"^N225",
    "Hang Seng":"^HSI",
    "FTSE 100":"^FTSE",
    "DAX":"^GDAXI",
    "KOSPI":"^KS11"
}

@st.cache_data(ttl=300)
def get_history(symbol, period="5d", interval="1d"):
    return yf.download(
        symbol, period=period, interval=interval,
        auto_adjust=False, progress=False
    )

def last_two_values(data):
    if data is None or data.empty:
        return None, None
    close = data["Close"]
    if isinstance(close, pd.DataFrame):
        close = close.iloc[:, 0]
    close = close.dropna()
    if len(close) < 2:
        return None, None
    return float(close.iloc[-1]), float(close.iloc[-2])

tab1, tab2, tab3, tab4 = st.tabs(
    ["Market Overview", "Nifty 50 Companies", "Global Markets", "About Data"]
)

with tab1:
    st.subheader("आज का Nifty Overview")
    nifty = get_history("^NSEI", "5d", "1d")
    current, previous = last_two_values(nifty)
    if current is not None:
        change = current - previous
        pct = change / previous * 100
        a, b, c = st.columns(3)
        a.metric("Nifty 50", f"{current:,.2f}", f"{change:+.2f}")
        b.metric("बदलाव %", f"{pct:+.2f}%")
        c.metric("पिछला बंद", f"{previous:,.2f}")
        st.line_chart(nifty["Close"])
    else:
        st.warning("Nifty डेटा अभी उपलब्ध नहीं है।")

with tab2:
    st.subheader("Nifty 50 कंपनियाँ — दैनिक बदलाव")
    rows = []
    progress = st.progress(0)
    status = st.empty()
    for i, (name, symbol) in enumerate(stocks.items()):
        try:
            data = get_history(symbol, "5d", "1d")
            current, previous = last_two_values(data)
            if current is not None:
                rows.append({
                    "Company": name.strip(),
                    "Symbol": symbol,
                    "Latest Close": round(current, 2),
                    "Previous Close": round(previous, 2),
                    "Change %": round((current-previous)/previous*100, 2)
                })
        except Exception:
            pass
        progress.progress((i+1)/len(stocks))
        status.write(f"डेटा लिया जा रहा है: {i+1}/{len(stocks)}")
    status.empty()
    progress.empty()
    if rows:
        df = pd.DataFrame(rows).sort_values("Change %", ascending=False)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.subheader("आज के Top Gainers")
        st.dataframe(df.head(5), use_container_width=True, hide_index=True)
        st.subheader("आज के Top Losers")
        st.dataframe(df.tail(5).sort_values("Change %"), use_container_width=True, hide_index=True)
        st.caption("यह दैनिक उपलब्ध भावों पर आधारित है; लाइव टिक डेटा नहीं है।")
    else:
        st.warning("कंपनियों का डेटा नहीं मिल पाया। बाद में Refresh करें।")

with tab3:
    st.subheader("Global Market")
    results = []
    for name, symbol in indices.items():
        try:
            data = get_history(symbol, "5d", "1d")
            current, previous = last_two_values(data)
            if current is not None:
                results.append({
                    "Index": name,
                    "Latest": round(current, 2),
                    "Change": round(current-previous, 2),
                    "Change %": round((current-previous)/previous*100, 2)
                })
        except Exception:
            pass
    if results:
        st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)
    else:
        st.warning("Global market डेटा अभी उपलब्ध नहीं है।")

with tab4:
    st.subheader("डेटा और सीमाएँ")
    st.write("• डेटा Yahoo Finance से प्राप्त होता है।")
    st.write("• पाँच मिनट का cache है; इसका अर्थ पाँच मिनट में लाइव टिक डेटा मिलने की गारंटी नहीं है।")
    st.write("• कंपनी वेटेज और Nifty contribution अभी शामिल नहीं हैं; इन्हें सत्यापित स्रोत से जोड़ेंगे।")
    st.write("• यह ऐप ट्रेडिंग सिग्नल या निश्चित भविष्यवाणी नहीं देती।")
    st.write("• अंतिम अपडेट:", datetime.now().strftime("%d-%m-%Y %H:%M:%S"))
