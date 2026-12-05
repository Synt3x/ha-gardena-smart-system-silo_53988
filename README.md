<img src="custom_components/gardena_sileno_local/brand/icon.png" alt="" width="96" align="right">

# GARDENA SILENO local (gen 1) for Home Assistant

Control a **GARDENA smart SILENO city/life with LONA (model 53988)** from Home
Assistant, straight through your GARDENA smart Gateway.

- **Local only.** No GARDENA account, no cloud, no API keys.
- **Instant.** The gateway pushes changes, so Home Assistant sees them within a second.
- **Made for this mower.** Start in a named zone, follow it on the map, and put it
  away for the winter without false alarms.

> [!WARNING]
> **This is a beta, and the mower has blades.** Stay near it the first time you
> use each command.
>
> - It was written with an AI assistant (Claude), by reverse-engineering the
>   gateway. No one has reviewed the code line by line.
> - It has been tested on **one** mower.
> - The **Dock** button's default command (*park until next schedule*) has **not
>   been tried on a real mower yet**. *Park until further notice* has, and you can
>   [make Dock use that](#settings).
>
> [What is verified and what isn't](docs/verified.md). Not affiliated with GARDENA
> or Husqvarna.

## Contents

- [Requirements](#requirements)
- [Install](#install)
- [What you get](#what-you-get)
- [Settings](#settings)
- [Zones](#zones)
- [Winter mode](#winter-mode)
- [Troubleshooting](#troubleshooting)
- [Security and privacy](#security-and-privacy)
- [More](#more)
- [Sources and credits](#sources-and-credits)

## Requirements

| You need | Details |
|---|---|
| A smart SILENO city/life with LONA | **Model 53988** only. Setup refuses every other SILENO model, gen 1 or gen 2. |
| A GARDENA smart Gateway | Tested with firmware **10.12.2**. |
| Home Assistant 2025.1 or newer | With [HACS](https://hacs.xyz/docs/use/) for the easy install. |

Different setup and it doesn't work? Please
[open an issue](https://github.com/Synt3x/ha-gardena-smart-system-silo_53988/issues/new/choose).

## Install

### 1. Find the gateway's address and password

- **IP address:** look in your router's list of connected devices. Give the
  gateway a fixed address there (a DHCP reservation), so it doesn't move.
- **Password:** turn the gateway over. The password is the **first 8 characters
  of the ID** on the label: `ID: 1a2b3c4d-xxxx-…` → `1a2b3c4d`. It only contains
  `0`–`9` and `a`–`f`. The 8-digit number on the white sticker is the HomeKit
  code, not the password.

### 2. Download the integration

[![Open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Synt3x&repository=ha-gardena-smart-system-silo_53988&category=integration)

Click **Download**, then **restart Home Assistant**.

<details>
<summary>Without the button, or without HACS</summary>

**HACS by hand:** ⋮ → **Custom repositories** → add
`https://github.com/Synt3x/ha-gardena-smart-system-silo_53988` as type
**Integration** → search for **GARDENA SILENO local (gen 1)** → **Download** →
restart Home Assistant.

**Without HACS:** download this repository as a ZIP, copy
`custom_components/gardena_sileno_local` into `config/custom_components/`, and
restart Home Assistant.

</details>

### 3. Add the mower

[![Add the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gardena_sileno_local)

Or go to **Settings → Devices & services → Add integration** → **GARDENA SILENO
local (gen 1)**.

Enter the IP address and password, and leave the port at 8443.

The gateway's local API is off when it leaves the factory. If it's still off, the
wizard offers to **turn it on for you**. If that fails, you can
[turn it on by hand](docs/manual-setup.md).

## What you get

One device for the mower. Put the mower card, the **Start zone** selector and
the sensors you want on a dashboard.

| | |
|---|---|
| **Lawn mower** | Home Assistant's mower card. **Start** mows for a set time (3 hours by default) from the selected start zone. **Dock** sends it home; by default it mows again at the next scheduled time. |
| **Start zone** | *Automatic*, or one of your four [zones](#zones). |
| **Position** | Live marker on the map, about every 3 seconds while the mower is out. |
| **Status, Battery, Charging** | What the mower is doing, in the app's wording. |
| **Problem** | On only while the mower needs help. |
| **Next start, Mowing ends, Schedule** | When it mows next, when a timed run finishes, and the weekly schedule. |
| **Cutting time, Collisions** | Lifetime counters. |
| **Winter mode** | A switch for when the mower is put away. See [Winter mode](#winter-mode). |

Plus park buttons, diagnostic sensors, and actions for automations
(`start_mowing_for` with a duration and zone). The full list is in
[Entities and services](docs/entities.md).

## Settings

**Settings → Devices & services → GARDENA SILENO local → Configure**

| Setting | Choices |
|---|---|
| What Dock does | **Go home, mow again at the next scheduled time** (default), or **go home and stay parked until started again** |
| Mowing time for Start | Minutes, 180 by default |
| Zone 1–4 | A name and a start distance, see [Zones](#zones) |

New IP address or password? Choose **⋮ → Reconfigure** instead of removing the
integration.

## Zones

A zone is a **start point along the guide wire**. The GARDENA app keeps its zone
names in the cloud, which this integration never talks to, so you enter them once
under **Configure**:

1. Start the zone from the GARDENA app.
2. Read the **Start distance** sensor in Home Assistant, for example 45 m.
3. Enter the zone's name and that distance.

A zone without a distance falls back to the mower's own start area with the same
number (1–3). **Automatic** lets the mower choose, like *According to starting
points* in the app.

## Winter mode

Turn on the **Winter mode** switch when you put the mower away. While the mower is
offline, Home Assistant then shows:

| Entity | Shows |
|---|---|
| Mower | *Docked* |
| Status | *Winter storage* |
| Problem, Charging | Off |
| Battery, Next start, Mowing ends | *Unknown*, since the last values would be wrong |
| Counters, schedule, position | The last known value |
| Mower online | *Disconnected*, which is the truth |

- **Unplugging the gateway too?** Turn winter mode on **first**. Home Assistant can
  then restart without the gateway all winter.
- **Winter mode changes nothing while the mower is online**, so real problems still
  show.
- **In spring**, power up the gateway and the mower. Winter mode switches itself
  off when the mower drives out, so it can't hide a missing mower all summer.

## Troubleshooting

| Problem | What to do |
|---|---|
| The integration isn't in the list | Restart Home Assistant after downloading, then hard-reload the page (Ctrl+F5). |
| *Nothing answers at that address* | Check the IP address and that the gateway has power. If Home Assistant is on another network or VLAN, allow it to reach ports 443 and **8443** on the gateway. |
| *Wrong password* | Only `0`–`9` and `a`–`f` are possible. `1` and `f` look alike on the label. |
| *The local API doesn't answer yet* | Wait a minute and try again. If it keeps failing, check that nothing blocks port 8443 between Home Assistant and the gateway. |
| Entities are *Unavailable* | The gateway can't reach the mower: check that it's switched on. Put away for the season? Use [Winter mode](#winter-mode). A second of *Unavailable* during a restart is normal. |
| The integration keeps retrying | The gateway is off, has lost its local API (factory reset), or doesn't list the mower yet. After a power cut, give it a few minutes. Otherwise try **⋮ → Reconfigure**. |
| *Next start* is *Unknown* | The mower is mowing, or parked until further notice. |
| A value hasn't changed in a long time | It may simply be the same. **Last contact** shows when the mower last reported. |
| The map has no mower | Add the **Position** entity to a map card. The marker updates while the mower is out; at the station it stays put. |
| Collisions keep going up | That's normal, see below. |
| Something else | [Open an issue](https://github.com/Synt3x/ha-gardena-smart-system-silo_53988/issues/new/choose) and attach **⋮ → Download diagnostics**. Password, address, serial number and position are removed from it. |

For a detailed log: **⋮ → Enable debug logging**, reproduce the problem, then turn
it off again to download the log.

**Why does a LONA mower still bump into things?** LONA is satellite positioning
for tracking and zones, not obstacle detection. The mower drives until it touches
something, then turns. The mower this was built on logs about 20 collisions per
mowing hour. A **sudden** rise can mean a new obstacle, or that it's stuck.

**Updating and removing.** HACS offers updates under **Settings → Updates**;
install and restart. To remove the integration, delete it under **Devices &
services**, remove it in HACS and restart. The gateway's local API stays on until
you [turn it off](docs/manual-setup.md#turn-it-off-again).

## Security and privacy

- **All traffic stays on your network.** The integration sends nothing to the
  internet.
- While the local API is on, **anyone on your network who knows the password can
  control your GARDENA devices.** Never expose the gateway's ports 8443 or 443 to
  the internet.
- **The gateway's certificate is self-signed and isn't verified.** Someone already
  inside your network could pretend to be the gateway and capture the password.
  Use a network you trust.
- The mower's position shows where you live. Home Assistant keeps it in its
  history, like any device tracker.
- GARDENA puts the local API under *Advanced* on the gateway, with a warning that
  such settings may affect the warranty.

## More

- [Entities and services](docs/entities.md)
- [What is verified and what isn't](docs/verified.md)
- [Turn the local API on or off by hand](docs/manual-setup.md)
- [Technical notes and the protocol](docs/technical.md), including how to help
  decode the rest
- [For developers](docs/development.md) · [Decisions](docs/decisions.md) ·
  [Changelog](CHANGELOG.md) ·
  [Plans and known issues](https://github.com/Synt3x/ha-gardena-smart-system-silo_53988/issues)

## Sources and credits

- GARDENA's official local API library and model schemas (LGPL-3.0):
  [gardena-smart-local-api](https://github.com/cloudless-garden/gardena-smart-local-api)
- Password rule, port and the local/cloud approach:
  [ha-gardena-smart-system](https://github.com/kayloehmann/ha-gardena-smart-system)
- Husqvarna Automower error numbering:
  [aioautomower](https://github.com/Thomas55555/aioautomower)
- [GARDENA smart Gateway open-source components](https://github.com/husqvarnagroup/smart-garden-gateway-public),
  the SILENO city operator's manual and GARDENA's product pages

This integration contains no code from these projects. The protocol was
reimplemented from their documentation, schema files and observed behaviour.

[MIT license](LICENSE)
