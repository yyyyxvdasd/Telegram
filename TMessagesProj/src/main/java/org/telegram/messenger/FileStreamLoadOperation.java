/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.net.Uri;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.upstream.BaseDataSource;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.TransferListener;
import com.google.android.exoplayer2.util.Log;

import org.telegram.tgnet.TLRPC;

import java.io.EOFException;
import java.io.File;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.io.RandomAccessFile;
import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;

public class FileStreamLoadOperation extends BaseDataSource implements FileLoadOperationStream {

    public static final ConcurrentHashMap<Long, FileStreamLoadOperation> allStreams = new ConcurrentHashMap<>();

    private FileLoadOperation loadOperation;

    private Uri uri;
    private long bytesRemaining;
    private volatile boolean opened;
    private long currentOffset;
    private volatile int openGeneration;
    private volatile CountDownLatch countDownLatch;
    private RandomAccessFile file;
    private TLRPC.Document document;
    private Object parentObject;
    private int currentAccount;
    File currentFile;

    private static final ConcurrentHashMap<Long, Integer> priorityMap = new ConcurrentHashMap<>();

    public FileStreamLoadOperation() {
        super(/* isNetwork= */ false);
    }

    @Deprecated
    public FileStreamLoadOperation(@Nullable TransferListener listener) {
        this();
        if (listener != null) {
            addTransferListener(listener);
        }
    }

    public static int getStreamPrioriy(TLRPC.Document document) {
        if (document == null) {
            return FileLoader.PRIORITY_HIGH;
        }
        Integer integer = priorityMap.get(document.id);
        if (integer == null) {
            return FileLoader.PRIORITY_HIGH;
        }
        return integer;
    }

    @Override
    public long open(DataSpec dataSpec) throws IOException {
        openGeneration++;
        uri = dataSpec.uri;
        transferInitializing(dataSpec);
        currentAccount = Utilities.parseInt(uri.getQueryParameter("account"));
        parentObject = FileLoader.getInstance(currentAccount).getParentObject(Utilities.parseInt(uri.getQueryParameter("rid")));
        document = new TLRPC.TL_document();
        document.access_hash = Utilities.parseLong(uri.getQueryParameter("hash"));
        document.id = Utilities.parseLong(uri.getQueryParameter("id"));
        document.size = Utilities.parseLong(uri.getQueryParameter("size"));
        document.dc_id = Utilities.parseInt(uri.getQueryParameter("dc"));
        document.mime_type = uri.getQueryParameter("mime");
        document.file_reference = Utilities.hexToBytes(uri.getQueryParameter("reference"));
        // A seek/retry can reopen the same URI after its reference was refreshed.
        if (parentObject instanceof MessageObject) {
            TLRPC.Document currentDocument = ((MessageObject) parentObject).getDocument();
            if (currentDocument != null && currentDocument.id == document.id && currentDocument.file_reference != null) {
                document.file_reference = currentDocument.file_reference;
            }
        }
        TLRPC.TL_documentAttributeFilename filename = new TLRPC.TL_documentAttributeFilename();
        filename.file_name = uri.getQueryParameter("name");
        document.attributes.add(filename);
        if (document.mime_type.startsWith("video")) {
            document.attributes.add(new TLRPC.TL_documentAttributeVideo());
        } else if (document.mime_type.startsWith("audio")) {
            document.attributes.add(new TLRPC.TL_documentAttributeAudio());
        }
        if (dataSpec.customData instanceof Long) {
            FileLoader.onVideoPlaybackStreamOpen(currentAccount, uri.getAuthority(), (Long) dataSpec.customData, dataSpec.position);
        }
        allStreams.put(document.id, this);
        loadOperation = FileLoader.getInstance(currentAccount).loadStreamFile(this, document, null, parentObject, currentOffset = dataSpec.position, false, getCurrentPriority());
        throwIfReadInterrupted();
        bytesRemaining = dataSpec.length == C.LENGTH_UNSET ? document.size - dataSpec.position : dataSpec.length;
        if (bytesRemaining < 0) {
            throw new EOFException();
        }
        opened = true;
        transferStarted(dataSpec);
        if (loadOperation != null) {
            currentFile = loadOperation.getCurrentFile();
            throwIfReadInterrupted();
            if (currentFile != null) {
                try {
                    file = new RandomAccessFile(currentFile, "r");
                    file.seek(currentOffset);
                    if (loadOperation.isFinished()) {
                        bytesRemaining = currentFile.length() - currentOffset;
                    }
                } catch (Throwable e) {
                }
            }
        }
//        FileLog.e("FileStreamLoadOperation " + document.id + " open operation=" + loadOperation + " currentFile=" + currentFile + " file=" + file + " bytesRemaining=" + bytesRemaining + " me=" + this);
        return bytesRemaining;
    }

    public int getOpenGeneration() {
        return openGeneration;
    }

    private int getCurrentPriority() {
        Integer priority = priorityMap.getOrDefault(document.id, null);
        if (priority != null) {
            return priority;
        }
        return FileLoader.PRIORITY_HIGH;
    }

    private static void throwIfReadInterrupted() throws InterruptedIOException {
        if (Thread.currentThread().isInterrupted()) {
            throw new InterruptedIOException("STREAM_READ_CANCELLED");
        }
    }

    private void throwIfDownloadFailed() throws IOException {
        if (loadOperation == null) {
            throw new IOException("STREAM_DOWNLOAD_UNAVAILABLE document=" + document.id);
        }
        String failure = loadOperation.getStreamFailure();
        if (failure != null) {
            throw new IOException(failure + " document=" + document.id + " offset=" + currentOffset);
        }
    }

    @Override
    public int read(byte[] buffer, int offset, int readLength) throws IOException {
        throwIfReadInterrupted();
        if (readLength == 0) {
//            FileLog.e("FileStreamLoadOperation " + document.id + " read 0 return");
            return 0;
        } else if (bytesRemaining == 0) {
//            FileLog.e("FileStreamLoadOperation " + document.id + " read RESULT_END_OF_INPUT");
            return C.RESULT_END_OF_INPUT;
        } else {
            final FileLoadOperation.PlaybackReadDemand readDemand = new FileLoadOperation.PlaybackReadDemand(this, loadOperation);
            int availableLength = 0;
            int bytesRead;
            try {
                if (bytesRemaining < readLength) {
                    readLength = (int) bytesRemaining;
                }
                while (opened && (availableLength == 0 || file == null)) {
                    if (!readDemand.isCurrent()) return 0;
                    if (loadOperation == null) {
                        throwIfDownloadFailed();
                    }
                    final CountDownLatch waitForData = new CountDownLatch(1);
                    countDownLatch = waitForData;
                    try {
                        availableLength = (int) loadOperation.getDownloadedLengthFromOffset(currentOffset, readLength, readDemand)[0];
                        throwIfReadInterrupted();
                        if (availableLength == 0) {
                            throwIfDownloadFailed();
                            FileLoadOperation loadOperation = FileLoader.getInstance(currentAccount).loadStreamFile(this, document, null, parentObject, currentOffset, false, getCurrentPriority(), this.loadOperation, readDemand);
                            throwIfReadInterrupted();
                            if (!readDemand.isCurrent()) return 0;
                            throwIfDownloadFailed();
                            if (this.loadOperation != loadOperation) {
    //                            FileLog.e("FileStreamLoadOperation " + document.id + " read: changed operation!");
                                this.loadOperation.removeStreamListener(this);
                                this.loadOperation = loadOperation;
                            }
                            throwIfDownloadFailed();
    //                        FileLog.e("FileStreamLoadOperation " + document.id + " read sleeping.... Zzz");
                            waitForData.await();
                        }
    //                    FileLog.e("FileStreamLoadOperation " + document.id + " read availableLength=" + availableLength);
                        File currentFileFast = loadOperation.getCurrentFileFast();
                        if (file == null || !Objects.equals(currentFile, currentFileFast)) {
                            if (BuildVars.LOGS_ENABLED) {
                                FileLog.d("check stream file " + currentFileFast);
                            }
                            if (file != null) {
                                try {
                                    file.close();
                                } catch (Exception ignore) {

                                }
                            }
    //                        FileLog.e("FileStreamLoadOperation " + document.id + " read update file from " + currentFile + " to " + currentFileFast + " me=" + this);
                            currentFile = currentFileFast;
                            if (currentFile != null) {
                                try {
                                    file = new RandomAccessFile(currentFile, "r");
                                    file.seek(currentOffset);
                                    if (loadOperation.isFinished()) {
                                        bytesRemaining = currentFile.length() - currentOffset;
                                    }
                                } catch (Throwable e) {

                                }
                            }
                        } else {
    //                        FileLog.e("FileStreamLoadOperation " + document.id + " read have exact same file");
                        }
                    } finally {
                        if (countDownLatch == waitForData) countDownLatch = null;
                    }
                }
                if (!opened) {
//                    FileLog.e("FileStreamLoadOperation " + document.id + " read return, not opened");
                    return 0;
                }
                throwIfReadInterrupted();
                bytesRead = file.read(buffer, offset, availableLength);
                if (bytesRead > 0) {
                    currentOffset += bytesRead;
                    bytesRemaining -= bytesRead;
                    bytesTransferred(bytesRead);
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                InterruptedIOException failure = new InterruptedIOException("STREAM_READ_CANCELLED");
                failure.initCause(e);
                throw failure;
            } catch (Exception e) {
                throw new IOException(e);
            }
            return bytesRead;
        }
    }

    @Override
    public Uri getUri() {
        return uri;
    }

    @Override
    public void close() {
        // Reject stage-queue demands from this open even if another seek is queued.
        openGeneration++;
//        FileLog.e("FileStreamLoadOperation " + document.id + " close me=" + this);
        if (loadOperation != null) {
            loadOperation.removeStreamListener(this);
        }
        if (file != null) {
            try {
                file.close();
            } catch (Exception e) {
                FileLog.e(e);
            }
            file = null;
        }
        uri = null;
        allStreams.remove(document.id);
        if (opened) {
            opened = false;
            transferEnded();
        }
        CountDownLatch waiting = countDownLatch;
        if (waiting != null) waiting.countDown();
    }

    @Override
    public void newDataAvailable() {
//        FileLog.e("FileStreamLoadOperation " + document.id + " newDataAvailable me=" + this);
        CountDownLatch waiting = countDownLatch;
        if (waiting != null) waiting.countDown();
    }

    public static void setPriorityForDocument(TLRPC.Document document, int priority) {
        if (document != null) {
            priorityMap.put(document.id, priority);
        }
    }

    @Nullable
    public static Uri prepareUri(int currentAccount, TLRPC.Document document, Object parent) {
        String attachFileName = FileLoader.getAttachFileName(document);
        File file = FileLoader.getInstance(currentAccount).getPathToAttach(document);

        if (file != null && file.exists()) {
            return Uri.fromFile(file);
        }
        try {
            String params = "?account=" + currentAccount +
                    "&id=" + document.id +
                    "&hash=" + document.access_hash +
                    "&dc=" + document.dc_id +
                    "&size=" + document.size +
                    "&mime=" + URLEncoder.encode(document.mime_type, "UTF-8") +
                    "&rid=" + FileLoader.getInstance(currentAccount).getFileReference(parent) +
                    "&name=" + URLEncoder.encode(FileLoader.getDocumentFileName(document), "UTF-8") +
                    "&reference=" + Utilities.bytesToHex(document.file_reference != null ? document.file_reference : new byte[0]);
            return Uri.parse("tg://" + attachFileName + params);
        } catch (UnsupportedEncodingException e) {
            FileLog.e(e);
        }
        return null;
    }
}
