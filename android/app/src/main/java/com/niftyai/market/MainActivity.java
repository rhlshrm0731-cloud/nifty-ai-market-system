package com.niftyai.market;

import android.app.Activity;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.os.Build;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.OneTimeWorkRequest;
import androidx.work.WorkManager;

import java.util.concurrent.TimeUnit;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.DecimalFormat;
import java.util.Locale;

public class MainActivity extends Activity {
    private static final String DATA_URL =
        "https://raw.githubusercontent.com/rhlshrm0731-cloud/nifty-ai-market-system/main/reports/latest.json";
    private static final String WEB_URL =
        "https://nifty-ai-market-system-ahuxqxmjgfqynoc5mjj9aa.streamlit.app/";
    private static final int BG = Color.rgb(7, 17, 31);
    private static final int PANEL = Color.rgb(15, 31, 51);
    private static final int TEXT = Color.rgb(239, 246, 255);
    private static final int MUTED = Color.rgb(195, 211, 228);
    private static final int GREEN = Color.rgb(75, 230, 180);
    private static final int RED = Color.rgb(255, 112, 132);

    private LinearLayout root, content;
    private TextView updated;
    private ScrollView dashboardScroll;
    private WebView webView;
    private boolean showingWeb = false;
    private boolean fetching = false;
    private static final String PREFS = "nmg_dashboard_cache";
    private static final String CACHE_KEY = "latest_json";
    private static final long REFRESH_MS = 5 * 60 * 1000L;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final DecimalFormat number = new DecimalFormat("#,##0.00");

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        setupMarketNotifications();
        // Public NMG requires Supabase email/password authentication.
        // Start inside the app's authenticated Streamlit experience.
        openFullAnalysis();
    }


    private void setupMarketNotifications() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(
                    "nmg_market_alerts", "NMG Market Alerts", NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription("NIFTY major moves, market news and forecast updates");
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) manager.createNotificationChannel(channel);
        }
        if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(this, "android.permission.POST_NOTIFICATIONS")
                        != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this,
                    new String[]{"android.permission.POST_NOTIFICATIONS"}, 701);
        }
        Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED).build();
        PeriodicWorkRequest periodic = new PeriodicWorkRequest.Builder(
                NmgAlertWorker.class, 15, TimeUnit.MINUTES)
                .setConstraints(constraints).build();
        WorkManager.getInstance(this).enqueueUniquePeriodicWork(
                "nmg-market-alert-poll", ExistingPeriodicWorkPolicy.UPDATE, periodic);
        OneTimeWorkRequest firstCheck = new OneTimeWorkRequest.Builder(NmgAlertWorker.class)
                .setConstraints(constraints).build();
        WorkManager.getInstance(this).enqueue(firstCheck);
    }

    private void showDashboard() {
        showingWeb = false;
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(18), dp(18), dp(18), dp(12));
        header.setOrientation(LinearLayout.HORIZONTAL);

        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.VERTICAL);
        TextView title = text("NMG  |  NIFTY DASHBOARD", 19, TEXT, true);
        TextView subtitle = text("INDIA + GLOBAL MARKET MONITOR", 10, MUTED, true);
        brand.addView(title); brand.addView(subtitle);
        header.addView(brand, new LinearLayout.LayoutParams(0, -2, 1));

        Button refresh = button("↻ Refresh");
        refresh.setOnClickListener(v -> refreshData());
        header.addView(refresh);
        root.addView(header);

        dashboardScroll = new ScrollView(this);
        content = new LinearLayout(this);
        content.setPadding(dp(16), dp(4), dp(16), dp(28));
        content.setOrientation(LinearLayout.VERTICAL);
        dashboardScroll.addView(content);
        root.addView(dashboardScroll, new LinearLayout.LayoutParams(-1, 0, 1));

        updated = text("Market data लोड हो रहा है…", 12, MUTED, false);
        updated.setPadding(dp(18), dp(8), dp(18), dp(8));
        root.addView(updated);

        Button full = button("पूरा NMG Analysis खोलें  →");
        full.setOnClickListener(v -> openFullAnalysis());
        LinearLayout.LayoutParams fp = new LinearLayout.LayoutParams(-1, dp(50));
        fp.setMargins(dp(16), dp(4), dp(16), dp(16));
        root.addView(full, fp);

        setContentView(root);
        addLoading();
    }

    private void addLoading() {
        content.removeAllViews();
        content.addView(text("पहली बार डेटा लोड हो रहा है…", 14, MUTED, false));
    }

    private void loadCachedData() {
        try {
            String cached = getSharedPreferences(PREFS, MODE_PRIVATE).getString(CACHE_KEY, "");
            if (cached != null && !cached.isEmpty()) {
                renderData(new JSONObject(cached), true);
            }
        } catch (Exception ignored) { }
    }

    private final Runnable autoRefresh = new Runnable() {
        @Override public void run() {
            if (!showingWeb) refreshData();
            handler.postDelayed(this, REFRESH_MS);
        }
    };

    private void refreshData() {
        if (showingWeb || fetching) return;
        fetching = true;
        if (updated != null) updated.setText("डेटा बैकग्राउंड में अपडेट हो रहा है…");
        new Thread(() -> {
            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(DATA_URL).openConnection();
                conn.setConnectTimeout(12000);
                conn.setReadTimeout(12000);
                conn.setRequestProperty("Cache-Control", "no-cache");
                StringBuilder body = new StringBuilder();
                try (BufferedReader reader = new BufferedReader(
                        new InputStreamReader(conn.getInputStream(), "UTF-8"))) {
                    String line;
                    while ((line = reader.readLine()) != null) body.append(line);
                }
                JSONObject data = new JSONObject(body.toString());
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                        .putString(CACHE_KEY, data.toString()).apply();
                handler.post(() -> renderData(data, false));
            } catch (Exception e) {
                handler.post(() -> showLoadError());
            } finally {
                if (conn != null) conn.disconnect();
                handler.post(() -> fetching = false);
            }
        }).start();
    }

    private void showLoadError() {
        if (showingWeb) return;
        if (content == null || content.getChildCount() == 0) {
            content.addView(cardText("पहली बार डेटा लेने के लिए इंटरनेट चाहिए। कनेक्शन जाँचकर Refresh दबाएँ।", RED));
        }
        updated.setText("नेटवर्क उपलब्ध नहीं • पिछला सेव डेटा दिखाया जा रहा है");
    }

    private void renderData(JSONObject data, boolean cached) {
        if (showingWeb || content == null) return;
        content.removeAllViews();

        JSONArray indices = data.optJSONArray("indices");
        JSONObject nifty = findByName(indices, "Nifty 50");
        section("NIFTY 50");
        if (nifty != null) addIndexCard(nifty, true);
        else content.addView(cardText("NIFTY 50 डेटा अभी उपलब्ध नहीं है", MUTED));

        section("GLOBAL MARKETS");
        String[] globalNames = {"Dow Jones", "NASDAQ", "S&P 500", "Nikkei 225",
                "Hang Seng", "FTSE 100", "DAX", "KOSPI"};
        for (String name : globalNames) {
            JSONObject item = findByName(indices, name);
            if (item != null) addIndexRow(item);
        }

        JSONObject breadth = data.optJSONObject("market_breadth");
        section("NIFTY 50 MARKET BREADTH");
        if (breadth != null) {
            LinearLayout row = horizontal();
            row.addView(metric("Advances", breadth.optInt("advances", 0), GREEN), weight());
            row.addView(metric("Declines", breadth.optInt("declines", 0), RED), weight());
            row.addView(metric("Unchanged", breadth.optInt("unchanged", 0), MUTED), weight());
            content.addView(row);
        }

        section("TOP GAINERS");
        addStocks(data.optJSONArray("top_gainers"), true);
        section("TOP LOSERS");
        addStocks(data.optJSONArray("top_losers"), false);

        String generated = data.optString("generated_at_ist", "समय उपलब्ध नहीं");
        String source = data.optString("data_source", "Yahoo Finance");
        updated.setText((cached ? "सेव किया हुआ डेटा • " : "अभी अपडेट हुआ • ") + generated + "  •  " + source
                + "  •  Market data delayed हो सकता है");
    }

    private JSONObject findByName(JSONArray array, String name) {
        if (array == null) return null;
        for (int i = 0; i < array.length(); i++) {
            JSONObject obj = array.optJSONObject(i);
            if (obj != null && name.equalsIgnoreCase(obj.optString("name"))) return obj;
        }
        return null;
    }

    private void addIndexCard(JSONObject item, boolean featured) {
        LinearLayout box = panel();
        TextView name = text(item.optString("name"), 14, MUTED, true);
        box.addView(name);
        if ("ok".equals(item.optString("status"))) {
            TextView value = text(format(item.optDouble("latest", 0)), 30, TEXT, true);
            value.setPadding(0, dp(7), 0, 0);
            box.addView(value);
            double change = item.optDouble("change_pct", 0);
            TextView delta = text(String.format(Locale.US, "%+.2f%%", change), 15,
                    change >= 0 ? GREEN : RED, true);
            box.addView(delta);
            TextView range = text("Open  " + format(item.optDouble("open", 0))
                    + "     High  " + format(item.optDouble("high", 0))
                    + "     Low  " + format(item.optDouble("low", 0)), 11, MUTED, false);
            range.setPadding(0, dp(9), 0, 0);
            box.addView(range);
        } else {
            box.addView(text("डेटा उपलब्ध नहीं", 14, MUTED, false));
        }
        content.addView(box);
    }

    private void addIndexRow(JSONObject item) {
        LinearLayout box = horizontal();
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(dp(13), dp(12), dp(13), dp(12));
        box.setBackground(round(PANEL, 14));
        TextView name = text(item.optString("name"), 14, TEXT, true);
        box.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
        if ("ok".equals(item.optString("status"))) {
            TextView value = text(format(item.optDouble("latest", 0)), 13, TEXT, true);
            value.setGravity(Gravity.RIGHT);
            box.addView(value);
            double pct = item.optDouble("change_pct", 0);
            TextView change = text(String.format(Locale.US, "%+.2f%%", pct), 12,
                    pct >= 0 ? GREEN : RED, true);
            change.setGravity(Gravity.RIGHT);
            LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(dp(76), -2);
            box.addView(change, cp);
        } else {
            box.addView(text("Unavailable", 11, MUTED, false));
        }
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.bottomMargin = dp(7);
        content.addView(box, p);
    }

    private void addStocks(JSONArray array, boolean positive) {
        if (array == null || array.length() == 0) {
            content.addView(cardText("अभी पर्याप्त डेटा उपलब्ध नहीं है", MUTED));
            return;
        }
        for (int i = 0; i < array.length(); i++) {
            JSONObject stock = array.optJSONObject(i);
            if (stock == null) continue;
            LinearLayout row = horizontal();
            row.setPadding(dp(13), dp(10), dp(13), dp(10));
            row.setBackground(round(PANEL, 12));
            TextView name = text(stock.optString("name"), 13, TEXT, true);
            row.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
            double pct = stock.optDouble("change_pct", 0);
            TextView value = text(String.format(Locale.US, "%+.2f%%", pct), 13,
                    positive ? GREEN : RED, true);
            row.addView(value);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
            p.bottomMargin = dp(6);
            content.addView(row, p);
        }
    }

    private void section(String label) {
        TextView t = text(label, 12, GREEN, true);
        t.setLetterSpacing(0.08f);
        t.setPadding(dp(2), dp(19), dp(2), dp(9));
        content.addView(t);
    }

    private LinearLayout panel() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(16), dp(16), dp(16), dp(16));
        box.setBackground(round(PANEL, 18));
        return box;
    }

    private TextView cardText(String value, int color) {
        TextView t = text(value, 13, color, false);
        t.setPadding(dp(14), dp(14), dp(14), dp(14));
        t.setBackground(round(PANEL, 14));
        return t;
    }

    private LinearLayout metric(String label, int value, int color) {
        LinearLayout box = panel();
        TextView n = text(String.valueOf(value), 22, color, true);
        TextView l = text(label, 11, MUTED, false);
        box.addView(n); box.addView(l);
        return box;
    }

    private LinearLayout horizontal() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.HORIZONTAL);
        return l;
    }

    private LinearLayout.LayoutParams weight() {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, 1);
        p.setMargins(dp(3), 0, dp(3), 0);
        return p;
    }

    private TextView text(String value, int size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(value);
        t.setTextSize(size);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return t;
    }

    private Button button(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.rgb(5, 28, 27));
        b.setBackground(round(GREEN, 14));
        return b;
    }

    private GradientDrawable round(int color, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radius));
        return d;
    }

    private String format(double value) { return number.format(value); }
    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }

    private void openFullAnalysis() {
        showingWeb = true;
        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setLoadsImagesAutomatically(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setJavaScriptCanOpenWindowsAutomatically(true);
        settings.setSupportMultipleWindows(false);
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient());
        setContentView(webView);
        webView.loadUrl(WEB_URL);
    }

    @Override public void onBackPressed() {
        if (showingWeb && webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        // Do not fall back to the old unauthenticated native market dashboard.
        super.onBackPressed();
    }

    @Override protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
