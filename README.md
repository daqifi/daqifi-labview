![DAQiFi for LabVIEW: read and drive a Nyquist from your VIs](.github/images/readme-banner.webp)

# DAQiFi for LabVIEW

[![LabVIEW: 2020 32-bit](https://img.shields.io/badge/LabVIEW-2020%2032--bit-0083B7?style=flat-square)](#install)
[![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-0083B7?style=flat-square)](License.txt)

**[Install](#install)** · **[Demos](#start-with-a-demo)** · **[The VIs](#the-vis)** · **[Report a problem](https://github.com/daqifi/daqifi-labview/issues)** · **[daqifi.com](https://daqifi.com/)**

VIs that find a [DAQiFi Nyquist](https://daqifi.com/), read its analog and digital inputs, and drive its digital and PWM
outputs. They connect over USB or over the network.

## Install

1. You need LabVIEW 2020, 32-bit.
2. Install the **JKI JSON** library with [VI Package Manager](https://www.vipm.io/). The VIs don't run without it.
3. Clone or [download](https://github.com/daqifi/daqifi-labview/archive/refs/heads/master.zip) this repository, and open
   `Nyquist DAQ.lvproj`.

## Start with a demo

> **The VIs that read inputs need firmware older than 3.4.3.** That version changed the JSON that the device sends, and
> these VIs still expect the old names. The VIs for digital outputs and PWM use commands that newer firmware still has.
> To read inputs with current firmware, use [DAQiFi Python](https://github.com/daqifi/daqifi-python-core).

| Demo | What it shows |
| --- | --- |
| **Read 1 Analog Input on Demand** | One value each time you ask |
| **Read 1 Analog Input Continuously** | A stream from one input |
| **Read Digital Inputs Continuously** | A stream from the digital inputs |
| **Log Analog and Digital Inputs to CSV File** | A recording that you can open in a spreadsheet |
| **Output PWM Signal and Read it Back with a Digital Input** | An output and an input together |

## The VIs

The VIs for your own code are in [SubVIs](SubVIs), and their names start with `API`.

| Group | VIs |
| --- | --- |
| Connection | Open Connection to DAQ, Close Connection |
| Analog inputs | Enable Analog Input Channel, Read 1 Analog Input Sample on Demand |
| Digital terminals | Enable Digital Input, Enable Digital Output, Set Digital Output, Disable Digital IO, and one sample on demand |
| PWM | Enable PWM Output |
| Streams | Start Data Streaming from Device, Stop Data Streaming from Device, and downloads for analog and digital data |

## The DAQiFi family

| Project | What it is |
| --- | --- |
| [DAQiFi App](https://github.com/daqifi/daqifi-app) | See, record and analyze live signals on Windows, macOS, Linux, Android and iOS |
| [DAQiFi Live](https://github.com/daqifi/daqifi-live) | The same signals in a web page, with nothing to install: [live.daqifi.com](https://live.daqifi.com/) |
| [DAQiFi Monitor](https://github.com/daqifi/daqifi-monitor) | Long recordings on the device, collected for you and readable from anywhere (beta) |
| [DAQiFi Core](https://github.com/daqifi/daqifi-core) | The .NET SDK, and an MCP server for AI assistants |
| [DAQiFi Python](https://github.com/daqifi/daqifi-python-core) | The Python library, with notebooks, Home Assistant and Node-RED |
| **DAQiFi for LabVIEW** (this repository) | VIs for LabVIEW |
| [Nyquist Firmware](https://github.com/daqifi/daqifi-nyquist-firmware) | The firmware that runs on every Nyquist |
| [Nyquist Hardware](https://github.com/daqifi/daqifi-nyquist-hardware) | Open schematics |

## License and credits

Copyright 2023 Norman Nicholls, York University and DAQiFi. The code is under the [BSD 3-Clause license](License.txt).

---

Made by [DAQiFi](https://daqifi.com/) · [Contact](https://daqifi.com/contact) · [BSD 3-Clause license](License.txt)
