package io.github.heocr.camera;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Rect;

import androidx.camera.core.ImageProxy;
import androidx.exifinterface.media.ExifInterface;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;

final class CaptureImage {
    private static final int OUTPUT_EDGE = 2000;

    private CaptureImage() {}

    static float[] detectFrame(ImageProxy image) {
        Rect crop = image.getCropRect();
        int rotation = image.getImageInfo().getRotationDegrees();
        boolean sideways = rotation % 180 != 0;
        int uprightWidth = sideways ? crop.height() : crop.width();
        int uprightHeight = sideways ? crop.width() : crop.height();
        float scale = 144f / Math.max(uprightWidth, uprightHeight);
        int width = Math.max(2, Math.round(uprightWidth * scale));
        int height = Math.max(2, Math.round(uprightHeight * scale));
        int[] luma = new int[width * height];
        ImageProxy.PlaneProxy plane = image.getPlanes()[0];
        ByteBuffer buffer = plane.getBuffer();
        int base = buffer.position();
        int rowStride = plane.getRowStride();
        int pixelStride = plane.getPixelStride();
        for (int y = 0; y < height; y++) {
            float v = (y + .5f) / height;
            for (int x = 0; x < width; x++) {
                float u = (x + .5f) / width;
                int row;
                int column;
                switch (rotation) {
                    case 90:  column = (int) (v * crop.width()); row = (int) ((1 - u) * crop.height()); break;
                    case 180: column = (int) ((1 - u) * crop.width()); row = (int) ((1 - v) * crop.height()); break;
                    case 270: column = (int) ((1 - v) * crop.width()); row = (int) (u * crop.height()); break;
                    default:  column = (int) (u * crop.width()); row = (int) (v * crop.height());
                }
                int offset = base + (crop.top + row) * rowStride + (crop.left + column) * pixelStride;
                luma[y * width + x] = buffer.get(offset) & 255;
            }
        }
        return PageFrame.detect(luma, width, height);
    }

    static Bitmap upright(File file, int edge) throws IOException {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(file.getPath(), options);
        int longest = Math.max(options.outWidth, options.outHeight);
        options.inSampleSize = 1;
        while (longest / options.inSampleSize > 2 * edge) options.inSampleSize *= 2;
        options.inJustDecodeBounds = false;
        Bitmap source = BitmapFactory.decodeFile(file.getPath(), options);
        if (source == null) throw new IOException("Camera image could not be decoded");
        ExifInterface exif;
        try {
            exif = new ExifInterface(file);
        } catch (IOException error) {
            source.recycle();
            throw error;
        }
        int degrees = exif.getRotationDegrees();
        if (degrees == 0 && !exif.isFlipped()) return source;

        Matrix transform = new Matrix();
        if (exif.isFlipped()) transform.setScale(-1, 1);
        transform.postRotate(degrees);
        Bitmap rotated = Bitmap.createBitmap(source, 0, 0, source.getWidth(), source.getHeight(), transform, true);
        if (rotated != source) source.recycle();
        return rotated;
    }

    static void saveCrop(File original, float[] normalized, File output) throws IOException {
        Bitmap source = upright(original, OUTPUT_EDGE);
        try {
            float[] corners = normalized.clone();
            for (int i = 0; i < 8; i += 2) {
                corners[i] *= source.getWidth();
                corners[i + 1] *= source.getHeight();
            }
            int width = Math.round(Math.max(distance(corners, 0, 2), distance(corners, 4, 6)));
            int height = Math.round(Math.max(distance(corners, 0, 6), distance(corners, 2, 4)));
            float scale = Math.min(1, (float) OUTPUT_EDGE / Math.max(width, height));
            width = Math.max(1, Math.round(width * scale));
            height = Math.max(1, Math.round(height * scale));
            float[] target = {0, 0, width, 0, width, height, 0, height};
            Matrix transform = new Matrix();
            if (!transform.setPolyToPoly(corners, 0, target, 0, 4)) throw new IOException("Invalid crop");
            Bitmap cropped = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
            try {
                Canvas canvas = new Canvas(cropped);
                canvas.drawColor(Color.WHITE);
                canvas.drawBitmap(source, transform, new Paint(Paint.FILTER_BITMAP_FLAG));
                try (FileOutputStream stream = new FileOutputStream(output)) {
                    if (!cropped.compress(Bitmap.CompressFormat.JPEG, 94, stream)) {
                        throw new IOException("Camera image could not be written");
                    }
                }
            } finally {
                cropped.recycle();
            }
        } finally {
            source.recycle();
        }
    }

    static float distance(float[] points, int start, int finish) {
        return (float) Math.hypot(points[finish] - points[start], points[finish + 1] - points[start + 1]);
    }
}
