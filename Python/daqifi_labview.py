"""Functions for the Python Node of LabVIEW, to use a DAQiFi board and its recordings.

Each function takes and returns only numbers, strings, lists of numbers and tables
(a list of rows with the same length, which is a 2D array in LabVIEW). The board stays open
between two calls in the same Python session. The guide is README.md, in this folder.

It needs the package "daqifi" (pip install daqifi), and "npTDMS" for recording_to_tdms.
"""

import csv
import io
import math
import os
import re
import threading
import time
from collections import deque

INPUTS = 16
LINES = 16
#: The most samples that wait for read_samples. The oldest go first, and count as missing.
WAITING = 500_000

#: Added to the digital lines of a recording, to tell lines that are all low from no lines.
_RECORDED = 1 << 20
_NOT_VOLTS = (
    "The board sends the codes of its converter, not volts. Send it the command "
    "CONFigure:ADC:USECal 1, for example with a serial terminal, then try again.")

_open = None        # the open board, a _Session
_recording = None   # the last file that was read: (its identity, columns, rows)


class _Session:
    def __init__(self, device):
        self.device = device
        self.stream = None
        self.channels = []
        self.period = 0.0
        self.waiting = deque()
        self.arrived = threading.Condition()
        self.first = None           # the time of the first sample
        self.last = None
        self.missing = 0
        self.problem = ""           # why the values are not volts

    def on_sample(self, sample):
        """Runs in the thread that reads the port."""
        with self.arrived:
            if sample.units not in ("volts", "millivolts"):     # the package made volts of both
                self.problem = _NOT_VOLTS
                self.arrived.notify_all()
                return
            if self.first is None:
                self.first = sample.timestamp
            elif self.last is not None:
                self.missing += max(0, round((sample.timestamp - self.last) / self.period) - 1)
            self.last = sample.timestamp
            if len(self.waiting) >= WAITING:
                self.waiting.popleft()
                self.missing += 1
            self.waiting.append(
                [float(sample.timestamp - self.first)] + [float(sample[c]) for c in self.channels])
            self.arrived.notify_all()


def _session():
    if _open is None:
        raise RuntimeError("No board is open. Call open_board first, in the same Python session.")
    return _open


def _idle():
    session = _session()
    if session.stream is not None:
        raise RuntimeError("The board is streaming. Call stop_stream first.")
    return session


def _inputs(channels):
    wanted = [int(c) for c in channels]
    if not wanted:
        raise ValueError("Name at least one analog input.")
    if len(set(wanted)) != len(wanted):
        raise ValueError("An analog input is named twice.")
    count = len(_session().device.analog_inputs)
    for channel in wanted:
        if not 0 <= channel < count:
            raise ValueError(f"There is no analog input {channel}. The inputs are 0 to {count - 1}.")
    return wanted


def _line(line):
    count = len(_session().device.digital_io)
    if not 0 <= int(line) < count:
        raise ValueError(f"There is no digital line {line}. The lines are 0 to {count - 1}.")
    return _session().device.digital_io[int(line)]


def _ask_number(device, question):
    """The whole number that the board answers, or None when its firmware does not know the question."""
    reply = device._comm.send_query(question).strip()
    if re.fullmatch(r"\d+", reply):
        return int(reply)
    device.drain_errors()
    return None


def _tell(device, command):
    """Send a setting and check that the board took it.

    The setters of the package wait a second for a reply that a setting never gets, for each of
    the 16 inputs. Here the question for an error goes out with the setting, so its reply ends
    the wait. This uses an inner part of the package, so requirements.txt names its version.
    """
    reply = device._comm.send_command(command + "\rSYSTem:ERRor?")
    if not re.fullmatch(r'(DAQIFI>)?\s*0,\s*"No error"', reply.strip()):
        device.drain_errors()
        raise RuntimeError(f"The board did not take the command {command}: {reply.strip() or 'no reply'}")


# The board -------------------------------------------------------------------------------------


def find_boards():
    """The ports with a DAQiFi board on USB, one in each line. Empty when there is none.

    This reads only the USB IDs. It opens no port and sends nothing, so a board that another
    program uses is not disturbed, and is in the list too.
    """
    from daqifi import DeviceFinder

    return "\n".join(DeviceFinder.get_serial_ports())


def open_board(port, stop_running=False):
    """Open the board on a USB port such as "COM5". Returns its model, serial number and firmware.

    When the board already streams or records, this is an error and the board is left alone.
    With stop_running = True it is stopped.
    """
    global _open
    from daqifi import NyquistDevice, PowerState

    close_board()
    device = NyquistDevice.connect(str(port), stop_running=True if stop_running else None)
    try:
        if device.session_active is not False:
            if not stop_running:
                raise RuntimeError(
                    "The board is recording or streaming, or did not say that it is idle. Stop it, or "
                    "call open_board with stop_running = True.")
            device.stop_session()
        if device.power_state == PowerState.STANDBY:
            _tell(device, "SYSTem:POWer:STATe 1")
            time.sleep(1)
        # Without this the board can write a USB stream over the last recording on its card.
        _tell(device, "SYSTem:STORage:SD:ENAble 0")
        # The version in the reply to *IDN? is the same for every firmware.
        firmware = device.metadata.firmware_version or "unknown"
        text = f"{device.model}, serial number {device.serial_number}, firmware {firmware}"
    except BaseException:
        device.disconnect()
        raise
    _open = _Session(device)
    return text


def close_board():
    """Stop a stream and free the port. It is not an error when no board is open."""
    global _open
    session, _open = _open, None
    if session is None:
        return "No board was open."
    try:
        if session.stream is not None:
            session.stream.stop()
    finally:
        session.device.disconnect()
    return "Closed."


def read_voltages(channels):
    """The voltage of each input in the list now, in the same order."""
    start_stream(channels, 100)
    try:
        # The first samples after an input is switched on are left out.
        rows = read_samples(3, 3.0)
    finally:
        stop_stream()
    return rows[-1][1:]


def set_digital(line, high):
    """Make a digital line an output, and set it high (True) or low (False)."""
    device = _idle().device
    _line(line)
    _tell(device, f"DIO:PORt:DIRection {int(line)},1")
    _tell(device, f"DIO:PORt:STATe {int(line)},{int(bool(high))}")
    return int(bool(high))


def read_digital(line):
    """The level of a digital line, 0 or 1. The line becomes an input."""
    device = _idle().device
    channel = _line(line)
    _tell(device, f"DIO:PORt:DIRection {int(line)},0")
    return int(channel.state)


# Streaming -------------------------------------------------------------------------------------


def start_stream(channels, rate):
    """Start to measure these inputs, rate times in a second."""
    session = _idle()
    wanted = _inputs(channels)
    if int(rate) < 1:
        raise ValueError("The rate is at least 1 sample in a second.")
    _tell(session.device, f"ENABle:VOLTage:DC {sum(1 << channel for channel in wanted)}")
    mode = _ask_number(session.device, "CONFigure:ADC:USECal?")
    if mode == 2:
        raise RuntimeError(_NOT_VOLTS)
    # With 0 decimals the board sends whole millivolts, and the stream does not say so. Believe it
    # only when the board also said that it sends volts (0 or 1): codes are whole numbers, too.
    whole = mode in (0, 1) and _ask_number(session.device, "CONFigure:VOLTage:PRECision?") == 0

    session.problem = ""
    session.channels = wanted
    session.period = 1.0 / int(rate)
    session.waiting.clear()
    session.first = session.last = None
    session.missing = 0
    stream = session.device.create_stream(wanted, sample_rate=int(rate),
                                          integer_units="millivolts" if whole else None)
    session.stream = stream
    try:
        stream.start(callback=session.on_sample)
        # A board that refuses says so in a line that the stream skips. So wait for a sample.
        end = time.monotonic() + 2 + 2 * session.period
        with session.arrived:
            while session.first is None and not session.problem and time.monotonic() < end:
                session.arrived.wait(0.1)
        if session.problem:
            raise RuntimeError(session.problem)
        if session.first is None:
            raise RuntimeError("The board sent no samples. Check the rate, and that no other program uses it.")
    except BaseException as error:
        session.stream = None
        try:
            stream.stop()
            # The package cuts the quotation mark at the end off.
            reasons = [reason + '"' * (reason.count('"') % 2)
                       for reason in map(str, session.device.drain_errors()) if reason]
        except Exception:
            reasons = []        # the first error says more
        if reasons:
            raise RuntimeError(f"The board did not start the stream: {'; '.join(reasons)}") from error
        raise
    return int(rate)


def read_samples(count, timeout_s=10.0):
    """Wait for count samples of the stream. A table: the seconds since the start, then each input."""
    session = _session()
    count = int(count)
    if session.stream is None:
        raise RuntimeError("No stream runs. Call start_stream first.")
    if not 1 <= count <= WAITING:
        raise ValueError(f"Read 1 to {WAITING} samples at once.")
    end = time.monotonic() + float(timeout_s)
    with session.arrived:
        while len(session.waiting) < count:
            left = end - time.monotonic()
            if session.problem:
                raise RuntimeError(session.problem)
            if session.stream.state.name == "ERROR":
                raise RuntimeError("The connection to the board broke. Check the cable, then open it again.")
            if left <= 0:
                raise TimeoutError(
                    f"Only {len(session.waiting)} of {count} samples came in {float(timeout_s):g} seconds. "
                    "They are kept for the next call.")
            session.arrived.wait(min(left, 0.25))
        return [session.waiting.popleft() for _ in range(count)]


def samples_waiting():
    """How many samples read_samples can give at once. Read faster when this keeps growing."""
    return len(_session().waiting)


def samples_missing():
    """How many samples of this stream, or of the last one, were lost."""
    return _session().missing


def stop_stream():
    """Stop the stream. Samples that were not read are dropped. Returns how many were lost in it."""
    session = _session()
    if session.stream is not None:
        stream, session.stream = session.stream, None
        stream.stop()
        session.waiting.clear()
    return session.missing


def record(channels, rate, seconds):
    """Measure for a time, and return all samples in one table, as read_samples does."""
    count = max(1, round(int(rate) * float(seconds)))
    start_stream(channels, rate)
    try:
        return read_samples(count, float(seconds) * 1.5 + 5)
    finally:
        stop_stream()


# Recordings ------------------------------------------------------------------------------------


def read_recording(path):
    """A recording from the SD card (.bin, .csv, .json) or a CSV file of the DAQiFi app or DAQiFi Live.

    The first column is the time in seconds since the first sample. The others are named by
    recording_columns. A value that is missing in the file is NaN.
    """
    return _read(path)[1]


def recording_columns(path):
    """The names of the columns of read_recording, with a tab between two names."""
    return "\t".join(_read(path)[0])


def recording_to_tdms(path, tdms_path):
    """Write a recording to a new TDMS file, for LabVIEW and DIAdem. Returns the number of samples.

    When there is a file with that name already, this is an error and the file stays as it is.
    """
    try:
        import numpy
        from nptdms import ChannelObject, TdmsWriter
    except ImportError as error:
        raise RuntimeError("Install npTDMS for this: pip install npTDMS") from error
    names, rows = _read(path)
    table = numpy.array(rows)
    try:
        file = open(tdms_path, "xb")
    except FileExistsError as error:
        raise FileExistsError(f'There is a file "{tdms_path}" already. Give the new file another name.') from error
    try:
        with file, TdmsWriter(file) as writer:
            writer.write_segment([
                ChannelObject("Recording", name, table[:, i], _unit_property(name)) for i, name in enumerate(names)])
    except BaseException:
        os.remove(tdms_path)        # half a file, and this call made it
        raise
    return len(rows)


def _unit_property(name):
    """A name ends with its unit, such as (V) or (raw counts). In "Temp (AI3)" it is the input."""
    unit = re.search(r" \(([^()]+)\)$", name)
    return {"unit_string": unit[1]} if unit and not re.fullmatch(r"AI\d+", unit[1]) else {}


def _read(path):
    """(names, rows) of a file. The last file is kept, because LabVIEW asks for both in turn."""
    global _recording
    path = str(path)
    status = os.stat(path)
    identity = (os.path.abspath(path), status.st_mtime_ns, status.st_size)
    if _recording is None or _recording[0] != identity:
        with open(path, "rb") as file:
            start = file.read(4096)
        header = re.sub(rb"^\xef\xbb\xbf", b"", start)
        app = re.match(rb'"?(Relative Time \(s\)|time_s(?: simulated)?|Time)"?([,;\t])', header)
        names, rows = _read_app_export(path, app) if app else _read_card(path, start)
        if not rows:
            raise ValueError(f'The file "{path}" has no samples.')
        _recording = (identity, names, rows)
    return _recording[1], _recording[2]


def _open_card(path, options):
    """The package's session of a file, with _RECORDED added to each value of the digital lines.

    The package gives 0 both for lines that are low and for a sample without lines.
    """
    from daqifi.sdcard import SdCardFileParserFactory

    with open(path, "rb") as file:
        data = file.read()
    kind = os.path.splitext(path)[1].lower()
    if kind == ".bin":
        return SdCardFileParserFactory.parse_stream(io.BytesIO(_mark_messages(data)), os.path.basename(path), options)
    text = data.decode("utf-8-sig", "replace")

    def mark(match):
        return match[1] + str(int(match[2]) + _RECORDED)

    if kind == ".json":
        text = re.sub(r'(\{\s*"ts":\s*\d+,\s*"mask":\s*\d+,\s*"val":\s*)(\d+)', mark, text)
    elif re.search(r"(?m)^[^#\r\n]*\bdio_val\s*$", text[:4096]):
        text = re.sub(r"(?m)^([\d.,+-]*,)(\d+)(?=\r?$)", mark, text)
    return SdCardFileParserFactory.parse_stream(io.StringIO(text), os.path.basename(path), options)


def _mark_messages(data):
    from daqifi._internal.proto.DaqifiOutMessage_pb2 import DaqifiOutMessage
    from daqifi.communication import ProtobufMessageParser

    end = b"__END_OF_FILE__"            # the board's sign for the end of a transfer
    if data.endswith(end):
        data = data[:-len(end)]
    messages, _ = ProtobufMessageParser(DaqifiOutMessage.FromString, line_end_is_noise=True).parse_messages(data)
    out = bytearray()
    for inbound in messages:
        message = inbound.data
        if message.digital_data:
            message.digital_data = message.digital_data[:2].ljust(2, b"\0") + (_RECORDED >> 16).to_bytes(1, "little")
        body = message.SerializeToString()
        size = len(body)
        while size > 127:
            out.append(size & 127 | 128)
            size >>= 7
        out.append(size)
        out += body
    return bytes(out)


def _read_card(path, start):
    from daqifi.sdcard import SdCardDeviceConfiguration, SdCardParseOptions

    options = SdCardParseOptions()
    stated = re.search(rb'(?m)^# Units: *(\w+)|"units": *"(\w+)"', start)
    if stated:                          # firmware 3.10.0 and newer say it
        unit = (stated.group(1) or stated.group(2)).lower()
        options.integer_units = {b"mv": "millivolts", b"raw": "raw"}.get(unit)
    unit = "V"
    if path.lower().endswith(".bin"):
        options.analog_channels = _channels_of(start)
        session = _open_card(path, options)
        config = session.device_config
        if config is not None and not config.resolution:
            if config.device_part_number != "Nq1":
                unit = "code"
            else:
                # The file holds no calibration, so this is the range a Nyquist 1 has by design.
                options.configuration_override = SdCardDeviceConfiguration(
                    analog_port_count=INPUTS, digital_port_count=LINES,
                    timestamp_frequency=config.timestamp_frequency, resolution=4096,
                    port_range=(5.0,) * INPUTS)
                session = _open_card(path, options)
    else:
        session = _open_card(path, options)

    entries = list(session.samples)
    if not entries:
        return [], []
    if any(entry.analog_units in ("raw", "raw-assumed") for entry in entries) and not options.configuration_override:
        unit = "code"

    numbers = set()
    for entry in entries:
        named = entry.analog_channels
        numbers.update(range(len(entry.analog_values)) if named is None else named)
    numbers = sorted(numbers)
    column = {number: i for i, number in enumerate(numbers, 1)}
    has_lines = any(entry.digital_data & _RECORDED for entry in entries)

    rows = []
    for entry in entries:
        row = [(entry.timestamp - entries[0].timestamp).total_seconds()] + [math.nan] * len(numbers)
        named = entry.analog_channels
        for number, value in zip(range(len(entry.analog_values)) if named is None else named,
                                 entry.analog_values):
            row[column[number]] = float(value)
        if has_lines:
            known = entry.digital_data & _RECORDED
            row += [float(entry.digital_data >> i & 1) if known else math.nan for i in range(LINES)]
        rows.append(row)
    names = ["Time (s)"] + [f"AI{n} ({unit})" for n in numbers] + [f"DIO{i} (0/1)" for i in range(LINES if has_lines else 0)]
    return names, rows


def _varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7


def _channels_of(start):
    """The inputs that a .bin file names in its first message (field 22, a mask), or None."""
    try:
        length, at = _varint(start, 0)
        end = at + length
        while at < end:
            key, at = _varint(start, at)
            if key & 7 == 0:
                _, at = _varint(start, at)
            elif key & 7 == 5:
                at += 4
            elif key & 7 == 1:
                at += 8
            elif key & 7 == 2:
                size, at = _varint(start, at)
                if key >> 3 == 22:
                    mask = int.from_bytes(start[at:at + size], "little")
                    return [i for i in range(mask.bit_length()) if mask >> i & 1] or None
                at += size
            else:
                return None
    except IndexError:
        pass
    return None


def _read_app_export(path, header):
    relative = header.group(1) != b"Time"
    delimiter = header.group(2).decode()

    def number(text):
        text = text.strip()
        if not text:
            return math.nan
        return float(text.replace(",", ".") if delimiter != "," else text)

    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, delimiter=delimiter)
        names = next(reader)
        rows = []
        first = None
        for cells in reader:
            if not cells:
                continue
            if len(cells) != len(names):
                raise ValueError(f'Line {reader.line_num} of "{path}" has {len(cells)} values, not {len(names)}.')
            # Whole numbers of 100 ns, because a number of seconds since 1970 is not exact enough.
            ticks = round(number(cells[0]) * 10**7) if relative else _ticks(cells[0])
            first = ticks if first is None else first
            rows.append([(ticks - first) / 10**7] + [number(cell) for cell in cells[1:]])
    return ["Time (s)"] + names[1:], rows


def _ticks(text):
    """The 100 ns since the year 1 of a time such as 2026-03-04T05:06:07.1234567+00:00."""
    from datetime import datetime, timedelta

    match = re.fullmatch(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(?:[.,](\d+))?(Z|[+-]\d\d:?\d\d)?", text.strip())
    if not match:
        raise ValueError(f'"{text}" is not a time.')
    day, clock, fraction, zone = match.groups()
    moment = datetime.fromisoformat(f"{day}T{clock}")
    if zone and zone != "Z":
        minutes = int(zone[1:3]) * 60 + int(zone[-2:])
        moment -= timedelta(minutes=minutes if zone[0] == "+" else -minutes)
    since = moment - datetime(1, 1, 1)
    return (since.days * 86400 + since.seconds) * 10**7 + int((fraction or "0").ljust(7, "0")[:7])
