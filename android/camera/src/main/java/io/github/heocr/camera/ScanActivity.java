package io.github.heocr.camera;

import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.util.Size;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.camera.core.Camera;
import androidx.camera.core.CameraSelector;
import androidx.camera.core.ImageAnalysis;
import androidx.camera.core.ImageCapture;
import androidx.camera.core.ImageCaptureException;
import androidx.camera.core.Preview;
import androidx.camera.core.UseCaseGroup;
import androidx.camera.core.ViewPort;
import androidx.camera.core.resolutionselector.ResolutionSelector;
import androidx.camera.core.resolutionselector.ResolutionStrategy;
import androidx.camera.lifecycle.ProcessCameraProvider;
import androidx.camera.view.PreviewView;
import androidx.core.content.ContextCompat;
import androidx.core.view.OneShotPreDrawListener;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.google.common.util.concurrent.ListenableFuture;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.concurrent.Executor;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class ScanActivity extends AppCompatActivity {
    private static final String TAG = "HeOCRCamera";
    private static final int NIGHT = 0xff0b0d12;
    private static final int PANEL = 0xff232737;
    private static final int BRAND = 0xff314cbf;
    private static final int AMBER = 0xffffd45c;
    private static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    private static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT;

    private static final class Page {
        final File original;
        final float[] corners;

        Page(File original, float[] corners) {
            this.original = original;
            this.corners = corners;
        }
    }

    private final ArrayList<Page> pages = new ArrayList<>();
    private final PageFrame.Stability stability = new PageFrame.Stability();
    private final ExecutorService images = Executors.newSingleThreadExecutor();
    private Executor main;
    private JSONObject strings;
    private File session;
    private AlertDialog alert;
    private ProcessCameraProvider provider;
    private Camera camera;
    private ImageCapture capture;
    private PreviewView preview;
    private FrameOverlay overlay;
    private TextView status;
    private HoldRing progress;
    private ImageButton torchButton;
    private Button autoButton;
    private Button pile;
    private Button shutter;
    private Button done;
    private Button systemButton;
    private float[] frame;
    private boolean auto = true;
    private boolean torch;
    private boolean busy;
    private boolean unavailable;
    private int review = -1;
    private int replacing = -1;
    private long lastAnalysis;
    private int binding;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        main = ContextCompat.getMainExecutor(this);
        String directory = getIntent().getStringExtra("session");
        try {
            if (directory == null) throw new IOException("Missing capture directory");
            session = new File(directory).getCanonicalFile();
            if (!session.isDirectory() || !session.getName().startsWith("heocr-camera-")
                || !session.getPath().startsWith(getCacheDir().getCanonicalPath() + File.separator)) {
                throw new IOException("Invalid capture directory");
            }
            strings = new JSONObject(getIntent().getStringExtra("strings"));
        } catch (IOException | JSONException error) {
            Log.w(TAG, "Capture session could not start");
            fallback();
            return;
        }
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView())
            .setAppearanceLightStatusBars(false);
        WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView())
            .setAppearanceLightNavigationBars(false);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                goBack();
            }
        });
        if (state != null) {
            auto = state.getBoolean("auto", true);
            torch = state.getBoolean("torch");
            ArrayList<String> originals = state.getStringArrayList("pages");
            if (originals != null) {
                for (int i = 0; i < originals.size(); i++) {
                    pages.add(new Page(new File(session, originals.get(i)), state.getFloatArray("crop" + i)));
                }
            }
            replacing = state.getInt("replacing", -1);
            int previousReview = state.getInt("review", -1);
            if (previousReview >= 0 && previousReview < pages.size()) {
                showReview(previousReview);
                return;
            }
        }
        showCapture();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putBoolean("auto", auto);
        state.putBoolean("torch", torch);
        state.putInt("review", review);
        state.putInt("replacing", replacing);
        ArrayList<String> originals = new ArrayList<>();
        for (int i = 0; i < pages.size(); i++) {
            originals.add(pages.get(i).original.getName());
            state.putFloatArray("crop" + i, pages.get(i).corners);
        }
        state.putStringArrayList("pages", originals);
    }

    @Override
    protected void onDestroy() {
        releaseCamera();
        images.shutdown();
        super.onDestroy();
    }

    private LinearLayout content() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setLayoutDirection(strings.optBoolean("rtl") ? View.LAYOUT_DIRECTION_RTL : View.LAYOUT_DIRECTION_LTR);
        layout.setBackgroundColor(NIGHT);
        ViewCompat.setOnApplyWindowInsetsListener(layout, (view, insets) -> {
            androidx.core.graphics.Insets bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            view.setPadding(bars.left + dp(12), bars.top, bars.right + dp(12), bars.bottom);
            return insets;
        });
        setContentView(layout);
        ViewCompat.requestApplyInsets(layout);
        return layout;
    }

    private void showCapture() {
        review = -1;
        unavailable = false;
        frame = null;
        stability.reset();
        LinearLayout layout = content();
        LinearLayout top = row();
        layout.addView(top, new LinearLayout.LayoutParams(MATCH, WRAP));
        addIcon(top, CameraIcon.CLOSE, t("close"), this::goBack);
        autoButton = addButton(top, "", () -> {
            auto = !auto;
            stability.reset();
            updateControls();
        });
        torchButton = addIcon(top, CameraIcon.TORCH, t("torch_off"), this::toggleTorch);

        FrameLayout cameraView = new FrameLayout(this);
        preview = new PreviewView(this);
        preview.setImplementationMode(PreviewView.ImplementationMode.COMPATIBLE);
        preview.setScaleType(PreviewView.ScaleType.FILL_CENTER);
        overlay = new FrameOverlay(this, false);
        cameraView.addView(preview, new FrameLayout.LayoutParams(MATCH, MATCH));
        cameraView.addView(overlay, new FrameLayout.LayoutParams(MATCH, MATCH));
        layout.addView(cameraView, new LinearLayout.LayoutParams(MATCH, 0, 1));

        LinearLayout guidance = row();
        layout.addView(guidance, new LinearLayout.LayoutParams(MATCH, WRAP));
        progress = new HoldRing();
        progress.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        guidance.addView(progress, new LinearLayout.LayoutParams(dp(22), dp(22)));
        status = caption();
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        guidance.addView(status, new LinearLayout.LayoutParams(WRAP, WRAP));

        LinearLayout bottom = row();
        layout.addView(bottom, new LinearLayout.LayoutParams(MATCH, WRAP));
        pile = addButton(bottom, "", () -> showReview(pages.size() - 1));
        pile.setCompoundDrawablesWithIntrinsicBounds(null, icon(CameraIcon.PILE, 0xffa3b0ff), null, null);
        shutter = button("●", () -> shutter(false));
        shutter.setContentDescription(t("shutter"));
        shutter.setTextSize(36);
        shutter.setTextColor(NIGHT);
        shutter.setPadding(0, 0, 0, dp(4));
        shutter.setBackground(background(Color.WHITE, 100));
        LinearLayout.LayoutParams shutterSize = new LinearLayout.LayoutParams(dp(64), dp(64));
        shutterSize.setMargins(dp(12), dp(6), dp(12), dp(6));
        bottom.addView(shutter, shutterSize);
        done = addButton(bottom, "", this::finishPages);
        systemButton = button(t("system"), this::switchToSystemCamera);
        layout.addView(systemButton, new LinearLayout.LayoutParams(MATCH, WRAP));
        updateControls();
        OneShotPreDrawListener.add(preview, this::bindCamera);
    }

    private void bindCamera() {
        ViewPort viewport = preview.getViewPort();
        if (review >= 0 || isFinishing()) return;
        if (viewport == null) {
            cameraUnavailable();
            return;
        }
        int generation = ++binding;
        int rotation = preview.getDisplay().getRotation();
        ListenableFuture<ProcessCameraProvider> future = ProcessCameraProvider.getInstance(this);
        future.addListener(() -> {
            if (generation != binding || isFinishing()) return;
            try {
                provider = future.get();
                Preview live = new Preview.Builder().setTargetRotation(rotation).build();
                live.setSurfaceProvider(preview.getSurfaceProvider());
                ResolutionSelector sampling = new ResolutionSelector.Builder()
                    .setResolutionStrategy(new ResolutionStrategy(new Size(640, 480),
                        ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER))
                    .build();
                ImageAnalysis analysis = new ImageAnalysis.Builder().setResolutionSelector(sampling)
                    .setTargetRotation(rotation).setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build();
                analysis.setAnalyzer(images, image -> {
                    try {
                        long now = SystemClock.elapsedRealtime();
                        if (now - lastAnalysis < 90) return;
                        lastAnalysis = now;
                        float[] found = CaptureImage.detectFrame(image);
                        main.execute(() -> {
                            if (generation == binding && !isFinishing()) onFrame(found, now);
                        });
                    } finally {
                        image.close();
                    }
                });
                capture = new ImageCapture.Builder().setTargetRotation(rotation)
                    .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY).build();
                UseCaseGroup group = new UseCaseGroup.Builder().setViewPort(viewport)
                    .addUseCase(live).addUseCase(analysis).addUseCase(capture).build();
                camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, group);
                camera.getCameraInfo().getCameraState().observe(this, state -> {
                    if (generation == binding && state.getError() != null
                        && state.getError().getType() == androidx.camera.core.CameraState.ErrorType.CRITICAL) {
                        cameraUnavailable();
                    }
                });
                if (torch && camera.getCameraInfo().hasFlashUnit()) camera.getCameraControl().enableTorch(true);
                updateControls();
                Log.i(TAG, "camera ready");
            } catch (Exception error) {
                Log.w(TAG, "Camera could not be bound", error);
                cameraUnavailable();
            }
        }, main);
    }

    private void releaseCamera() {
        binding++;
        if (provider != null) provider.unbindAll();
        camera = null;
        capture = null;
    }

    private void cameraUnavailable() {
        if (busy) return;
        releaseCamera();
        if (pages.isEmpty()) {
            fallback();
        } else {
            unavailable = true;
            updateControls();
        }
    }

    private void toggleTorch() {
        if (camera == null || !camera.getCameraInfo().hasFlashUnit()) return;
        torch = !torch;
        camera.getCameraControl().enableTorch(torch);
        updateControls();
    }

    private void updateControls() {
        autoButton.setText(t(auto ? "auto_on" : "auto_off"));
        boolean hasTorch = camera != null && camera.getCameraInfo().hasFlashUnit();
        torchButton.setContentDescription(t(torch ? "torch_on" : "torch_off"));
        torchButton.setImageDrawable(icon(CameraIcon.TORCH, hasTorch ? (torch ? AMBER : Color.WHITE) : 0xffa3a7b5));
        torchButton.setEnabled(!busy && hasTorch);
        pile.setText(count(pages.size() == 1 ? "pages_one" : "pages", pages.size()));
        pile.setContentDescription(count("review_pages", pages.size()));
        pile.setEnabled(!busy && !pages.isEmpty());
        done.setText(count("done", pages.size()));
        done.setEnabled(!busy && !pages.isEmpty());
        shutter.setEnabled(!busy && camera != null);
        systemButton.setEnabled(!busy);
        shutter.setAlpha(shutter.isEnabled() ? 1 : .45f);
        if (busy) {
            status.setText(t("saving"));
        } else if (unavailable) {
            status.setText(t("capture_error"));
        } else if (replacing >= 0) {
            status.setText(count("replacing", replacing + 1));
        } else {
            status.setText(t(frame == null ? "looking" : (auto ? "steady" : "manual")));
        }
    }

    private void onFrame(float[] found, long time) {
        if (busy || review >= 0 || unavailable || (alert != null && alert.isShowing())) return;
        frame = found;
        float ready = stability.update(found, time);
        overlay.frame(found);
        progress.update(auto ? ready : 0);
        if (replacing < 0) {
            String message = t(found == null ? "looking" : (auto && ready > 0 ? "steady" : "manual"));
            if (!message.contentEquals(status.getText())) status.setText(message);
        }
        if (auto && ready >= 1) shutter(true);
    }

    private void shutter(boolean automatic) {
        if (busy || capture == null || isFinishing()) return;
        progress.update(0);
        busy = true;
        updateControls();
        float[] detected = frame == null ? null : frame.clone();
        File original;
        try {
            original = File.createTempFile("original-", ".jpg", session);
        } catch (IOException error) {
            captureFailed();
            return;
        }

        capture.takePicture(new ImageCapture.OutputFileOptions.Builder(original).build(), main,
            new ImageCapture.OnImageSavedCallback() {
                @Override
                public void onImageSaved(ImageCapture.OutputFileResults result) {
                    if (isFinishing() || isDestroyed()) return;
                    int index = replacing >= 0 ? replacing : pages.size();
                    Page page = new Page(original, detected == null ? PageFrame.FULL.clone() : detected.clone());
                    if (replacing >= 0) {
                        pages.set(index, page).original.delete();
                    } else {
                        pages.add(page);
                    }
                    stability.captured(detected);
                    Log.i(TAG, "saved page " + (index + 1) + (automatic ? " (auto)" : " (manual)"));
                    Toast.makeText(ScanActivity.this, count("saved", index + 1), Toast.LENGTH_SHORT).show();
                    boolean retaken = replacing >= 0;
                    replacing = -1;
                    busy = false;
                    if (retaken) showReview(index);
                    else updateControls();
                }

                @Override
                public void onError(ImageCaptureException error) {
                    original.delete();
                    if (!isFinishing() && !isDestroyed()) captureFailed();
                }
            });
    }

    private void captureFailed() {
        Log.w(TAG, "Image capture failed");
        busy = false;
        stability.captured(frame);
        updateControls();
        Toast.makeText(this, t("capture_error"), Toast.LENGTH_LONG).show();
    }

    private void showReview(int index) {
        if (busy || index < 0 || index >= pages.size()) return;
        releaseCamera();
        review = index;
        replacing = -1;
        LinearLayout layout = content();
        LinearLayout top = row();
        layout.addView(top, new LinearLayout.LayoutParams(MATCH, WRAP));
        ImageButton back = addIcon(top, CameraIcon.BACK, t("back"), this::goBack);
        if (strings.optBoolean("rtl")) back.setScaleX(-1);
        TextView title = caption();
        title.setTextSize(18);
        title.setText(count("page", index + 1));
        top.addView(title, new LinearLayout.LayoutParams(0, WRAP, 1));
        top.addView(new View(this), new LinearLayout.LayoutParams(dp(54), 1));

        FrameOverlay editor = new FrameOverlay(this, true);
        editor.setContentDescription(t("review_hint"));
        layout.addView(editor, new LinearLayout.LayoutParams(MATCH, 0, 1));

        LinearLayout browse = row();
        layout.addView(browse, new LinearLayout.LayoutParams(MATCH, WRAP));
        addButton(browse, t("previous"), () -> showReview(index - 1)).setEnabled(index > 0);
        TextView hint = caption();
        hint.setText(t("review_hint"));
        browse.addView(hint, new LinearLayout.LayoutParams(0, WRAP, 2));
        addButton(browse, t("next"), () -> showReview(index + 1)).setEnabled(index + 1 < pages.size());

        LinearLayout actions = row();
        layout.addView(actions, new LinearLayout.LayoutParams(MATCH, WRAP));
        addButton(actions, t("retake"), () -> {
            replacing = index;
            showCapture();
        });
        addButton(actions, t("another"), this::showCapture);
        Button read = button(count(pages.size() == 1 ? "finish_one" : "finish", pages.size()), this::finishPages);
        read.setBackground(background(BRAND, 14));
        layout.addView(read, new LinearLayout.LayoutParams(MATCH, WRAP));
        Page selected = pages.get(index);
        images.execute(() -> {
            try {
                Bitmap bitmap = CaptureImage.upright(selected.original, 1100);
                main.execute(() -> {
                    if (editor.isAttachedToWindow() && !isFinishing()) {
                        editor.image(bitmap, selected.corners);
                    } else {
                        bitmap.recycle();
                    }
                });
            } catch (IOException error) {
                main.execute(() -> {
                    if (editor.isAttachedToWindow()) hint.setText(t("capture_error"));
                });
            }
        });
    }

    private void goBack() {
        if (busy) return;
        if (review >= 0) {
            showCapture();
        } else if (replacing >= 0) {
            showReview(replacing);
        } else if (pages.isEmpty()) {
            finish();
        } else {
            alert = new AlertDialog.Builder(this).setMessage(count(pages.size() == 1 ? "leave_one" : "leave", pages.size()))
                .setPositiveButton(t("read"), (dialog, which) -> finishPages())
                .setNegativeButton(t("discard"), (dialog, which) -> finish())
                .setNeutralButton(t("cancel"), null)
                .show();
            alert.setOnDismissListener(dialog -> stability.reset());
        }
    }

    private void finishPages() {
        if (busy || pages.isEmpty()) return;
        busy = true;
        releaseCamera();
        int previousReview = review;
        LinearLayout layout = content();
        layout.setGravity(Gravity.CENTER);
        layout.addView(new ProgressBar(this), new LinearLayout.LayoutParams(WRAP, WRAP));
        TextView message = caption();
        message.setText(t("saving"));
        layout.addView(message, new LinearLayout.LayoutParams(MATCH, WRAP));
        images.execute(() -> {
            try {
                for (int i = 0; i < pages.size(); i++) {
                    Page page = pages.get(i);
                    CaptureImage.saveCrop(page.original, page.corners, new File(session, "page-" + i + ".jpg"));
                }
                main.execute(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    setResult(RESULT_OK, new Intent().putExtra("count", pages.size()));
                    finish();
                });
            } catch (IOException | RuntimeException error) {
                Log.w(TAG, "Could not prepare camera pages", error);
                main.execute(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    busy = false;
                    if (previousReview >= 0) showReview(previousReview);
                    else showCapture();
                    Toast.makeText(this, t("save_error"), Toast.LENGTH_LONG).show();
                });
            }
        });
    }

    private void switchToSystemCamera() {
        if (busy) return;
        if (pages.isEmpty()) {
            fallback();
        } else {
            alert = new AlertDialog.Builder(this).setMessage(t("switch_camera"))
                .setPositiveButton(t("system"), (dialog, which) -> fallback())
                .setNegativeButton(t("cancel"), null)
                .show();
            alert.setOnDismissListener(dialog -> stability.reset());
        }
    }

    private void fallback() {
        setResult(RESULT_FIRST_USER);
        finish();
    }

    private LinearLayout row() {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER);
        return row;
    }

    private TextView caption() {
        TextView label = new TextView(this);
        label.setTextColor(Color.WHITE);
        label.setTextSize(14);
        label.setGravity(Gravity.CENTER);
        label.setPadding(dp(4), dp(6), dp(4), dp(6));
        return label;
    }

    private Button addButton(LinearLayout row, String text, Runnable action) {
        Button button = button(text, action);
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(0, WRAP, 1);
        size.setMargins(dp(3), dp(4), dp(3), dp(4));
        row.addView(button, size);
        return button;
    }

    private Button button(String text, Runnable action) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setText(text);
        button.setTextSize(13);
        button.setTextColor(new android.content.res.ColorStateList(
            new int[][] {new int[] {-android.R.attr.state_enabled}, new int[] {}},
            new int[] {0xffa3a7b5, Color.WHITE}));
        button.setMinimumHeight(dp(48));
        button.setMinHeight(dp(48));
        button.setMinimumWidth(0);
        button.setMinWidth(0);
        button.setPadding(dp(6), dp(4), dp(6), dp(4));
        button.setBackground(background(PANEL, 14));
        button.setOnClickListener(view -> action.run());
        return button;
    }

    private ImageButton addIcon(LinearLayout row, String shape, String label, Runnable action) {
        ImageButton button = new ImageButton(this);
        button.setImageDrawable(icon(shape, Color.WHITE));
        button.setContentDescription(label);
        button.setBackground(background(PANEL, 14));
        button.setOnClickListener(view -> action.run());
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(dp(48), dp(48));
        size.setMargins(dp(3), dp(4), dp(3), dp(4));
        row.addView(button, size);
        return button;
    }

    private CameraIcon icon(String shape, int color) {
        return new CameraIcon(shape, color, dp(24));
    }

    private final class HoldRing extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private float fill;

        HoldRing() {
            super(ScanActivity.this);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(dp(2));
            paint.setStrokeCap(Paint.Cap.ROUND);
        }

        void update(float fraction) {
            fill = fraction;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            if (fill == 0) return;
            float inset = dp(3);
            paint.setColor(0xff46506d);
            canvas.drawOval(inset, inset, getWidth() - inset, getHeight() - inset, paint);
            paint.setColor(0xff8fa3ff);
            canvas.drawArc(inset, inset, getWidth() - inset, getHeight() - inset, -90, 360 * fill, false, paint);
        }
    }

    private GradientDrawable background(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radius));
        return shape;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private String t(String key) {
        return strings.optString(key);
    }

    private String count(String key, int number) {
        return t(key).replace("{n}", String.valueOf(number));
    }
}
