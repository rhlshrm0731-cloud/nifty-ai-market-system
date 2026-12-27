# NMG on Oracle Cloud Always Free (Ubuntu)

This deployment keeps the Streamlit process running under systemd and runs the market/news collector every five minutes. It does **not** guarantee exchange data 24/7: NSE is closed outside market hours, FYERS/Yahoo/API limits apply, and Oracle can reclaim idle Always Free compute instances. Oracle's published Always Free allowance currently includes up to 2 OCPUs and 12 GB RAM on Ampere A1, subject to region capacity and account eligibility.

## 1. Create the VM (account owner action required)

1. Create/sign in to an Oracle Cloud account: https://www.oracle.com/cloud/free/
2. In the tenancy's **home region**, create an Ubuntu VM using an **Always Free Eligible** shape only. Prefer Ampere A1 with 2 OCPUs / 12 GB RAM if available.
3. Use a strong SSH key. Do not share the private key.
4. Assign a public IPv4 and allow TCP 22 from your own IP. For initial testing allow TCP 8501 from your own IP only. Do not expose SSH to the whole internet.
5. If A1 reports out of host capacity, try later or another availability domain in the home region. Do not select paid shapes or paid storage.

## 2. Install NMG

SSH into the VM, then run:

```bash
sudo apt-get update
sudo apt-get install -y git
git clone https://github.com/rhlshrm0731-cloud/nifty-ai-market-system.git
cd nifty-ai-market-system
sudo bash deploy/oci/install-ubuntu.sh
```

The installer creates a restricted `nmg` service user, Python virtual environment, Streamlit systemd service, and five-minute systemd timer.

## 3. Add secrets privately on the VM

Never put secrets in GitHub files, screenshots, or chat.

`/etc/nmg/nmg.env` (root-owned, group nmg, mode 0640):
```bash
GEMINI_API_KEY=your_private_key
```

Create `/opt/nmg/.streamlit/secrets.toml` (owner nmg:nmg, mode 0600) with the existing app's required keys:
```toml
SUPABASE_URL = "..."
SUPABASE_ANON_KEY = "..."
SUPABASE_SERVICE_ROLE_KEY = "..."
NMG_COOKIE_PASSWORD = "..."
FYERS_APP_ID = "..."
FYERS_SECRET_ID = "..."
FYERS_REDIRECT_URI = "..."
```

Use the same trusted credentials already configured for NMG; never send them to anyone. Then:
```bash
sudo chown -R nmg:nmg /opt/nmg/.streamlit
sudo chmod 700 /opt/nmg/.streamlit
sudo chmod 600 /opt/nmg/.streamlit/secrets.toml
sudo systemctl restart nmg-streamlit
sudo systemctl start nmg-cloud-monitor.service
sudo systemctl status nmg-streamlit nmg-cloud-monitor.timer --no-pager
```

## 4. Verify

```bash
sudo journalctl -u nmg-streamlit -n 100 --no-pager
sudo journalctl -u nmg-cloud-monitor.service -n 100 --no-pager
sudo systemctl list-timers nmg-cloud-monitor.timer
```

The app listens on port 8501. Before opening it publicly, configure HTTPS with a reverse proxy and restrict firewall rules. Do not expose port 8501 or secrets broadly. The FYERS shared token still needs periodic re-authentication when it expires.

## Important limitations

- Oracle account creation, identity/payment verification, and VM provisioning must be completed by the account owner; this repository integration cannot create a cloud tenancy or accept billing/identity terms on the user's behalf.
- Always Free capacity is not guaranteed in every region. Oracle states idle Always Free compute instances can be reclaimed under its utilization policy.
- Five-minute collector runs are best effort, not a tick-by-tick exchange feed. Outside trading sessions, only the latest available candle/news can be reported.
- Check that all provisioned resources are marked **Always Free**. Avoid paid shapes, boot volumes, IP/network extras, and trial-credit overages.
