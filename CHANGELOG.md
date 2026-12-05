# Changelog

## 0.7.2 (beta)

- docs: README contents as a plain list, one link per section

## 0.7.1 (beta)

- fix: Park until further notice icon (mdi:home-lock-outline doesn't exist)

## 0.7.0 (beta)

**New**
- **Charging** sensor: on while the mower charges.
- Diagnostics show the integration version and the main values already decoded
  (status, last error, battery, last contact), next to the raw state.

**Removed**
- Swedish. The integration is in English only.

**Changed**
- **Position** is shown on dashboards. Home Assistant marks integration trackers as
  diagnostic, which hid the mower's map marker.
- On new installs, *Latitude* / *Longitude* (the same as *Position*) and the
  mainboard, display and LONA bootloader versions are disabled by default.
  Existing installs keep theirs as they are.
- The *Schedule* sensor shows *None* instead of `none` when there is no schedule.
- Start zone labels (*Automatic*, *Zone 1*, *not set*) come from the translation
  files instead of being written into the code.

## 0.6.0 (beta)

**Breaking**
- **Only the smart SILENO city/life with LONA (model 53988) is supported.** Setup
  refuses other SILENO models, and an existing setup for one shows why. Two mowers
  on one gateway no longer get separate device names.

**Changed**
- An integration entry covers exactly the mower it was set up for. Another mower
  or device on the same gateway gets no entities and isn't in the diagnostics.

**Fixed**
- **Start zone**: two zones with the same name and distance showed as one choice,
  and the second could not be picked. They now show their zone number too.
- A gateway error that didn't say which command it was about could be blamed on
  an unrelated command that was running at the time. It's now only linked to a
  command when the error names the same device and setting; otherwise it is logged.
- While the gateway was unreachable during a run, *Continuous position reporting*
  logged a warning every 5 minutes. It now waits until the gateway is back.

## 0.5.0 (beta)

**New**
- **Winter mode**: a switch for a mower that's put away. It's no longer shown as
  *Unavailable* or as a problem, even if the gateway is unplugged too.
- The setup wizard can **turn on the gateway's local API** for you.
- Setup accepts a pasted web address, and the whole gateway ID as password.
- Explanations in the setup and settings forms.
- Clear error messages, in English and Swedish, when a command doesn't work.

**Changed**
- Settings: the common choices come first, and fields show their units.
- Two mowers on one gateway get different device names (the end of the serial number).

**Fixed**
- After a power cut, the integration could start without any entities and stay that
  way. It now keeps trying until the gateway reports the mower.
- A new password was refused if the gateway didn't report the mower at that moment.

**For developers**: automated tests, and validation on GitHub.

## 0.4.0

- Continuous position reporting, *Mowing ends*, zones 1–4, version sensors.
- More error texts. Entities that were always empty were removed.

## 0.3.x

- Zones from the app, automatic start, position sensors, *Last contact*, icon.

## 0.1.0

- First beta.
