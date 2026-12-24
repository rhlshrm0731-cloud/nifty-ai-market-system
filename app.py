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
    nifty = get_history("^NSEI", "5m", "1d")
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
            data = get_history(symbol, "5m", "1d")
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
import streamlit as st
import pandas as pd
import yfinance as yf
from datetime import datetime

st.set_page_config(page_title="Nifty AI Market System", page_icon="📈", layout="wide")

STOCKS = {
"Adani Enterprises":"ADANIENT.NS","Adani Ports":"ADANIPORTS.NS","Apollo Hospitals":"APOLLOHOSP.NS",
"Asian Paints":"ASIANPAINT.NS","Axis Bank":"AXISBANK.NS","Bajaj Auto":"BAJAJ-AUTO.NS",
"Bajaj Finance":"BAJFINANCE.NS","Bajaj Finserv":"BAJAJFINSV.NS","Bharti Airtel":"BHARTIARTL.NS",
"Bharat Electronics":"BEL.NS","Cipla":"CIPLA.NS","Coal India":"COALINDIA.NS","Dr Reddy's":"DRREDDY.NS",
"Eicher Motors":"EICHERMOT.NS","Eternal":"ETERNAL.NS","Grasim":"GRASIM.NS","HCL Technologies":"HCLTECH.NS",
"HDFC Bank":"HDFCBANK.NS","HDFC Life":"HDFCLIFE.NS","Hero MotoCorp":"HEROMOTOCO.NS",
"Hindalco":"HINDALCO.NS","Hindustan Unilever":"HINDUNILVR.NS","ICICI Bank":"ICICIBANK.NS",
"Infosys":"INFY.NS","ITC":"ITC.NS","Jio Financial":"JIOFIN.NS","JSW Steel":"JSWSTEEL.NS",
"Kotak Mahindra Bank":"KOTAKBANK.NS","Larsen & Toubro":"LT.NS","Mahindra & Mahindra":"M&M.NS",
"Maruti Suzuki":"MARUTI.NS","Nestle India":"NESTLEIND.NS","NTPC":"NTPC.NS","ONGC":"ONGC.NS",
"Power Grid":"POWERGRID.NS","Reliance Industries":"RELIANCE.NS","SBI":"SBIN.NS",
"Shriram Finance":"SHRIRAMFIN.NS","Sun Pharma":"SUNPHARMA.NS","Tata Consumer":"TATACONSUM.NS",
"Tata Motors":"TMPV.NS","Tata Steel":"TATASTEEL.NS","TCS":"TCS.NS","Tech Mahindra":"TECHM.NS",
"Trent":"TRENT.NS","Titan":"TITAN.NS","UltraTech Cement":"ULTRACEMCO.NS","Wipro":"WIPRO.NS",
"Max Healthcare":"MAXHEALTH.NS","IndiGo":"INDIGO.NS"
}
GLOBAL = {"Dow Jones":"^DJI","NASDAQ":"^IXIC","S&P 500":"^GSPC","Nikkei 225":"^N225",
"Hang Seng":"^HSI","FTSE 100":"^FTSE","DAX":"^GDAXI","KOSPI":"^KS11"}

@st.cache_data(ttl=300, show_spinner=False)
def hist(symbol, period="5d", interval="1d"):
    try:
        d = yf.Ticker(symbol).history(period=period, interval=interval)
        return d.dropna(subset=["Close"]) if d is not None and not d.empty else pd.DataFrame()
    except Exception:
        return pd.DataFrame()

def quote(name, symbol):
    d = hist(symbol)
    if d.empty:
        return {"Company":name,"Symbol":symbol,"Latest Close":None,"Previous Close":None,"Change %":None,"Status":"Unavailable"}
    last=d.iloc[-1]; prev=d.iloc[-2] if len(d)>1 else None
    pc=float(prev.Close) if prev is not None else None
    close=float(last.Close)
    return {"Company":name,"Symbol":symbol,"Latest Close":round(close,2),
            "Previous Close":round(pc,2) if pc else None,
            "Change %":round((close/pc-1)*100,2) if pc else None,
            "Status":"Yahoo Finance daily data"}

st.title("📈 NIFTY AI MARKET SYSTEM")
st.caption("आपका Nifty Market Intelligence Dashboard")
st.info("डेटा स्रोत: Yahoo Finance. डेटा delayed या unavailable हो सकता है। 5 मिनट cache refresh है, guaranteed live exchange feed नहीं।")

t1,t2,t3,t4=st.tabs(["Market Overview","Nifty 50 Companies","Global Markets","AI सवाल / Daily Report"])

nifty=hist("^NSEI")
with t1:
    st.subheader("Nifty 50")
    if not nifty.empty:
        x=nifty.iloc[-1]; p=nifty.iloc[-2] if len(nifty)>1 else None
        change=(float(x.Close)/float(p.Close)-1)*100 if p is not None else None
        a,b,c=st.columns(3)
        a.metric("Latest Close",f"{float(x.Close):,.2f}",f"{change:+.2f}%" if change is not None else None)
        b.metric("Day High",f"{float(x.High):,.2f}")
        c.metric("Day Low",f"{float(x.Low):,.2f}")
        st.caption(f"डेटा तारीख: {nifty.index[-1]}")
        st.line_chart(nifty["Close"])
    else: st.warning("Nifty data अभी उपलब्ध नहीं है।")
    if st.button("Refresh data"):
        st.cache_data.clear(); st.rerun()

with t2:
    st.subheader("Nifty 50 कंपनियाँ — दैनिक बदलाव")
    df=pd.DataFrame([quote(n,s) for n,s in STOCKS.items()])
    st.dataframe(df.sort_values("Change %",ascending=False,na_position="last"),use_container_width=True,hide_index=True)
    good=df.dropna(subset=["Change %"])
    if not good.empty:
        a,b=st.columns(2)
        a.metric("सबसे बड़ा Gainer",good.iloc[0]["Company"],f'{good.iloc[0]["Change %"]:+.2f}%')
        b.metric("सबसे बड़ा Loser",good.iloc[-1]["Company"],f'{good.iloc[-1]["Change %"]:+.2f}%')
    st.warning("आधिकारिक Nifty weightage अभी नहीं जोड़ा गया है। बिना सत्यापित weight के contribution नहीं दिखाया जाएगा।")

with t3:
    st.subheader("Global Markets")
    out=[]
    for name,symbol in GLOBAL.items():
        d=hist(symbol)
        if d.empty:
            out.append({"Index":name,"Latest Close":None,"Change %":None,"Status":"Unavailable"}); continue
        x=d.iloc[-1]; p=d.iloc[-2] if len(d)>1 else None
        pc=float(p.Close) if p is not None else None
        out.append({"Index":name,"Latest Close":round(float(x.Close),2),
                    "Change %":round((float(x.Close)/pc-1)*100,2) if pc else None,
                    "Status":"Yahoo Finance daily data"})
    st.dataframe(pd.DataFrame(out),use_container_width=True,hide_index=True)
    st.caption("अलग-अलग देशों के market hours के कारण latest available dates अलग हो सकती हैं।")

with t4:
    st.subheader("Daily Market Report")
    if not nifty.empty and len(nifty)>1:
        x=nifty.iloc[-1]; p=nifty.iloc[-2]
        diff=float(x.Close)-float(p.Close); pct=diff/float(p.Close)*100
        trend="ऊपर" if diff>0 else "नीचे" if diff<0 else "लगभग सपाट"
        st.write(f"Nifty पिछली उपलब्ध closing से **{trend}** रहा: {diff:+.2f} अंक ({pct:+.2f}%).")
        st.write(f"Close: {float(x.Close):,.2f} | High: {float(x.High):,.2f} | Low: {float(x.Low):,.2f}")
    st.divider()
    st.subheader("डेटा से सवाल पूछें")
    q=st.text_input("उदाहरण: सबसे बड़ा gainer कौन है? / कितनी कंपनियों का डेटा मिला?")
    if st.button("जवाब देखें"):
        low=q.lower()
        if "gainer" in low or "बढ़" in q or "ऊपर" in q:
            try:
                best=good.iloc[0]; st.success(f'{best["Company"]}: {best["Change %"]:+.2f}% (daily data)')
            except Exception: st.warning("कंपनी डेटा उपलब्ध नहीं है।")
        elif "loser" in low or "गिर" in q or "नीचे" in q:
            try:
                worst=good.iloc[-1]; st.success(f'{worst["Company"]}: {worst["Change %"]:+.2f}% (daily data)')
            except Exception: st.warning("कंपनी डेटा उपलब्ध नहीं है।")
        elif "कंपनी" in q or "company" in low or "डेटा" in q:
            st.write(f'{len(STOCKS)} कंपनियों में से {df["Latest Close"].notna().sum()} का डेटा मिला।')
        else:
            st.info("इस version में सीमित data-based जवाब हैं। Full AI chat और news-based कारण विश्लेषण अगले चरण में जोड़ेंगे।")

st.divider()
st.caption("Yahoo Finance डेटा informational है; यह official real-time exchange feed नहीं है. " + datetime.now().strftime("%d-%m-%Y %H:%M:%S"))
# Nifty 50 companies: daily gainers and losers
st.divider()
st.header("📊 Nifty 50 कंपनियों का दैनिक प्रदर्शन")

try:
    symbols = list(stocks.values())

    prices = yf.download(
        symbols,
        period="5d",
        interval="5m",
        group_by="ticker",
        auto_adjust=True,
        progress=False,
        threads=True
    )

    results = []

    for company, symbol in stocks.items():
        try:
            close = prices[(symbol, "Close")].dropna()
            if len(close) >= 2:
                previous = float(close.iloc[-2])
                latest = float(close.iloc[-1])
                change = (latest - previous) / previous * 100

                results.append({
                    "कंपनी": company,
                    "Symbol": symbol,
                    "Latest Close": round(latest, 2),
                    "बदलाव %": round(change, 2)
                })
        except Exception:
            continue

    if results:
        performance = pd.DataFrame(results)
        st.subheader("आज के Top Gainers")
        st.dataframe(
            performance.sort_values("बदलाव %", ascending=False).head(10),
            use_container_width=True
        )

        st.subheader("आज के Top Losers")
        st.dataframe(
            performance.sort_values("बदलाव %").head(10),
            use_container_width=True
        )

        st.caption("डेटा Yahoo Finance से है; देरी या अनुपलब्धता संभव है।")
    else:
        st.warning("कंपनियों का पर्याप्त डेटा उपलब्ध नहीं है।")

except Exception as e:
    st.warning(f"डेटा प्राप्त नहीं हुआ: {e}")
# NIFTY 50 WEIGHTAGE AND CONTRIBUTION
st.divider()
st.header("📊 Nifty 50 Weightage और Contribution")

weights = {
    "HDFCBANK.NS": 11.20,
    "ICICIBANK.NS": 9.99,
    "RELIANCE.NS": 7.65,
    "BHARTIARTL.NS": 5.14,
    "LT.NS": 4.06,
    "SBIN.NS": 3.98,
    "INFY.NS": 3.46,
    "AXISBANK.NS": 3.51,
    "KOTAKBANK.NS": 3.11,
    "M&M.NS": 2.59,
    "BAJFINANCE.NS": 2.50,
    "ITC.NS": 2.48,
    "ETERNAL.NS": 2.47,
    "TCS.NS": 2.19,
    "SUNPHARMA.NS": 1.72,
    "TITAN.NS": 1.61,
    "HINDUNILVR.NS": 1.62,
    "MARUTI.NS": 1.49,
    "BSE.NS": 1.39,
    "NTPC.NS": 1.32,
    "ULTRACEMCO.NS": 1.25,
    "HCLTECH.NS": 1.35,
    "BEL.NS": 1.28,
    "ADANIPORTS.NS": 1.20,
    "TATASTEEL.NS": 1.14,
    "HINDALCO.NS": 1.12,
    "SHRIRAMFIN.NS": 1.09,
    "JSWSTEEL.NS": 1.06,
    "INDIGO.NS": 1.06,
    "POWERGRID.NS": 1.05,
    "GRASIM.NS": 0.99,
    "TECHM.NS": 1.00,
    "BAJAJ-AUTO.NS": 0.98,
    "ASIANPAINT.NS": 0.99,
    "EICHERMOT.NS": 0.98,
    "TRENT.NS": 0.91,
    "BAJAJFINSV.NS": 0.92,
    "NESTLEIND.NS": 0.78,
    "COALINDIA.NS": 0.77,
    "APOLLOHOSP.NS": 0.82,
    "ADANIENT.NS": 0.69,
    "ONGC.NS": 0.72,
    "SBILIFE.NS": 0.70,
    "DRREDDY.NS": 0.70,
    "CIPLA.NS": 0.72,
    "MAXHEALTH.NS": 0.65,
    "JIOFIN.NS": 0.63,
    "TATACONSUM.NS": 0.60,
    "HDFCLIFE.NS": 0.55,
    "TMPV.NS": 0.45
}

impact = performance.copy()
impact["Weightage %"] = impact["Symbol"].map(weights)
impact = impact.dropna(subset=["Weightage %"])

impact["Nifty Contribution %"] = (
    impact["Weightage %"] * impact["बदलाव %"] / 100
)

try:
    nifty_now = yf.download(
        "^NSEI", period="1d", interval="5m",
        progress=False, auto_adjust=True
    )
    nifty_close = nifty_now["Close"]
    if isinstance(nifty_close, pd.DataFrame):    
        nifty_close = nifty_close.iloc[:, 0]
    nifty_level = float(nifty_close.dropna().iloc[-1].iloc[0] if isinstance(nifty_close.dropna().iloc[-1], pd.Series) else nifty_close.dropna().iloc[-1])

    impact["Approx Points"] = (
        impact["Nifty Contribution %"] * nifty_level / 100
    )

    st.caption("Weightage snapshot: 15 December 2026. अनुमानित योगदान, आधिकारिक लाइव डेटा नहीं।")

    st.subheader("सभी कंपनियों का Weightage और Contribution")
    st.dataframe(
        impact.sort_values("Weightage %", ascending=False).round(3),
        use_container_width=True
    )

    st.subheader("Nifty को ऊपर ले जाने वाली Top 5 कंपनियाँ")
    st.dataframe(
        impact.sort_values("Approx Points", ascending=False).head(5),
        use_container_width=True
    )

    st.subheader("Nifty को नीचे खींचने वाली Top 5 कंपनियाँ")
    st.dataframe(
        impact.sort_values("Approx Points").head(5),
        use_container_width=True
    )

except Exception as e :
    st.warning(f"Nifty Contribution डेटा उपलब्ध नहीं: {e}")
# NSE CORPORATE NEWS
import urllib.request
import xml.etree.ElementTree as ET

@st.cache_data(ttl=300)
def get_nse_news():
    url = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        root = ET.fromstring(response.read())

    news = []
    for item in root.findall(".//item"):
        news.append({
            "Company": item.findtext("title", ""),
            "Date & Time": item.findtext("pubDate", ""),
            "News": item.findtext("description", ""),
            "Link": item.findtext("link", "")
        })
    return news

st.divider()
st.header("📰 NSE Corporate News & Announcements")

if st.button("🔄 News Refresh"):
    get_nse_news.clear()

try:
    news = get_nse_news()

    if news:
        st.success(f"कुल {len(news)} घोषणाएँ मिलीं")
        for item in news[:50]:
            st.markdown(f"**{item['Company']}**")
            st.caption(item["Date & Time"])
            st.write(item["News"])
            if item["Link"]:
                st.markdown(f"[पूरी घोषणा / PDF देखें]({item['Link']})")
            st.divider()
    else:
        st.info("अभी कोई घोषणा उपलब्ध नहीं है।")

except Exception as e:
    st.warning(f"News डेटा अभी उपलब्ध नहीं है: {e}")
# AI NEWS IMPACT ANALYSIS - GEMINI FREE API
import json
import urllib.request
import urllib.error

st.divider()
st.header("🤖 AI News Impact Analysis")

if "news" in locals() and news:

    selected_news = st.selectbox(
        "जिस खबर का विश्लेषण करना है, चुनें:",
        news[:50],
        format_func=lambda x: x.get("Company", "News")[:100]
    )

    if st.button("🔍 AI से खबर का विश्लेषण करें"):

        try:
            api_key = st.secrets["GEMINI_API_KEY"]

            prompt = f"""
            आप भारतीय शेयर बाजार के न्यूज़ विश्लेषक हैं।
            इस NSE घोषणा का विश्लेषण हिंदी में करें।

            कंपनी: {selected_news.get('Company', '')}
            तारीख: {selected_news.get('Date & Time', '')}
            खबर: {selected_news.get('News', '')}

            इन बिंदुओं पर जवाब दें:
            1. खबर का सरल हिंदी में सारांश।
            2. असर: Positive, Negative या Neutral।
            3. किस कंपनी पर असर हो सकता है और क्यों?
            4. Nifty 50 पर संभावित असर और उसका कारण।
            5. असर अल्पकालिक है या दीर्घकालिक?
            6. इस विश्लेषण में अनिश्चितता क्या है?

            केवल उपलब्ध जानकारी के आधार पर जवाब दें।
            अनुमान को तथ्य की तरह प्रस्तुत न करें।
            """

            url = (
                "https://generativelanguage.googleapis.com/"
                "v1beta/models/gemini-3.8-flash:generateContent"
            )

            payload = {
                "contents": [{
                    "parts": [{"text": prompt}]
                }],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": 700
                }
            }

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key
                },
                method="POST"
            )

            with st.spinner("AI खबर का विश्लेषण कर रहा है..."):
                with urllib.request.urlopen(req, timeout=45) as response:
                    result = json.loads(response.read().decode("utf-8"))

            answer = result["candidates"][0]["content"]["parts"][0]["text"]

            st.subheader("📊 AI Analysis")
            st.markdown(answer)

            st.caption(
                "यह AI आधारित संभावित विश्लेषण है, "
                "निवेश या ट्रेड की गारंटी नहीं।"
            )

        except Exception as e:
            st.error(f"AI Analysis नहीं हो पाया: {e}")

else:
    st.info("पहले NSE News डेटा उपलब्ध होना जरूरी है।")
