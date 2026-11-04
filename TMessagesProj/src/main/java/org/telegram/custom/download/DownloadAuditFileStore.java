package org.telegram.custom.download;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;

/** Private rolling records. The recorder serializes all calls on its own I/O queue. */
public final class DownloadAuditFileStore {
    private final File directory;
    private final int maxBytes, fileCount;

    public static final class Summary {
        public final long bytes;
        public final int anomalies;
        public final String recent;
        Summary(long bytes, int anomalies, String recent) {
            this.bytes = bytes; this.anomalies = anomalies; this.recent = recent;
        }
    }

    public DownloadAuditFileStore(File directory, int maxBytes, int fileCount) {
        if (maxBytes < 64 || fileCount < 1) throw new IllegalArgumentException("Invalid retention limits");
        this.directory = directory; this.maxBytes = maxBytes; this.fileCount = fileCount;
    }

    private File part(int index) { return new File(directory, "audit-" + index + ".log"); }

    public void append(String line) throws IOException {
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Cannot create audit directory");
        byte[] data = (line.replace("\r", "\\r").replace("\n", "\\n") + "\n").getBytes(StandardCharsets.UTF_8);
        if (data.length > maxBytes) {
            byte[] tail = "… [truncated]\n".getBytes(StandardCharsets.UTF_8);
            int end = maxBytes - tail.length;
            while (end > 0 && (data[end] & 0xc0) == 0x80) end--;
            byte[] limited = new byte[end + tail.length];
            System.arraycopy(data, 0, limited, 0, end);
            System.arraycopy(tail, 0, limited, end, tail.length);
            data = limited;
        }
        if (part(0).length() + data.length > maxBytes) {
            File oldest = part(fileCount - 1);
            if (oldest.exists() && !oldest.delete()) throw new IOException("Cannot rotate audit records");
            for (int index = fileCount - 2; index >= 0; index--) {
                File source = part(index);
                if (source.exists() && !source.renameTo(part(index + 1))) throw new IOException("Cannot rotate audit records");
            }
        }
        try (FileOutputStream out = new FileOutputStream(part(0), true)) { out.write(data); }
    }

    public Summary summary() throws IOException {
        long bytes = 0;
        int anomalies = 0;
        ArrayDeque<String> recent = new ArrayDeque<>();
        for (int index = fileCount - 1; index >= 0; index--) {
            File file = part(index);
            if (!file.isFile()) continue;
            bytes += file.length();
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(new FileInputStream(file), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    if (!line.contains(" W TgDownloadAudit anomaly code=")) continue;
                    anomalies++;
                    if (recent.size() == 5) recent.removeFirst();
                    recent.addLast(line.length() > 320 ? line.substring(0, 320) + "…" : line);
                }
            }
        }
        StringBuilder preview = new StringBuilder();
        for (String line : recent) { if (preview.length() > 0) preview.append("\n\n"); preview.append(line); }
        return new Summary(bytes, anomalies, preview.toString());
    }

    /** A separate immutable snapshot: later writes, rotation and clear cannot change this file. */
    public void export(File destination, String header) throws IOException {
        File parent = destination.getParentFile();
        if (parent != null && !parent.isDirectory() && !parent.mkdirs()) throw new IOException("Cannot create export directory");
        if (!destination.createNewFile()) throw new IOException("Export already exists");
        boolean complete = false;
        try (FileOutputStream out = new FileOutputStream(destination)) {
            if (!header.isEmpty()) out.write((header + "\n\n").getBytes(StandardCharsets.UTF_8));
            byte[] buffer = new byte[16384];
            for (int index = fileCount - 1; index >= 0; index--) {
                File file = part(index);
                if (!file.isFile()) continue;
                try (FileInputStream in = new FileInputStream(file)) {
                    int count;
                    while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
                }
            }
            out.flush();
            complete = true;
        } finally { if (!complete) destination.delete(); }
    }

    public void clear() throws IOException {
        for (int index = 0; index < fileCount; index++) {
            File file = part(index);
            if (file.exists() && !file.delete()) throw new IOException("Cannot clear audit records");
        }
    }
}
