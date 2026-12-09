package io.github.heocr.camera;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.View;

final class FrameOverlay extends View {
    private static final int FOUND = Color.rgb(143, 163, 255);
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final RectF bounds = new RectF();
    private final Path outline = new Path();
    private final Path shade = new Path();
    private final Matrix projection = new Matrix();
    private final Matrix unproject = new Matrix();
    private final float[] handles = new float[8];
    private final float[] dragPoint = new float[2];
    private final boolean review;
    private Bitmap bitmap;
    private float[] corners;
    private int activeCorner = -1;
    private boolean changed;

    FrameOverlay(Context context, boolean review) {
        super(context);
        this.review = review;
    }

    void frame(float[] points) {
        corners = points;
        invalidate();
    }

    void image(Bitmap photo, float[] crop) {
        bitmap = photo;
        frame(crop);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (review) {
            if (bitmap == null) return;
            if (activeCorner < 0 && !setProjection()) return;
            System.arraycopy(corners, 0, handles, 0, handles.length);
            toPixels(handles);
            projection.mapPoints(handles);
            paint.setColor(Color.WHITE);
            paint.setStyle(Paint.Style.FILL);
            canvas.drawBitmap(bitmap, projection, paint);
        } else {
            bounds.set(0, 0, getWidth(), getHeight());
        }

        if (corners == null) {
            drawGuide(canvas);
            return;
        }

        outline.rewind();
        outline.moveTo(x(0), y(0));
        for (int i = 2; i < 8; i += 2) outline.lineTo(x(i), y(i));
        outline.close();
        paint.setStrokeWidth(dp(3));
        paint.setStyle(Paint.Style.FILL);
        if (review) {
            shade.rewind();
            shade.setFillType(Path.FillType.EVEN_ODD);
            shade.addRect(0, 0, getWidth(), getHeight(), Path.Direction.CW);
            shade.addPath(outline);
            paint.setColor(0x77000000);
            canvas.drawPath(shade, paint);
        } else {
            paint.setColor(0x248fa3ff);
            canvas.drawPath(outline, paint);
        }
        paint.setColor(FOUND);
        paint.setStyle(Paint.Style.STROKE);
        canvas.drawPath(outline, paint);
        paint.setStyle(Paint.Style.FILL);
        for (int i = 0; i < 8; i += 2) {
            canvas.drawCircle(x(i), y(i), dp(review ? 9 : 7), paint);
        }
    }

    private boolean setProjection() {
        float[] source = corners.clone();
        toPixels(source);
        float width = Math.max(CaptureImage.distance(source, 0, 2), CaptureImage.distance(source, 4, 6));
        float height = Math.max(CaptureImage.distance(source, 0, 6), CaptureImage.distance(source, 2, 4));
        float margin = dp(32);
        float scale = Math.min((getWidth() - 2 * margin) / width, (getHeight() - 2 * margin) / height);
        if (scale <= 0) return false;
        width *= scale;
        height *= scale;
        bounds.set((getWidth() - width) / 2, (getHeight() - height) / 2,
                   (getWidth() + width) / 2, (getHeight() + height) / 2);
        float[] target = {bounds.left, bounds.top, bounds.right, bounds.top,
                          bounds.right, bounds.bottom, bounds.left, bounds.bottom};
        return projection.setPolyToPoly(source, 0, target, 0, 4) && projection.invert(unproject);
    }

    private void toPixels(float[] points) {
        for (int i = 0; i < points.length; i += 2) {
            points[i] *= bitmap.getWidth();
            points[i + 1] *= bitmap.getHeight();
        }
    }

    private void drawGuide(Canvas canvas) {
        float inset = Math.min(bounds.width(), bounds.height()) * .09f;
        float arm = dp(24);
        paint.setColor(Color.WHITE);
        paint.setStrokeWidth(dp(3));
        paint.setStrokeCap(Paint.Cap.ROUND);
        for (int horizontal : new int[] { -1, 1 }) {
            for (int vertical : new int[] { -1, 1 }) {
                float x = horizontal > 0 ? inset : bounds.right - inset;
                float y = vertical > 0 ? inset : bounds.bottom - inset;
                canvas.drawLine(x, y, x + horizontal * arm, y, paint);
                canvas.drawLine(x, y, x, y + vertical * arm, paint);
            }
        }
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (!review || corners == null || bounds.isEmpty()) return false;
        float x = event.getX();
        float y = event.getY();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                float nearest = dp(32);
                for (int i = 0; i < 8; i += 2) {
                    float distance = (float) Math.hypot(x(i) - x, y(i) - y);
                    if (distance < nearest) {
                        nearest = distance;
                        activeCorner = i;
                    }
                }
                changed = false;
                return activeCorner >= 0;
            case MotionEvent.ACTION_MOVE:
                if (activeCorner < 0) return false;
                float[] proposed = corners.clone();
                dragPoint[0] = x;
                dragPoint[1] = y;
                unproject.mapPoints(dragPoint);
                proposed[activeCorner] = clamp(dragPoint[0] / bitmap.getWidth());
                proposed[activeCorner + 1] = clamp(dragPoint[1] / bitmap.getHeight());
                if (PageFrame.valid(proposed)) {
                    System.arraycopy(proposed, 0, corners, 0, 8);
                    changed = true;
                    invalidate();
                }
                return true;
            case MotionEvent.ACTION_UP:
                if (activeCorner < 0) return false;
                activeCorner = -1;
                invalidate();
                if (changed) android.util.Log.i("HeOCRCamera", "crop adjusted");
                performClick();
                return true;
            case MotionEvent.ACTION_CANCEL:
                activeCorner = -1;
                invalidate();
                return true;
            default:
                return false;
        }
    }

    @Override
    public boolean performClick() {
        super.performClick();
        return true;
    }

    private float x(int i) {
        return review ? handles[i] : bounds.left + corners[i] * bounds.width();
    }

    private float y(int i) {
        return review ? handles[i + 1] : bounds.top + corners[i + 1] * bounds.height();
    }

    private float dp(int value) {
        return value * getResources().getDisplayMetrics().density;
    }

    private static float clamp(float value) {
        return Math.max(0, Math.min(1, value));
    }
}
