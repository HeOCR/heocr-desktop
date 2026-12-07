package io.github.heocr.camera;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;

import androidx.core.graphics.PathParser;

/** 24-unit icons from the Android design, drawn with the current control color. */
final class CameraIcon extends Drawable {
    static final String BACK = "M19 12H5m7-7l-7 7 7 7";
    static final String CLOSE = "M6 6l12 12M18 6L6 18";
    static final String TORCH = "M8 3h8v4l-2 3v11h-4V10L8 7zM12 13v3";
    static final String PILE = "M8 8h12v13H8zM4 16V4h12";

    private final Path path;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int size;

    CameraIcon(String shape, int color, int size) {
        this.path = PathParser.createPathFromPathData(shape);
        this.size = size;
        paint.setColor(color);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(2);
    }

    @Override
    public void draw(Canvas canvas) {
        canvas.save();
        canvas.translate(getBounds().left, getBounds().top);
        canvas.scale(getBounds().width() / 24f, getBounds().height() / 24f);
        canvas.drawPath(path, paint);
        canvas.restore();
    }

    @Override public int getIntrinsicWidth() { return size; }
    @Override public int getIntrinsicHeight() { return size; }
    @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    @Override public void setAlpha(int alpha) { paint.setAlpha(alpha); invalidateSelf(); }
    @Override public void setColorFilter(ColorFilter filter) { paint.setColorFilter(filter); invalidateSelf(); }
}
