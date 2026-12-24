#!/usr/bin/env python3
"""Test the machine from a computer with Bluetooth, without Home Assistant.

uv run --with bleak --with bleak-retry-connector tools/probe.py state
"""

import argparse
import asyncio
import importlib
import logging
import sys
import types
from datetime import datetime
from pathlib import Path

from bleak import BleakScanner
from bleak.exc import BleakError

# Load client.py and protocol.py without the Home Assistant package __init__.
package = types.ModuleType("reveil_cafe")
package.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components/tefal_reveil_cafe")
]
sys.modules["reveil_cafe"] = package
client_module = importlib.import_module("reveil_cafe.client")
protocol = importlib.import_module("reveil_cafe.protocol")

DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


async def find():
    """Return the first machine that advertises the expected service or name."""
    print("Recherche de la cafetière (20 s maximum)…")
    return await BleakScanner.find_device_by_filter(
        lambda device, adv: (
            protocol.SERVICE_UUID in adv.service_uuids
            or protocol.LOCAL_NAME in (adv.local_name, device.name)
        ),
        timeout=20,
    )


def show(client) -> None:
    """Print what the machine reported."""
    state = client.state
    print(f"État             : {state.phase} (brut {state.raw_state})")
    print(f"Arrêt auto dans  : {state.auto_off_seconds} s")
    if state.clock_set:
        day = DAYS[state.weekday]
        print(
            f"Horloge          : {day} {state.hour:02}:{state.minute:02}:{state.second:02}"
        )
    else:
        print("Horloge          : non réglée")
    print(f"Depuis détartrage: {state.cycles_since_descaling}")
    print(f"Total            : {state.total_cycles}")
    for slot in client.programs:
        once = " (une seule fois)" if slot.one_shot else ""
        print(
            f"Programme        : {DAYS[slot.weekday]} {slot.hour:02}:{slot.minute:02}{once}"
        )


async def run(action: str) -> int:
    """Run one action."""
    try:
        device = await find()
    except (BleakError, OSError) as err:
        print(f"Bluetooth indisponible sur cet ordinateur : {err}")
        return 1
    if device is None:
        print("Aucune cafetière trouvée. Est-elle branchée et à portée ?")
        return 1
    print(f"Trouvée : {device.name} ({device.address})")
    if action == "scan":
        return 0
    client = client_module.ReveilCafeClient()
    try:
        await client.connect(device)
        await client.refresh()
        show(client)
        if action == "start":
            answer = input(
                "Eau, café et verseuse en place ? Lancer le café (oui/non) : "
            )
            if answer.strip().lower() != "oui":
                print("Annulé.")
                return 0
            await client.start()
        elif action == "stop":
            await client.stop()
        elif action == "clock":
            await client.set_clock(datetime.now())
        if action in ("start", "stop", "clock"):
            await asyncio.sleep(2)
            await client.refresh()
            print("--- après la commande")
            show(client)
    except client_module.ReveilCafeError as err:
        if isinstance(err, client_module.ReveilCafeRejected):
            print("Échec : la cafetière a refusé la commande (déjà à l'arrêt ?)")
        else:
            print(f"Échec : {err}")
        return 1
    finally:
        await client.disconnect()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test de la Tefal Réveil Café")
    parser.add_argument("action", choices=("scan", "state", "clock", "start", "stop"))
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="affiche les trames"
    )
    args = parser.parse_args()
    logging.basicConfig()
    if args.verbose:
        logging.getLogger("reveil_cafe").setLevel(logging.DEBUG)
    sys.exit(asyncio.run(run(args.action)))
