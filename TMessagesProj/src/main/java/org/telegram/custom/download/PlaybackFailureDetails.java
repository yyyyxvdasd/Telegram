package org.telegram.custom.download;

import com.google.android.exoplayer2.ExoPlaybackException;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.PlaybackException;
import com.google.android.exoplayer2.mediacodec.MediaCodecDecoderException;
import com.google.android.exoplayer2.mediacodec.MediaCodecRenderer;

/** Bounded playback diagnostics; never includes exception messages, media URLs or file references. */
public final class PlaybackFailureDetails {
    private PlaybackFailureDetails() {}

    public static String describe(Throwable error, Format video, Format audio) {
        StringBuilder detail = new StringBuilder();
        if (error instanceof PlaybackException) {
            PlaybackException playback = (PlaybackException) error;
            detail.append("errorCode=").append(playback.errorCode)
                    .append(" errorName=").append(symbol(playback.getErrorCodeName()));
        } else {
            detail.append("errorCode=unknown");
        }
        if (error instanceof ExoPlaybackException) {
            ExoPlaybackException exo = (ExoPlaybackException) error;
            detail.append(" type=").append(exo.type)
                    .append(" renderer=").append(symbol(exo.rendererName))
                    .append(" rendererIndex=").append(exo.rendererIndex)
                    .append(" formatSupport=").append(exo.rendererFormatSupport);
            appendFormat(detail, "rendererFormat", exo.rendererFormat);
        }
        appendFormat(detail, "video", video);
        appendFormat(detail, "audio", audio);
        Throwable cause = error;
        for (int i = 0; cause != null && i < 6; i++) {
            detail.append(" cause").append(i).append('=').append(symbol(cause.getClass().getName()));
            StackTraceElement[] stack = cause.getStackTrace();
            if (stack.length > 0) {
                detail.append(" at=").append(symbol(stack[0].getClassName())).append('.')
                        .append(symbol(stack[0].getMethodName())).append(':').append(stack[0].getLineNumber());
            }
            if (cause instanceof MediaCodecRenderer.DecoderInitializationException) {
                MediaCodecRenderer.DecoderInitializationException init =
                        (MediaCodecRenderer.DecoderInitializationException) cause;
                for (int attempt = 0; init != null && attempt < 4; attempt++) {
                    detail.append(" decoderAttempt").append(attempt).append('=')
                            .append(symbol(init.codecInfo == null ? null : init.codecInfo.name))
                            .append(" mime=").append(symbol(init.mimeType))
                            .append(" secure=").append(init.secureDecoderRequired)
                            .append(" diagnostic=").append(symbol(init.diagnosticInfo));
                    init = init.fallbackDecoderInitializationException;
                }
            } else if (cause instanceof MediaCodecDecoderException) {
                MediaCodecDecoderException codec = (MediaCodecDecoderException) cause;
                detail.append(" decoder=").append(symbol(codec.codecInfo == null ? null : codec.codecInfo.name))
                        .append(" diagnostic=").append(symbol(codec.diagnosticInfo));
            }
            Throwable next = cause.getCause();
            if (next == cause) break;
            cause = next;
        }
        return detail.toString();
    }

    private static void appendFormat(StringBuilder detail, String label, Format format) {
        if (format == null) return;
        detail.append(' ').append(label).append("={mime=").append(symbol(format.sampleMimeType))
                .append(" codecs=").append(symbol(format.codecs))
                .append(" size=").append(format.width).append('x').append(format.height)
                .append(" fps=").append(format.frameRate)
                .append(" channels=").append(format.channelCount)
                .append(" sampleRate=").append(format.sampleRate).append('}');
    }

    private static String symbol(String value) {
        return value != null && value.length() <= 128 && value.matches("[A-Za-z0-9_.$/,+-]+")
                ? value : "unknown";
    }
}
