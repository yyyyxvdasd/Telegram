"""Exercise the production download policy with the observed cold and stalled streams."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD = ROOT / "src/main/java/org/telegram/custom/download"


class VideoRouteTest(unittest.TestCase):
    def test_reserved_slot(self):
        route = (DOWNLOAD / "GoujiVideoRoute.java").read_text()
        profile = (DOWNLOAD / "DownloadProfile.java").read_text()
        native = (ROOT / "jni/tgnet/ConnectionsManager.cpp").read_text()
        slot = int(re.search(r"SLOT = (\d+)", route)[1])
        limit = int(re.search(r"MAX_VIDEO_CONNECTIONS = (\d+)", profile)[1])
        self.assertEqual(slot, limit)
        self.assertEqual(slot, int(re.search(r"constexpr uint8_t slot = (\d+)", native)[1]))

    def test_complete_payload_controls_direct_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "TestRoute.java"
            src.write_text(r"""
import org.telegram.custom.download.VideoRoutePolicy;
public class TestRoute {
    public static void main(String[] args) {
        VideoRoutePolicy policy = new VideoRoutePolicy();
        assert !VideoRoutePolicy.useDirect(0, 0, false);
        assert !VideoRoutePolicy.useDirect(policy.limit(10), 0, true);
        assert VideoRoutePolicy.useDirect(policy.limit(10), 0, false);
        assert !VideoRoutePolicy.useDirect(policy.limit(10), 1, false);
        policy.onPayload(200, 0);
        assert policy.limit(220) == 1;
        assert !policy.stalled(8000, 100);
        assert policy.stalled(9100, 100);
        assert !policy.stalled(100000, -1);

        policy = new VideoRoutePolicy();
        policy.onPayload(7000, 128 * 1024);
        assert policy.limit(7000) == 3;
        assert !VideoRoutePolicy.useDirect(policy.limit(7000), 3, false);
        policy.onPayload(7600, 512 * 1024);
        policy.onPayload(7800, 512 * 1024);
        assert VideoRoutePolicy.useDirect(policy.limit(7801), 23, true);
        assert !policy.stalled(11299, 7000);
        assert policy.stalled(11300, 7000);
        assert !policy.stalled(20000, 19900);
        assert policy.limit(20000) == 1;
        policy.onPayload(20100, 128 * 1024);
        assert policy.limit(20100) == 3;
        assert new VideoRoutePolicy().limit(20100) == 1;
    }
}
""")
            subprocess.run(["javac", "-d", folder, str(DOWNLOAD / "VideoRoutePolicy.java"), str(src)], check=True)
            subprocess.run(["java", "-ea", "-cp", folder, "TestRoute"], check=True)


if __name__ == "__main__":
    unittest.main()
