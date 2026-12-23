# Tefal Réveil Café for Home Assistant

Drives the Tefal Réveil Café coffee maker locally, over Bluetooth, now that its official app has been withdrawn. An independent project, not affiliated with Tefal or Groupe SEB.

> **Version 0.2.** Pairing, reading the state, setting the clock and starting a brew have been checked on a real machine.

## Warning

Starting a brew remotely heats the machine without checking the water, the coffee or the jug. Only start a brew when everything is ready.

## Entities

- **Coffee**: a switch that starts and stops the machine
- **Status**: standby, brewing, keeping warm, pairing
- **Time until auto-off**, **Next programmed coffee**, with every programmed start in its `programs` attribute (`weekday` 0 is Monday)
- **Descaling due** (after 40 uses, as in the app), **Uses since descaling**, **Total uses**
- **Set clock** and **Reset descaling counter** buttons

The machine's programmes are read, not changed. The clock is set automatically, as the app did, because the machine loses it at every power cut.

## Testing without Home Assistant

From a Linux computer with Bluetooth, near the coffee maker:

```bash
uv run --with bleak --with bleak-retry-connector tools/probe.py scan
uv run --with bleak --with bleak-retry-connector tools/probe.py state -v   # only reads
uv run --with bleak --with bleak-retry-connector tools/probe.py start -v   # asks for confirmation
```

To pair for the first time, unplug the coffee maker and plug it back in, press **Prog** briefly, then run `state` straight away.

## Installation

1. You need a Bluetooth adapter supported by Home Assistant, or an ESPHome Bluetooth proxy with active connections. Shelly Bluetooth relays are not enough.
2. Copy `custom_components/tefal_reveil_cafe` into Home Assistant's `custom_components` folder, then restart.
3. The coffee maker is offered in **Settings > Devices & services**.

The machine stays connected to Home Assistant.

## Development

```bash
pip install -r requirements_test.txt ruff
pytest
ruff check . && ruff format --check .
```

The protocol is described in [docs/PROTOCOL.md](docs/PROTOCOL.md).
