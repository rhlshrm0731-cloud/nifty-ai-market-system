"""NMG option-chain evidence scorer and transparent premium predictor.
Signals are rules-based research outputs, not calibrated probabilities or trade orders.
"""
import json
import urllib.request
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")


def score_option_chain(chain):
    """Return a transparent CE/PE/WAIT decision from the supplied option-chain snapshot."""
    # A directional score is unsafe unless every independent input exists.
    required = {"option_type", "strike", "ltp", "oi", "volume", "change_oi",
                "bid_price", "ask_price"}
    missing = sorted(required - set(chain.columns))
    if missing:
        return {"side": "WAIT", "reasons": ["अधूरा Option Chain डेटा; आवश्यक fields missing: " + ", ".join(missing)],
                "evidence": {}, "contract": None}

    d = chain.copy()
    d["option_type"] = d["option_type"].astype(str).str.upper().str.strip()
    d = d[d.option_type.isin(["CE", "PE"])].copy()
    numeric_fields = ["strike", "ltp", "oi", "volume", "change_oi", "bid_price", "ask_price"]
    for col in numeric_fields:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    # Never convert missing OI/volume/quotes to zero: that can create a false bias.
    if d[numeric_fields].isna().any().any():
        return {"side": "WAIT", "reasons": ["Option Chain में कुछ OI/Volume/Bid/Ask values missing हैं; साफ snapshot मिलने तक WAIT।"],
                "evidence": {}, "contract": None}
    if (d[["strike", "ltp"]] <= 0).any().any() or (d[["oi", "volume"]] < 0).any().any():
        return {"side": "WAIT", "reasons": ["Option Chain में invalid strike/price/OI/volume values मिलीं।"],
                "evidence": {}, "contract": None}
    if ((d.bid_price <= 0) | (d.ask_price <= 0) | (d.ask_price < d.bid_price)).any():
        return {"side": "WAIT", "reasons": ["Bid/Ask quote invalid या crossed है; signal रोका गया।"],
                "evidence": {}, "contract": None}
    d = d[(d.ltp > 0) & (d.strike > 0)].copy()
    if d.empty:
        return {"side": "WAIT", "reasons": ["Valid CE/PE quotes नहीं मिले।"],
                "evidence": {}, "contract": None}

    # Compare only the returned near-ATM band; never describe it as full-market OI.
    atm = float(d.loc[(d.strike - d.attrs.get("spot", d.strike.median())).abs().idxmin(), "strike"])
    near = d[d.strike.between(atm - 300, atm + 300)].copy()
    ce = near[near.option_type.eq("CE")]
    pe = near[near.option_type.eq("PE")]
    call_oi, put_oi = float(ce.oi.sum()), float(pe.oi.sum())
    call_vol, put_vol = float(ce.volume.sum()), float(pe.volume.sum())
    call_change, put_change = float(ce.change_oi.sum()), float(pe.change_oi.sum())
    pcr = put_oi / call_oi if call_oi > 0 else None
    vol_ratio = put_vol / call_vol if call_vol > 0 else None

    bull_checks = {
        "PCR": pcr is not None and pcr >= 1.05,
        "OI change": put_change > 0 and call_change <= 0,
        "Volume": vol_ratio is not None and vol_ratio >= 1.10,
    }
    bear_checks = {
        "PCR": pcr is not None and pcr <= 0.95,
        "OI change": call_change > 0 and put_change <= 0,
        "Volume": vol_ratio is not None and vol_ratio <= (1 / 1.10),
    }
    bull_score, bear_score = sum(bull_checks.values()), sum(bear_checks.values())
    if bull_score >= 2 and bull_score > bear_score:
        side = "CE"
    elif bear_score >= 2 and bear_score > bull_score:
        side = "PE"
    else:
        side = "WAIT"

    reasons = []
    reasons.append(f"PCR: {pcr:.3f}" if pcr is not None else "PCR: उपलब्ध नहीं (Call OI शून्य)")
    reasons.append(f"CE/PE OI change: {call_change:,.0f} / {put_change:,.0f}")
    reasons.append(f"CE/PE volume: {call_vol:,.0f} / {put_vol:,.0f}")
    reasons.append(f"Evidence agreement: CE {bull_score}/3, PE {bear_score}/3 (यह probability नहीं है)")
    if side == "WAIT":
        reasons.append("कम-से-कम 2 स्वतंत्र checks एक ही दिशा में सहमत नहीं; इसलिए WAIT।")
        return {"side": side, "reasons": reasons, "evidence": {
            "pcr": pcr, "call_oi": call_oi, "put_oi": put_oi,
            "call_oi_change": call_change, "put_oi_change": put_change,
            "call_volume": call_vol, "put_volume": put_vol,
            "call_score": bull_score, "put_score": bear_score,
        }, "contract": None}

    candidates = near[near.option_type.eq(side)].copy()
    candidates["spread_pct"] = ((candidates.ask_price - candidates.bid_price) /
                                candidates.ltp * 100).where(
                                    (candidates.bid_price > 0) & (candidates.ask_price >= candidates.bid_price), 999)
    candidates = candidates[(candidates.spread_pct <= 2.5) & (candidates.ltp >= 10)]
    if candidates.empty:
        reasons.append("दिशा के checks मिले, लेकिन ₹10+ premium और 2.5% तक spread वाला contract नहीं मिला; WAIT।")
        return {"side": "WAIT", "reasons": reasons, "evidence": {
            "pcr": pcr, "call_oi_change": call_change, "put_oi_change": put_change,
            "call_volume": call_vol, "put_volume": put_vol,
            "call_score": bull_score, "put_score": bear_score,
        }, "contract": None}
    candidates["atm_distance"] = (candidates.strike - atm).abs()
    row = candidates.sort_values(["atm_distance", "spread_pct", "volume"],
                                 ascending=[True, True, False]).iloc[0]
    contract = {
        "symbol": str(row.get("symbol", "")), "option_type": side,
        "strike": float(row.strike), "ltp": float(row.ltp),
        "bid": float(row.bid_price), "ask": float(row.ask_price),
        "spread_pct": float(row.spread_pct), "volume": float(row.volume),
        "oi": float(row.oi), "change_oi": float(row.change_oi),
    }
    reasons.append("Contract चयन: ATM के सबसे नज़दीक, spread filter पास, फिर volume से tie-break।")
    return {"side": side, "reasons": reasons, "evidence": {
        "pcr": pcr, "call_oi": call_oi, "put_oi": put_oi,
        "call_oi_change": call_change, "put_oi_change": put_change,
        "call_volume": call_vol, "put_volume": put_vol,
        "call_score": bull_score, "put_score": bear_score,
    }, "contract": contract}


def _db(method, table, payload=None, query=""):
    base = str(st.secrets.get("SUPABASE_URL", "")).rstrip("/")
    key = str(st.secrets.get("SUPABASE_SERVICE_ROLE_KEY", ""))
    if not base or not key:
        raise RuntimeError("Supabase server credentials missing")
    url = base + "/rest/v1/" + table + (("?" + query) if query else "")
    body = json.dumps(payload, default=str).encode() if payload is not None else None
    headers = {"apikey": key, "Authorization": "Bearer " + key,
               "Content-Type": "application/json", "Prefer": "return=representation"}
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else []


def render_premium_predictor(chain, spot, is_admin=False):
    now = datetime.now(IST)
    st.subheader("NIFTY Premium Predictor")
    st.caption("Rules-based evidence scorer • live FYERS option-chain snapshot • no order execution")
    if now.weekday() >= 5 or not (time(9, 15) <= now.time() <= time(15, 30)):
        st.info("Market बंद है। अगला live analysis NSE session में उपलब्ध होगा।")
    # Restore the last saved signal after a browser refresh or a new Streamlit session.
    if "nmg_last_pred" not in st.session_state:
        try:
            saved_rows = _db(
                "GET", "nmg_option_predictions",
                query="select=created_at,feature_snapshot&order=created_at.desc&limit=1"
            )
            if saved_rows and isinstance(saved_rows[0].get("feature_snapshot"), dict):
                restored = dict(saved_rows[0]["feature_snapshot"])
                restored.setdefault("created_at", saved_rows[0].get("created_at", ""))
                restored["run_mode"] = "restored_from_history"
                st.session_state["nmg_last_pred"] = restored
                st.caption("पिछला saved signal database से restore किया गया है।")
        except Exception as exc:
            st.caption("Saved signal restore नहीं हुआ: " + str(exc)[:160])

    # Show feed completeness before interpreting any signal.
    required_fields = ["option_type", "strike", "ltp", "oi", "volume",
                       "change_oi", "bid_price", "ask_price"]
    missing_fields = [field for field in required_fields if field not in chain.columns]
    ce_count = int(chain["option_type"].astype(str).str.upper().eq("CE").sum()) if "option_type" in chain else 0
    pe_count = int(chain["option_type"].astype(str).str.upper().eq("PE").sum()) if "option_type" in chain else 0
    st.caption(
        f"Live snapshot: {ce_count} CE + {pe_count} PE rows • "
        + ("Missing fields: " + ", ".join(missing_fields) if missing_fields else "Required fields present")
        + f" • Received {now:%H:%M:%S} IST"
    )

    manual_run = st.button("इस समय का नया analysis चलाएँ", type="primary", key="nmg_premium_run")
    # Allow a short 5-minute execution window after each quarter-hour boundary.
    # This avoids missing the slot when Streamlit refresh is a few seconds late.
    slot_start = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    slot = slot_start.isoformat()
    within_slot_window = (now.minute % 15) <= 4
    auto_due = (
        now.weekday() < 5 and time(9, 15) <= now.time() <= time(15, 30)
        and within_slot_window
        and st.session_state.get("nmg_last_auto_prediction_slot") != slot
    )
    if manual_run or auto_due:
        if spot is None or chain is None or chain.empty:
            st.error("Valid NIFTY spot/option quote नहीं मिला।")
        else:
            if auto_due:
                st.session_state["nmg_last_auto_prediction_slot"] = slot
            d = chain.copy()
            d.attrs["spot"] = float(spot)
            result = score_option_chain(d)
            contract = result.get("contract")
            pred = {"side": result["side"], "reasons": result["reasons"],
                    "evidence": result["evidence"], "contract": contract,
                    "spot": float(spot), "created_at": now.isoformat(),
                    "run_mode": "automatic_15m" if auto_due and not manual_run else "manual"}
            st.session_state["nmg_last_pred"] = pred
            # Persist every analysis, including WAIT. WAIT rows use the NIFTY
            # index as their neutral reference instrument; no option is recommended.
            payload = {
                "created_at": now.isoformat(), "market_date": now.date().isoformat(),
                "symbol": contract["symbol"] if contract else "NSE:NIFTY50-INDEX",
                "option_type": contract["option_type"] if contract else "WAIT",
                "strike": contract["strike"] if contract else float(spot),
                "start_premium": contract["ltp"] if contract else float(spot),
                "nifty_spot": float(spot), "horizon_minutes": [10, 15],
                "target_10m_low": None, "target_10m_high": None,
                "target_15m_low": None, "target_15m_high": None,
                "feature_snapshot": pred, "rationale": " | ".join(result["reasons"]),
                "model_version": "nmg-evidence-v3", "status": "pending"
            }
            try:
                saved = _db("POST", "nmg_option_predictions", payload)
                st.session_state["nmg_last_pred_id"] = saved[0].get("id") if saved else None
                if contract:
                    st.success("CE/PE research prediction permanent history में save हुआ।")
                else:
                    st.info("WAIT analysis भी permanent history में save हुआ; इसे trade signal नहीं माना जाएगा।")
            except Exception as exc:
                st.error("Analysis बन गया, लेकिन permanent history save नहीं हुई: " + str(exc)[:220])


    pred = st.session_state.get("nmg_last_pred")
    if pred:
        side = pred.get("side", "WAIT")
        if side == "CE":
            st.success("CE BIAS — केवल research signal")
        elif side == "PE":
            st.error("PE BIAS — केवल research signal")
        else:
            st.warning("WAIT — अभी पर्याप्त सहमति नहीं")
        st.write("**यह निर्णय क्यों आया?**")
        for reason in pred.get("reasons", []):
            st.write("• " + reason)
        ev = pred.get("evidence", {})
        a, b, c = st.columns(3)
        a.metric("PCR", f"{ev['pcr']:.3f}" if ev.get("pcr") is not None else "N/A")
        b.metric("CE evidence", f"{ev.get('call_score', 0)}/3")
        c.metric("PE evidence", f"{ev.get('put_score', 0)}/3")
        if pred.get("contract"):
            contract = pred["contract"]
            a, b, c = st.columns(3)
            a.metric("Selected strike", str(contract["strike"]))
            b.metric("Premium", f"₹{contract['ltp']:.2f}")
            c.metric("Bid/ask spread", f"{contract['spread_pct']:.2f}%")
            st.caption(f"Contract: {contract['symbol']} • NIFTY spot at analysis: {pred['spot']:,.2f}")
        st.caption("Evidence score कोई calibrated accuracy या profit probability नहीं है। OI/PCR/volume अकेले breakout की पुष्टि नहीं करते; NIFTY price action, levels, volatility और risk limits अलग से जाँचें।")

    if not is_admin:
        return
    st.divider()
    st.subheader("Saved Prediction History & Evaluation")
    try:
        rows = _db("GET", "nmg_option_predictions",
                   query="select=id,created_at,symbol,option_type,strike,start_premium,status&order=created_at.desc&limit=50")
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            evaluations = _db("GET", "nmg_option_prediction_evaluations",
                query="select=prediction_id,horizon_minutes,evaluated_at,actual_premium,actual_change_pct,target_hit,direction_correct,data_status,notes&order=evaluated_at.desc&limit=200")
            if evaluations:
                ids = {str(row.get("id")) for row in rows}
                eval_df = pd.DataFrame(evaluations)
                eval_df = eval_df[eval_df["prediction_id"].astype(str).isin(ids)]
                if not eval_df.empty:
                    st.subheader("10m / 15m verified checkpoint results")
                    st.dataframe(eval_df.drop(columns=["prediction_id"]), use_container_width=True, hide_index=True)
                    valid = eval_df[eval_df["data_status"].astype(str).str.startswith("verified")]
                    if not valid.empty:
                        changes = pd.to_numeric(valid["actual_change_pct"], errors="coerce").dropna()
                        x, y, z = st.columns(3)
                        x.metric("Verified checkpoints", str(len(valid)))
                        y.metric("Positive premium moves", str(int((changes > 0).sum())))
                        z.metric("Negative / flat moves", str(int((changes <= 0).sum())))
                    st.caption("ये scheduled checkpoints हैं; exact-minute fill या बीच के समय का target-touch/high-low नहीं। Late/missed checkpoints अलग status में रहते हैं।")
                else:
                    st.caption("इस history के लिए verified evaluation checkpoints अभी नहीं हैं।")
            else:
                st.caption("Evaluation checkpoints अभी रिकॉर्ड नहीं हुए हैं।")
        else:
            st.caption("अभी prediction history खाली है।")
    except Exception as exc:
        st.warning("History/evaluation tables उपलब्ध नहीं हैं। Supabase SQL schema और server secrets जाँचें। " + str(exc)[:180])
