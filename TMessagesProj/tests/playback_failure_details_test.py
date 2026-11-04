"""Playback failure details distinguish decoding from source errors without leaking URI text.
Fixture assembly is safe; unittest execution compiles Java and is left to the user.
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
def fixture():
    source = (ROOT/'src/main/java/org/telegram/custom/download/PlaybackFailureDetails.java').read_text(encoding='utf-8')
    source = '\n'.join(line for line in source.splitlines() if not line.startswith(('package ', 'import ')))
    source = source.replace('public final class PlaybackFailureDetails', 'final class PlaybackFailureDetails')
    return r'''
class PlaybackException extends Exception {int errorCode;PlaybackException(int c,Throwable t){super("https://private.invalid/?ref=secret",t);errorCode=c;}String getErrorCodeName(){return errorCode==4001?"ERROR_CODE_DECODER_INIT_FAILED":"ERROR_CODE_IO_UNSPECIFIED";}}
class Format {String sampleMimeType="video/hevc",codecs="hvc1.2.4.L153.B0";int width=3840,height=2160,channelCount=-1,sampleRate=-1;float frameRate=60;}
class ExoPlaybackException extends PlaybackException {int type=1,rendererIndex=0,rendererFormatSupport=4;String rendererName="MediaCodecVideoRenderer";Format rendererFormat=new Format();ExoPlaybackException(Throwable t){super(4001,t);}}
class CodecInfo {String name;CodecInfo(String n){name=n;}}
class MediaCodecRenderer {static class DecoderInitializationException extends Exception {String mimeType="video/hevc",diagnosticInfo="android.media.MediaCodec.error_neg_12";boolean secureDecoderRequired;CodecInfo codecInfo=new CodecInfo("c2.vendor.hevc.decoder");DecoderInitializationException fallbackDecoderInitializationException;}}
class MediaCodecDecoderException extends Exception {CodecInfo codecInfo=new CodecInfo("c2.android.avc.decoder");String diagnosticInfo="android.media.MediaCodec.error_1100";}
''' + source + r'''
public class PlaybackFailureRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var init=new MediaCodecRenderer.DecoderInitializationException();
        init.fallbackDecoderInitializationException=new MediaCodecRenderer.DecoderInitializationException();
        init.fallbackDecoderInitializationException.codecInfo=new CodecInfo("c2.android.hevc.decoder");
        var error=new ExoPlaybackException(init);
        String detail=PlaybackFailureDetails.describe(error,new Format(),null);
        check(detail.contains("errorCode=4001")&&detail.contains("ERROR_CODE_DECODER_INIT_FAILED"),"record the player failure code");
        check(detail.contains("video/hevc")&&detail.contains("3840x2160")&&detail.contains("hvc1.2.4.L153.B0"),"retain encoding and resolution for unsupported-video diagnosis");
        check(detail.contains("c2.vendor.hevc.decoder")&&detail.contains("c2.android.hevc.decoder")&&detail.contains("error_neg_12"),"record primary and fallback decoder failures");
        check(!detail.contains("private.invalid")&&!detail.contains("secret"),"never export exception messages containing file refs or URLs");
        var io=new PlaybackException(2000,new java.io.EOFException("C:/private/cache.mp4"));
        detail=PlaybackFailureDetails.describe(io,null,null);
        check(detail.contains("errorCode=2000")&&detail.contains("java.io.EOFException")&&!detail.contains("private"),"source failures remain distinguishable without revealing local paths");
        detail=PlaybackFailureDetails.describe(new MediaCodecDecoderException(),null,null);
        check(detail.contains("c2.android.avc.decoder")&&detail.contains("error_1100"),"runtime codec failure retains diagnostic symbol");
        init.fallbackDecoderInitializationException=init;
        detail=PlaybackFailureDetails.describe(error,null,null);
        check(detail.length()<6000,"cyclic fallback chains are bounded");
        check(PlaybackFailureDetails.describe(null,null,null).contains("unknown"),"missing format and cause must be safe");
        System.out.println("Playback failure diagnostic checks passed");
    }
}
'''
class PlaybackFailureDetailsTest(unittest.TestCase):
    def test_decoding_io_fallback_chains_and_private_message_exclusion(self):
        with tempfile.TemporaryDirectory(prefix='tg-playback-failure-') as directory:
            folder=Path(directory)
            java=folder/'PlaybackFailureRegression.java'
            java.write_text(fixture(),encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'PlaybackFailureRegression'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__': unittest.main()
