#!/usr/bin/env python3
# pair_rnode.py - Run on the Raspberry Pi with the RNode and the C6 both on USB
#
# Usage: python3 pair_rnode.py                        (finds both ports itself)
#        python3 pair_rnode.py RNODE_PORT C6_PORT     (manual override)

import sys
import time

import serial
from serial.tools import list_ports

ESPRESSIF_VID = 0x303A  # USB vendor ID of the C6's native USB port


def is_rnode(port):
    """Send the KISS detect command; only an RNode answers it."""
    try:
        with serial.Serial(port, 115200, timeout=0.1, exclusive=True) as s:
            time.sleep(2)  # some boards reset when the port is opened
            s.reset_input_buffer()
            s.write(bytes([0xC0, 0x08, 0x73, 0xC0]))
            reply = bytearray()
            deadline = time.time() + 2
            while time.time() < deadline:
                reply.extend(s.read(64))
                if bytes([0xC0, 0x08, 0x46]) in reply:
                    return True
    except serial.SerialException as e:
        print(f"Skipping {port}: {e}")
    return False


def find_ports():
    ports = [p for p in list_ports.comports() if p.vid is not None]
    print("Looking for the RNode and the C6...")
    rnodes = [p for p in ports if is_rnode(p.device)]
    others = [p for p in ports if p not in rnodes]
    # If several devices are left, keep the ones with Espressif USB
    if len(others) > 1:
        others = [p for p in others if p.vid == ESPRESSIF_VID]
    if len(rnodes) == 1 and len(others) == 1:
        return rnodes[0].device, others[0].device
    print("Could not tell the devices apart. USB serial devices found:")
    for p in ports:
        role = "RNode" if p in rnodes else "not an RNode"
        print(f"  {p.device}  {p.description}  ({role})")
    print("Usage: python3 pair_rnode.py RNODE_PORT C6_PORT")
    sys.exit(1)


if len(sys.argv) == 3:
    RNODE_PORT, C6_PORT = sys.argv[1], sys.argv[2]
else:
    RNODE_PORT, C6_PORT = find_ports()


class LineReader:
    def __init__(self, port, prefix):
        self.port = port
        self.prefix = prefix
        self.buffer = bytearray()

    def read_and_print(self):
        if self.port.in_waiting:
            data = self.port.read(self.port.in_waiting)
            self.buffer.extend(data)
            while b"\n" in self.buffer:
                line_bytes, self.buffer = self.buffer.split(b"\n", 1)
                line = line_bytes.decode("utf-8", errors="ignore").strip()
                if line:
                    print(f"[{self.prefix}] {line}")


def open_port(name, port):
    print(f"Connecting to {name} on {port}...")
    try:
        # exclusive=True fails if another pyserial program has locked the port
        return serial.Serial(port, 115200, timeout=0.1, exclusive=True)
    except serial.SerialException as e:
        print(f"Could not open {name}: {e}")
        sys.exit(1)


s_rnode = open_port("RNode", RNODE_PORT)
s_c6 = open_port("ESP32-C6", C6_PORT)

# Step 1: Trigger pairing mode on RNode and get PIN (ONLY ONCE)
print("Triggering pairing mode on RNode...")
s_rnode.write(bytes([0xC0, 0x46, 0x02, 0xC0]))  # CMD_BT_CTRL 0x02 = enable pairing
time.sleep(1)

pin = None
buf = bytearray()
in_frame = False
deadline = time.time() + 10
while time.time() < deadline:
    b = s_rnode.read(1)
    if not b:
        continue
    b = b[0]
    if b == 0xC0:
        if in_frame and len(buf) >= 5 and buf[0] == 0x62:
            # Undo KISS escaping before reading the PIN bytes
            data = bytes(buf[1:]).replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb")
            pin = int.from_bytes(data[:4], "big")
            break
        in_frame = True
        buf = bytearray()
    elif in_frame:
        buf.append(b)

if pin is None:
    print("Failed to get PIN from RNode")
    s_rnode.close()
    s_c6.close()
    sys.exit(1)

print(f"RNode PIN Obtained: {pin:06d}")

# Step 2: Use MicroPython REPL to program the C6 automatically
print("Sending Ctrl+C to C6 to seize prompt...")
s_c6.write(b"\x03\x03")  # Send Ctrl+C twice to break out of any loops
time.sleep(0.5)

print("Writing PIN to ble_pin.txt on C6...")
s_c6.write(f'\r\nopen("ble_pin.txt","w").write("{pin:06d}")\r\n'.encode())
time.sleep(0.5)

print("Forcing fresh pairing session on C6...")
s_c6.write(b'\r\nopen("force_pair.txt","w").write("1")\r\n')
time.sleep(0.5)

print("Sending soft-reboot (Ctrl+D) to C6...")
s_c6.write(b"\x04")  # Ctrl+D triggers soft reset
time.sleep(1.0)

# Refresh RNode pairing window: Reset its pairing timer without changing the PIN
print("Refreshing RNode pairing timer for another 35 seconds...")
s_rnode.write(bytes([0xC0, 0x46, 0x02, 0xC0]))
time.sleep(0.5)

print("Triggering 'import main' on C6...")
s_c6.write(b"\r\nimport main\r\n")

print("\n" + "=" * 70)
print("MONITORING MODE ACTIVE: INTERLEAVED DEVICE LOGS")
print("Press Ctrl+C to terminate when bonding succeeds.")
print("=" * 70 + "\n")

rnode_reader = LineReader(s_rnode, "RNode Serial")
c6_reader = LineReader(s_c6, "ESP32-C6")

try:
    while True:
        rnode_reader.read_and_print()
        c6_reader.read_and_print()
        time.sleep(0.01)
except KeyboardInterrupt:
    print("\nExiting and releasing serial ports...")
finally:
    s_rnode.close()
    s_c6.close()
