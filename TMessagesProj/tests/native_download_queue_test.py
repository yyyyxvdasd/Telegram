"""Check tgnet's actual socket selection predicates without building the app."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest


TGNET = Path(__file__).resolve().parents[1] / "jni/tgnet"


def fixture():
    source = (TGNET / "ConnectionsManager.cpp").read_text()
    queue = source.split("void ConnectionsManager::processRequestQueue(", 1)[1]
    session = source.split("if (typeInfo == typeid(TL_new_session_created))", 1)[1]
    force = queue[queue.index("bool forceThisRequest ="):queue.index("if (typeInfo == typeid(TL_get_future_salts))")]
    session_guard = session[session.index("if (connection->getConnectionType() == ConnectionTypeDownload"):
                            session.index("Datacenter *requestDatacenter =")]
    pending = queue.split("Connection *connection = requestDatacenter->getConnectionByType(")[2]
    wait = re.search(r"if \((.*?)\) \{\s+iter\+\+;", pending, re.S).group(1)
    return r"""
using uint32_t = unsigned int;
using uint8_t = unsigned char;
enum { ConnectionTypeGeneric = 1, ConnectionTypeDownload = 2, ConnectionTypeUpload = 4 };
struct Connection {
    unsigned num, token;
    constexpr unsigned getConnectionToken() const { return token; }
    constexpr unsigned getConnectionNum() const { return num; }
    constexpr unsigned getConnectionType() const { return ConnectionTypeDownload; }
    constexpr unsigned getDatacenterId() const { return 1; }
};
struct Request { unsigned connectionType, connectionToken, minStartTime; };
constexpr bool ready(const Request *request, const Connection *connection) {
    return !(%WAIT%);
}
constexpr bool sameSession(const Request *request, const Connection *connection) {
    do {
        %SESSION%
        return true;
    } while (false);
    return false;
}
constexpr bool force(const Request *request, const Connection *connection,
                     const Connection *connectedDownload, unsigned dc = 1) {
    const auto *requestDatacenter = connection;
    unsigned currentTime = 10, connectionTypes = ConnectionTypeDownload;
    unsigned requestConnectionType = request->connectionType & 0xffff;
    %FORCE%
    return forceThisRequest;
}
constexpr bool checkPool() {
    // Eight normal slots plus the playback-only socket.
    for (unsigned i = 0; i < 9; ++i) {
        Connection cold{i, 0}, active{i, 20}, replacement{i, 21};
        Request req{(i << 16) | ConnectionTypeDownload, 20, 0};
        if (ready(&req, &cold) || !ready(&req, &active)) return false;
        if (force(&req, &active, &active)) return false;
        if (!force(&req, &replacement, &replacement)) return false;
        if (force(&req, &replacement, &replacement, 2)) return false;
        if (!force(&req, &active, nullptr)) return false; // explicit DC-wide retry
        for (unsigned j = 0; j < 9; ++j) {
            Connection sibling{j, 22};
            if (sameSession(&req, &sibling) != (i == j)) return false;
            if (i != j && force(&req, &replacement, &sibling)) return false;
        }
        req.minStartTime = 11;
        if (force(&req, &replacement, &replacement)) return false;
    }
    return true;
}
static_assert(checkPool(), "A download socket must not reset or resend sibling requests");
""".replace("%WAIT%", wait).replace("%SESSION%", session_guard).replace("%FORCE%", force)


class DownloadQueueTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("clang++"), "requires clang++ for static assertions")
    def test_download_socket_isolation(self):
        result = subprocess.run(["clang++", "-std=c++17", "-fsyntax-only", "-x", "c++", "-"],
                                input=fixture(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
