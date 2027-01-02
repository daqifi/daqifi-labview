# Use a DAQiFi board from LabVIEW with the Python Node

`daqifi_labview.py` lets LabVIEW read voltages, stream, set digital outputs and open recordings. Your block
diagram calls its functions with the Python Node, which is part of LabVIEW. The board connects by USB.

**This module is in beta.** Please [open an issue](https://github.com/daqifi/daqifi-labview/issues) when something
does not work for you.

## Install

1. You need LabVIEW for Windows, and a version of Python that it supports. The DAQiFi package needs Python 3.9
   or newer, so an old LabVIEW with only older versions of Python does not work.
   [NI's table](https://www.ni.com/r/python) says which versions go together.
2. Install Python from [python.org](https://www.python.org/downloads/). 32-bit LabVIEW needs 32-bit Python, and
   64-bit LabVIEW needs 64-bit Python.
3. Download this repository. Open a Command Prompt in its `Python` folder, and install the packages. Put your
   version of Python in place of `3.11`:

   ```bat
   py -3.11 -m pip install -r requirements.txt
   ```

4. Check it before you open LabVIEW. This prints the port of a connected board, such as `COM5`:

   ```bat
   py -3.11 -c "import daqifi_labview as d; print(d.find_boards())"
   ```

`find_boards` sends nothing to a board, so it also lists one that another program uses. Only one program can use a USB
port at a time, so close the DAQiFi app before you open the board.

## Wire a call

The functions are on the Functions palette under **Connectivity » Python**.

1. Place **Open Python Session**, and wire your version of Python to it, such as `3.11`.
2. Place a **Python Node** for each call. Wire three things to it:
   - **module path:** the path of `daqifi_labview.py`
   - **function name:** a name from the table below, such as `read_voltages`
   - **return type:** a constant of the type in the table. The node needs it to convert the result.
3. Add an input to the node for each argument, in the order of the table. You can leave out the arguments in
   brackets.
4. Place **Close Python Session** at the end.

Wire the session and the error cluster through all nodes. All calls must use the same session, because the
board stays open in it between two calls. When a function fails, its message says what to do.

## Read voltages

Call these in turn:

| Function name | Arguments | Return type |
| --- | --- | --- |
| `open_board` | `COM5` (string) | string |
| `read_voltages` | `[0, 1]` (1D array of I32) | 1D array of DBL |
| `close_board` | none | string |

Always call `close_board`, also after an error. Otherwise the port stays in use until the session ends.

## Draw a live graph

1. Call `open_board`, then `start_stream` with the inputs and the rate, such as `[0, 1]` and `1000`.
2. In a While Loop, call `read_samples` with `100`. It waits until 100 samples are there, so the loop needs no
   other timing.
3. The result is a 2D array with one row for each sample. Column 0 is the time in seconds, and the others are
   the inputs in your order. For a Waveform Chart, use **Delete From Array** to remove column 0, and
   **Transpose 2D Array** if the chart draws rows.
4. After the loop, call `stop_stream`, then `close_board`.

Read often enough. `samples_waiting` says how many samples you have not read, and it should not keep growing.
`samples_missing` should stay 0. If it doesn't, use a lower rate or fewer inputs.

## Open a recording

`read_recording` opens the `.bin`, `.csv` and `.json` files of the board's SD card, the CSV files that the
DAQiFi app exports, and those that [DAQiFi Live](https://live.daqifi.com) saves. It returns a 2D array like the one of `read_samples`. `recording_columns` returns the names of
the columns, with a tab between them. **Spreadsheet String To Array** makes an array of them.

When the digital lines were recorded, there are 16 more columns, `DIO0 (0/1)` to `DIO15 (0/1)`, with 0 or 1. A value
that is missing in the file is `NaN`.

A `.bin` file has no calibration in it. For a Nyquist 1, the values are converted with its nominal range of 0 to
5 V. A name that ends in `(code)` means that the file does not say how to convert its values to volts.

To work with the recording in LabVIEW without Python, or in DIAdem, make a TDMS file of it with
`recording_to_tdms`. It never writes over a file that exists. It needs one more package: `py -3.11 -m pip install npTDMS`.

## All functions

Channels are a 1D array of I32. Rates, counts and lines are I32.

| Function | Arguments | Returns |
| --- | --- | --- |
| `find_boards` | none | string, one port in each line |
| `open_board` | port, [stop a running stream: Boolean] | string: model, serial number, firmware |
| `close_board` | none | string |
| `read_voltages` | channels | 1D array of DBL, in volts |
| `record` | channels, rate, seconds (DBL) | 2D array of DBL |
| `start_stream` | channels, rate | I32: the rate |
| `read_samples` | count, [longest wait in seconds: DBL, 10 if left out] | 2D array of DBL |
| `samples_waiting` | none | I32 |
| `samples_missing` | none | I32 |
| `stop_stream` | none | I32: how many samples were lost |
| `set_digital` | line, high (Boolean) | I32: the level |
| `read_digital` | line | I32: the level |
| `read_recording` | path (string) | 2D array of DBL |
| `recording_columns` | path (string) | string |
| `recording_to_tdms` | path, new path (strings) | I32: the number of samples |

`set_digital` makes the line an output, and `read_digital` makes it an input. A high output is about 5 V, not 3.3 V, so
check first that the part you connect can take it.

If you have a path in LabVIEW, convert it with **Path To String** first.

## Good to know

- **SD card:** `open_board` switches the board's SD card off. Otherwise the firmware can write a stream over your
  last recording. The DAQiFi app switches it on again when it starts a recording.
- **A board that is already recording** is left alone, and `open_board` gives an error. Pass `True` as the second
  argument to stop it.
- **Speed:** `open_board` and `start_stream` take 2 to 4 seconds. For repeated readings, start one stream and
  use `read_samples`. Don't call `read_voltages` in a loop.
- **WiFi** does not work with this module.
- **NI's own help:** [Integrating Python Code in LabVIEW](https://www.ni.com/en/support/documentation/supplemental/18/installing-python-for-calling-python-code.html).

## Test it without a board or LabVIEW

The simulated board needs Linux or macOS. On Windows, only the tests of the recordings run.

```sh
pip install -r requirements.txt npTDMS pytest
python -m pytest tests
```
