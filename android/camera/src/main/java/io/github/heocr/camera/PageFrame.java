package io.github.heocr.camera;

import java.util.Arrays;

/** A clockwise quadrilateral in normalized, upright image coordinates. */
final class PageFrame {
    static final float[] FULL = {0, 0, 1, 0, 1, 1, 0, 1};
    private static final float MIN_AREA = .025f;

    static boolean valid(float[] points) {
        float area = 0;
        for (int i = 0; i < 4; i++) {
            int a = 2 * i;
            int b = (a + 2) % 8;
            int c = (a + 4) % 8;
            float turn = (points[b] - points[a]) * (points[c + 1] - points[b + 1])
                       - (points[b + 1] - points[a + 1]) * (points[c] - points[b]);
            if (!(turn > .002f)) return false;
            area += points[a] * points[b + 1] - points[b] * points[a + 1];
        }
        return area / 2 >= MIN_AREA;
    }

    static float displacement(float[] first, float[] second) {
        float distance = 0;
        for (int i = 0; i < first.length; i++) {
            distance = Math.max(distance, Math.abs(first[i] - second[i]));
        }
        return distance;
    }

    /** Detect a bright sheet with a darker margin. Work on one small luma image. */
    static float[] detect(int[] image, int width, int height) {
        int[] histogram = new int[256];
        for (int pixel : image) histogram[pixel]++;
        int dark = percentile(histogram, image.length / 5);
        int light = percentile(histogram, image.length * 4 / 5);
        if (light < 135 || light - dark < 37) return null;
        int threshold = Math.max(128, (light + dark) / 2);
        int[] queue = new int[image.length];
        float[] best = null;
        int largest = image.length / 9;
        for (int start = 0; start < image.length; start++) {
            if (image[start] < threshold) continue;
            int tail = 1;
            queue[0] = start;
            image[start] = -1;
            int[] corners = new int[4];
            int[] extents = {Integer.MAX_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE, Integer.MIN_VALUE};
            int border = 0;
            for (int head = 0; head < tail; head++) {
                int point = queue[head];
                int x = point % width;
                int y = point / width;
                int sum = x + y;
                int diff = x - y;
                if (sum < extents[0]) { extents[0] = sum; corners[0] = point; }
                if (diff > extents[1]) { extents[1] = diff; corners[1] = point; }
                if (sum > extents[2]) { extents[2] = sum; corners[2] = point; }
                if (-diff > extents[3]) { extents[3] = -diff; corners[3] = point; }
                if (x == 0 || y == 0 || x + 1 == width || y + 1 == height) border++;
                if (x > 0) tail = enqueue(image, queue, tail, point - 1, threshold);
                if (x + 1 < width) tail = enqueue(image, queue, tail, point + 1, threshold);
                if (y > 0) tail = enqueue(image, queue, tail, point - width, threshold);
                if (y + 1 < height) tail = enqueue(image, queue, tail, point + width, threshold);
            }
            if (tail <= largest || border > Math.max(width, height) / 8) continue;
            float[] points = new float[8];
            for (int i = 0; i < 4; i++) {
                points[2 * i] = (corners[i] % width + .5f) / width;
                points[2 * i + 1] = (corners[i] / width + .5f) / height;
            }
            // Reject irregular bright regions with little of the apparent sheet area filled.
            float pixelFraction = (float) tail / image.length;
            float area = 0;
            for (int i = 0; i < 8; i += 2) {
                int j = (i + 2) % 8;
                area += points[i] * points[j + 1] - points[j] * points[i + 1];
            }
            if (pixelFraction < area * .31f || !valid(points)) continue;
            best = points;
            largest = tail;
        }
        return best;
    }

    private static int enqueue(int[] image, int[] queue, int count, int point, int threshold) {
        if (image[point] >= threshold) {
            image[point] = -1;
            queue[count++] = point;
        }
        return count;
    }

    private static int percentile(int[] histogram, int target) {
        for (int i = 0; i < histogram.length; i++) {
            target -= histogram[i];
            if (target < 0) return i;
        }
        return 255;
    }

    static final class Stability {
        private static final long HOLD = 1000;
        private static final long GONE = 400;
        private static final float JITTER = .019f;
        private static final float NEW_POSITION = .095f;
        private float[] anchor;
        private float[] lastCapture;
        private long anchorAt;
        private long lostAt = -1;

        void reset() {
            anchor = null;
            lostAt = -1;
        }

        void captured(float[] frame) {
            lastCapture = frame == null ? null : frame.clone();
            reset();
        }

        float update(float[] frame, long now) {
            if (frame == null) {
                anchor = null;
                if (lostAt < 0) lostAt = now;
                if (now - lostAt >= GONE) lastCapture = null;
                return 0;
            }
            lostAt = -1;
            if (lastCapture != null && displacement(lastCapture, frame) < NEW_POSITION) return 0;
            if (anchor == null || displacement(anchor, frame) > JITTER) {
                anchor = Arrays.copyOf(frame, frame.length);
                anchorAt = now;
            }
            return Math.min(1f, (float) (now - anchorAt) / HOLD);
        }
    }
}
