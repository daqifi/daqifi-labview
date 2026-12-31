"""python -m pytest Python/tests. No board is needed, and no LabVIEW."""

import math
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import daqifi_labview as lv

RECORDINGS = Path(__file__).resolve().parent / "recordings"


@pytest.fixture
def board():
    if sys.platform == "win32":
        pytest.skip("Windows has no virtual serial ports.")
    from simulated_board import SimulatedBoard

    with SimulatedBoard() as simulated:
        yield simulated
        lv.close_board()


def is_labview(value):
    """Only what the Python Node can take back: no None, no mixed or uneven lists."""
    if isinstance(value, list):
        assert value
        assert len({type(item) for item in value}) == 1
        if isinstance(value[0], list):
            assert len({len(row) for row in value}) == 1
        return all(is_labview(item) for item in value)
    return type(value) in (int, float, str)


def test_open_names_the_board_and_switches_the_card_off(board):
    text = lv.open_board(board.port)
    assert text == "Nq1, serial number 462D53C8ABAC0, firmware 3.10.0"
    assert not board.card
    assert lv.close_board() == "Closed."
    assert lv.close_board() == "No board was open."


def test_a_function_without_a_board_says_what_to_do():
    lv.close_board()
    for call in (lambda: lv.read_voltages([0]), lambda: lv.read_samples(1), lv.stop_stream):
        with pytest.raises(RuntimeError, match="open_board"):
            call()


def test_a_board_that_streams_is_left_alone_unless_told(board):
    board._power, board.card, board._enabled = 1, False, {0}
    board._answer("SYSTem:STReam:FORmat 1")
    board._start_stream(50)
    with pytest.raises(Exception):
        lv.open_board(board.port)
    assert board.is_streaming
    lv.open_board(board.port, True)
    assert not board.is_streaming


def test_voltages_come_in_the_order_that_was_asked(board):
    lv.open_board(board.port)
    board.volts = lambda channel, seconds: channel / 10
    values = lv.read_voltages([5, 2, 11])
    assert is_labview(values)
    assert values == [0.5, 0.2, 1.1]
    assert board._enabled == {2, 5, 11}
    assert lv.read_voltages([2]) == [0.2]
    assert board._enabled == {2}


def test_a_stream_gives_every_sample_once(board):
    lv.open_board(board.port)
    lv.start_stream([1, 0], 500)
    rows = lv.read_samples(100)
    time.sleep(0.3)                 # LabVIEW does something else
    assert lv.samples_waiting() > 50
    rows += lv.read_samples(400)
    assert lv.samples_missing() == 0
    assert lv.stop_stream() == 0
    assert not board.is_streaming
    assert is_labview(rows)
    assert rows[0][0] == 0
    assert all(abs(row[0] - i / 500) < 1e-6 for i, row in enumerate(rows))
    assert abs(rows[100][2] - rows[0][2]) > 0.5     # 0.2 s of a sine wave of 1 Hz


def test_lost_samples_are_counted(board):
    board.lose_one_in = 50
    lv.open_board(board.port)
    lv.start_stream([0], 500)
    rows = lv.read_samples(480)
    time.sleep(0.1)
    lost = lv.stop_stream()         # it counts the samples that nobody read, too
    in_rows = round(rows[-1][0] * 500) + 1 - len(rows)
    assert 9 <= in_rows <= 10
    assert in_rows <= lost < 30


def test_the_table_that_waits_has_a_limit(board, monkeypatch):
    monkeypatch.setattr(lv, "WAITING", 50)
    lv.open_board(board.port)
    lv.start_stream([0], 1000)
    time.sleep(0.5)
    assert lv.samples_waiting() == 50
    assert lv.stop_stream() > 100


def test_a_timeout_keeps_the_samples(board):
    lv.open_board(board.port)
    lv.start_stream([0], 100)
    with pytest.raises(TimeoutError, match="of 400 samples"):
        lv.read_samples(400, 0.3)
    assert lv.read_samples(100)[0][0] == 0


def test_record(board):
    lv.open_board(board.port)
    rows = lv.record([0, 3], 200, 0.5)
    assert is_labview(rows)
    assert len(rows) == 100 and len(rows[0]) == 3
    assert lv.record([0], 200, 0.1)[0][0] == 0


def test_digital_lines(board):
    lv.open_board(board.port)
    assert lv.set_digital(3, True) == 1
    assert board._outputs >> 3 & 1 and board._directions >> 3 & 1
    assert lv.set_digital(3, False) == 0
    board.inputs = 1 << 7
    assert lv.read_digital(7) == 1
    assert lv.read_digital(6) == 0


def test_wrong_numbers_are_refused(board):
    lv.open_board(board.port)
    for channels in ([], [16], [-1], [1, 1]):
        with pytest.raises(ValueError):
            lv.start_stream(channels, 100)
    with pytest.raises(ValueError):
        lv.start_stream([0], 0)
    with pytest.raises(ValueError):
        lv.read_digital(16)
    lv.start_stream([0], 100)
    with pytest.raises(RuntimeError, match="stop_stream"):
        lv.set_digital(0, True)


def test_a_refused_start_leaves_the_board_usable(board):
    lv.open_board(board.port)
    board.card = True
    with pytest.raises(RuntimeError, match="Execution error"):
        lv.start_stream([0], 100)
    board.card = False
    assert len(lv.record([0], 100, 0.1)) == 10


@pytest.mark.parametrize("name, columns, count, rate", [
    ("sd_bin_firmware_3_10_0.bin", "Time (s)\tAI0 (V)\tAI1 (V)\tAI2 (V)", 490, 100),
    ("sd_csv_firmware_3_10_0.csv", "Time (s)\tAI0 (V)\tAI1 (V)\tAI2 (V)", 490, 100),
    ("sd_csv_firmware_p4_sample.csv", "Time (s)\tAI0 (V)\tAI1 (V)\tAI2 (V)\tAI3 (V)", 434, 200),
    ("sd_csv_pattern_raw.csv", "Time (s)\tAI0 (code)\tAI1 (code)\tAI2 (code)\tAI3 (code)", 435, 200),
    ("sd_json_firmware_sample.json", "Time (s)\tAI0 (code)\tAI1 (code)\tAI2 (code)\tAI3 (code)", 216, 100),
])
@pytest.mark.filterwarnings("ignore")
def test_recordings_of_the_card(name, columns, count, rate):
    path = str(RECORDINGS / name)
    assert lv.recording_columns(path) == columns
    rows = lv.read_recording(path)
    assert is_labview(rows)
    assert len(rows) == count
    assert rows[0][0] == 0
    assert abs(rows[1][0] - 1 / rate) < 1e-5


@pytest.mark.filterwarnings("ignore")
def test_the_binary_recording_is_in_volts():
    rows = lv.read_recording(str(RECORDINGS / "sd_bin_firmware_3_10_0.bin"))
    assert rows[0][1:] == pytest.approx([9 / 4096 * 5, 13 / 4096 * 5, 0])


@pytest.mark.filterwarnings("ignore")
def test_the_unit_that_a_file_states_counts(tmp_path):
    text = (RECORDINGS / "sd_csv_pattern_mv.csv").read_text()
    path = tmp_path / "log.csv"
    path.write_text(text.replace("Hz\n", "Hz\n# Units: mV\n", 1))
    assert lv.recording_columns(path).split("\t")[1] == "AI0 (V)"
    assert lv.read_recording(path)[0][1:] == [0.001, 0.002, 0.004, 0.005]


@pytest.mark.parametrize("name", ["app_export_absolute.csv", "app_export_relative.csv"])
def test_exports_of_the_app(name):
    path = str(RECORDINGS / name)
    names = lv.recording_columns(path).split("\t")
    assert names[0] == "Time (s)" and names[1].endswith(":AI0") and names[5].endswith("a,b")
    rows = lv.read_recording(path)
    assert is_labview(rows)
    assert rows[0][:2] == [0.0, 1.5]
    assert rows[1][0] == 0.01
    assert math.isnan(rows[1][2])
    assert rows[0][6] == 1e300


def test_an_export_with_a_decimal_comma(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text("Relative Time (s);B:1:AI0\n0,0000000;1,5\n0,0100000;-2,25\n", encoding="utf-8-sig")
    assert lv.read_recording(path) == [[0.0, 1.5], [0.01, -2.25]]


def test_an_export_with_other_units_when_the_clocks_change(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text("Time,AI5 (raw counts),Temp (AI3)\n2026-11-01T01:59:59.0000000-06:00,2048,1\n"
                    "2026-11-01T01:00:00.0000000-07:00,2049,2\n")
    assert lv.read_recording(path) == [[0.0, 2048.0, 1.0], [1.0, 2049.0, 2.0]]
    assert lv.recording_columns(path) == "Time (s)\tAI5 (raw counts)\tTemp (AI3)"
    assert [lv._unit_property(name) for name in lv.recording_columns(path).split("\t")] == [
        {"unit_string": "s"}, {"unit_string": "raw counts"}, {}]


def test_a_file_that_changed_is_read_again(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text("Relative Time (s),B:1:AI0\n0.0,1\n")
    assert lv.read_recording(path) == [[0.0, 1.0]]
    path.write_text("Relative Time (s),B:1:AI0\n0.0,1\n0.1,2\n")
    assert len(lv.read_recording(path)) == 2


@pytest.mark.filterwarnings("ignore")
def test_tdms(tmp_path):
    nptdms = pytest.importorskip("nptdms")
    target = tmp_path / "log.tdms"
    source = str(RECORDINGS / "sd_csv_firmware_3_10_0.csv")
    assert lv.recording_to_tdms(source, str(target)) == 490
    group = nptdms.TdmsFile.read(target)["Recording"]
    assert [channel.name for channel in group.channels()] == ["Time (s)", "AI0 (V)", "AI1 (V)", "AI2 (V)"]
    assert list(group["AI1 (V)"][:]) == [row[2] for row in lv.read_recording(source)]
    assert group["AI1 (V)"].properties["unit_string"] == "V"
    with pytest.raises(ValueError):
        lv.recording_to_tdms(str(target), str(target))
