"""Check the exact bytes going into the archives. Never log decoded contents."""
from base64 import b64encode
import json
import re
import subprocess
from urllib.parse import unquote


def check_paths(name, data):
    if re.search(rb"/(?:Users|home)/", data, re.I):
        raise ValueError(f"Personal home path in {name} (value redacted)")


DRAWER = "06_dashboard_drawer_wechat.png"
POINT_URL = "http://127.0.0.1:8728/m/point/saig-26-S02"
READER = """
import CoreImage
import Foundation
guard let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                              options: [CIDetectorAccuracy: CIDetectorAccuracyHigh]) else { exit(2) }
while let line = readLine() {
    autoreleasepool {
        guard let data = Data(base64Encoded: line), let image = CIImage(data: data) else { exit(3) }
        var messages: [String] = []
        for code in detector.features(in: image) {
            guard let value = (code as? CIQRCodeFeature)?.messageString else { exit(4) }
            messages.append(value)
        }
        let result = try! JSONEncoder().encode(messages)
        print(String(decoding: result, as: UTF8.self))
    }
}
"""


def check_qr(images):
    """Fail closed on decoder failure, undecodable features or a missing known code."""
    data = b"".join(b64encode(image) + b"\n" for image in images.values())
    result = subprocess.run(["swift", "-e", READER], input=data, stdout=subprocess.PIPE,
                            check=True, timeout=90)
    counts = {}
    for name, line in zip(images, result.stdout.splitlines(), strict=True):
        messages = json.loads(line)
        for value in messages:
            # Published point codes are direct links. Reject all parameters,
            # including encoded names, mixed case and fragment parameters.
            decoded = unquote(value)
            if re.search(r"[?#]|(?:^|[&;\s])(?:t|token|key)\s*=", decoded, re.I):
                raise ValueError(f"Parameterized QR in {name} (value redacted)")
        if name == DRAWER and messages != [POINT_URL]:
            raise ValueError(f"Expected one clean S02 point QR in {name}")
        counts[name] = len(messages)
    return counts
