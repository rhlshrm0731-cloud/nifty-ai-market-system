package com.niftyai.market;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;

public class MainActivity extends Activity {
    private static final String APP_URL =
            "https://nifty-ai-market-system-ahuxqxmjgfqynoc5mjj9aa.streamlit.app/";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // Streamlit relies on modern browser behavior (cookies, redirects and
        // WebSockets). Use the user's full browser instead of Android WebView,
        // which can abort the Streamlit connection on some devices/networks.
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(APP_URL));
            intent.addCategory(Intent.CATEGORY_BROWSABLE);
            startActivity(intent);
            finish();
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this,
                    "No browser is installed. Please install Chrome or another browser.",
                    Toast.LENGTH_LONG).show();
            finish();
        }
    }
}
