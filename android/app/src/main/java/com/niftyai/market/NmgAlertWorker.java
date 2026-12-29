package com.niftyai.market;

import android.app.Notification;
import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;

import androidx.core.app.NotificationCompat;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

public class NmgAlertWorker extends Worker {
    private static final String FEED_URL =
        "https://raw.githubusercontent.com/rhlshrm0731-cloud/nifty-ai-market-system/main/reports/app-notifications.jsonl";
    private static final String PREFS = "nmg_push_alerts";
    private static final String LAST_ID = "last_seen_alert_id";
    private static final String INITIALIZED_EMPTY = "__NMG_INITIALIZED_EMPTY__";

    public NmgAlertWorker(Context context, WorkerParameters params) {
        super(context, params);
    }

    @Override public Result doWork() {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(FEED_URL).openConnection();
            connection.setConnectTimeout(12000);
            connection.setReadTimeout(12000);
            connection.setRequestProperty("Cache-Control", "no-cache");
            List<JSONObject> alerts = new ArrayList<>();
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(connection.getInputStream(), "UTF-8"))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    try { alerts.add(new JSONObject(line)); }
                    catch (Exception ignored) { }
                }
            }
            SharedPreferences prefs = getApplicationContext()
                    .getSharedPreferences(PREFS, Context.MODE_PRIVATE);
            String lastId = prefs.getString(LAST_ID, "");
            if (alerts.isEmpty()) {
                // Remember an empty first poll so the first future alert is delivered.
                if (lastId.isEmpty()) prefs.edit().putString(LAST_ID, INITIALIZED_EMPTY).apply();
                return Result.success();
            }
            int lastIndex = -1;
            for (int i = 0; i < alerts.size(); i++) {
                if (lastId.equals(alerts.get(i).optString("id"))) lastIndex = i;
            }

            // First install with existing history establishes a baseline; don't flood the phone.
            // If the first poll was empty, all later records are genuinely new and should notify.
            if (lastId.isEmpty()) {
                prefs.edit().putString(LAST_ID, alerts.get(alerts.size() - 1).optString("id")).apply();
                return Result.success();
            }
            boolean initializedEmpty = INITIALIZED_EMPTY.equals(lastId);
            if (!initializedEmpty && lastIndex < 0) {
                prefs.edit().putString(LAST_ID, alerts.get(alerts.size() - 1).optString("id")).apply();
                return Result.success();
            }

            NotificationManager manager = (NotificationManager)
                    getApplicationContext().getSystemService(Context.NOTIFICATION_SERVICE);
            int sent = 0;
            String newestId = lastId;
            int firstNewIndex = initializedEmpty ? 0 : lastIndex + 1;
            for (int i = firstNewIndex; i < alerts.size() && sent < 5; i++) {
                JSONObject alert = alerts.get(i);
                String id = alert.optString("id");
                String message = alert.optString("message", "NMG में नया Market Alert आया है।");
                String category = alert.optString("category", "NMG Market Alert");
                Notification notification = new NotificationCompat.Builder(
                        getApplicationContext(), "nmg_market_alerts")
                        .setSmallIcon(android.R.drawable.ic_dialog_info)
                        .setContentTitle("NMG • " + category)
                        .setContentText(message.replace("\\n", " "))
                        .setStyle(new NotificationCompat.BigTextStyle().bigText(message))
                        .setPriority(NotificationCompat.PRIORITY_HIGH)
                        .setAutoCancel(true)
                        .build();
                if (manager != null) manager.notify(id.hashCode(), notification);
                newestId = id;
                sent++;
            }
            if (sent > 0) prefs.edit().putString(LAST_ID, newestId).apply();
            return Result.success();
        } catch (Exception error) {
            return Result.retry();
        } finally {
            if (connection != null) connection.disconnect();
        }
    }
}
