"""Check the packaged engine's event framing without requesting camera access."""
import json
import struct
import subprocess
import sys

if __name__ == "__main__":
    result = subprocess.run([sys.argv[1]], input=b'{"action":"virtual","enabled":false}\n{"action":"quit"}\n',
                            stdout=subprocess.PIPE, check=True, timeout=45)
    length, = struct.unpack("<I", result.stdout[:4])
    assert length == len(result.stdout) - 4
    assert json.loads(result.stdout[4:]) == {"virtual": False}
