# NMG NIFTY AI Market System — Operations Runbook

यह दस्तावेज़ वर्तमान implementation, आवश्यक setup और वास्तविक सीमाएँ बताता है। NMG research/monitoring app है; यह broker में अपने-आप order place नहीं करता और किसी prediction की guarantee नहीं देता।

## 1. क्या अपने-आप चलता है

- **Daily NIFTY report:** GitHub Actions cloud monitor लगभग हर 5 मिनट best-effort पर market/50 constituents/global indices/news डेटा refresh करता है और report files publish करता है। Yahoo Finance data indicative/delayed हो सकता है।
- **30-minute NIFTY scenario:** NSE session के दौरान FYERS option-chain snapshot लेता है, पर्याप्त snapshots मिलने पर forecast बनाता है और अगली eligible snapshot से evaluation करता है।
- **Option history:** history collector लगभग हर 5 मिनट NSE hours में selected NIFTY contracts की 1-minute candles Supabase में upsert करता है। वर्तमान सीमा 24 contracts है: ATM के पास 12 CE + 12 PE। यह full-chain archive नहीं है।
- **Mobile alerts:** Android worker नए GitHub alert-feed records लगभग हर 15 मिनट में poll करता है। यह instant Firebase push नहीं है; Android battery policy, force-stop या network से delay हो सकता है।
- **App:** Android APK एक WebView shell है जो Streamlit web app खोलता है। Daily और 30-minute report screens app में उपलब्ध हैं। Live Option Chain screen खुली रहने पर लगभग 60 सेकंड में refresh होती है।

GitHub scheduled jobs best-effort हैं; exact 5-minute execution guarantee नहीं है। Market-specific FYERS tasks NSE session के बाहर intentionally skip होते हैं।

## 2. Secrets / credentials

### Streamlit Cloud → App → Settings → Secrets

Required:
- SUPABASE_URL
- SUPABASE_ANON_KEY
- SUPABASE_SERVICE_ROLE_KEY (server-only; Android/app client में कभी न रखें)
- ADMIN_EMAIL
- NMG_COOKIE_PASSWORD (कम-से-कम 32 random characters)
- FYERS_APP_ID
- FYERS_SECRET_ID
- FYERS_REDIRECT_URI (FYERS developer app में registered redirect URI से exact match)

Optional:
- GEMINI_API_KEY — AI news explanation / next-session analysis के लिए। Free quota या provider 503 होने पर technical fallback चलता है; AI-generated report उपलब्ध होने की guarantee नहीं।

### GitHub repository → Settings → Secrets and variables → Actions

Required:
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- FYERS_APP_ID

Optional:
- GEMINI_API_KEY

Streamlit secrets और GitHub Actions secrets अलग-अलग stores हैं। Secret values को chat, screenshots, issue या repository में कभी न डालें।

## 3. Supabase one-time setup

Supabase Dashboard → SQL Editor में repository की ये दोनों files उसी Supabase project पर एक बार run करें:
1. supabase/nmg_option_history_schema.sql
2. supabase/nmg_option_prediction_schema.sql

ये server-side tables बनाती हैं और RLS enabled रखती हैं। Public/anon users के लिए service-role access policy नहीं बनानी है।

## 4. FYERS one-time / reconnect setup

1. Streamlit app में administrator account से login करें।
2. 30 Minutes → FYERS Live Connection खोलें।
3. Connect / Reconnect FYERS दबाकर FYERS login और PIN/2FA पूरा करें।
4. वापस app में आने पर “shared connection saved” दिखना चाहिए।
5. Market hours में Live Option Chain में current NIFTY spot और CE/PE quotes देखें।

Token expire हो सकता है। “saved” banner alone live connection का proof नहीं है; actual quotes / collector logs से verify करें। अगर collector कहे कि shared token missing या invalid है, administrator को reconnect करना होगा।

## 5. Verification checklist

- GitHub Actions → NMG 1-minute Option History Collector: latest run के log में contracts और rows_upserted positive होने चाहिए।
- Supabase Table Editor → nmg_option_candles: current trading date की rows और recent candle_at मौजूद हों।
- GitHub Actions → NMG 24x7 Cloud Market Monitor: run successful हो और logs में 30-minute scenario engine का output देखें।
- Market hours में reports/nifty-30m-scenario.json में snapshots बढ़ने चाहिए; forecast तभी बनेगा जब पर्याप्त recent FYERS snapshots मिलें।
- Android app में notifications permission allow करें और battery settings में app को restricted न रखें।

## 6. Known limitations

- Yahoo Finance is not an exchange-grade real-time feed; prices may be delayed or unavailable.
- Option history is limited to the selected 24 contracts, not every strike/expiry.
- 30-minute forecast is experimental research, not a guaranteed signal. If FYERS data is unavailable or snapshots are insufficient, the system must show waiting/unavailable rather than invent data.
- Free Gemini quota can be exhausted or return HTTP 503. The technical fallback remains available but is not AI news analysis.
- Android background polling is approximately 15 minutes, not instant push. Actual delivery must be checked on a physical Android device.
- The APK is a WebView wrapper; the web app and GitHub workflows are the main compute services.

## 7. Troubleshooting

- **Shared FYERS token missing/invalid:** administrator reconnects FYERS in the app; verify app ID and exact redirect URI.
- **No option candle rows:** inspect collector logs for contracts, rows_upserted, FYERS history errors and Supabase REST errors. Confirm the two SQL files were applied to the correct project.
- **No 30-minute forecast:** check that snapshots are accumulating during NSE hours and that there are at least five recent snapshots spanning approximately 30 minutes.
- **AI HTTP 429/503:** free AI provider quota/service issue; use the labelled technical fallback. Do not treat fallback as AI output.
- **No Android alert:** allow notification permission, keep internet enabled, avoid Force stop, and remove restrictive battery optimisation for NMG.

Never expose Supabase service-role key, FYERS secret, access token, PIN or OTP.
