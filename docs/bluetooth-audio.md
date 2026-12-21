# Bluetooth and audio recovery

## Findings

* BlueZ discovery sessions belong to the requesting D-Bus client. Stopping
  discovery or dropping that client may remove temporary unpaired Device1
  objects. The previous scan worker stopped/closed its session before Pair,
  and the UI replaced its entire list with the next snapshot. See the upstream
  [Adapter API](https://github.com/bluez/bluez/blob/master/doc/org.bluez.Adapter.rst)
  and [Device API](https://github.com/bluez/bluez/blob/master/doc/org.bluez.Device.rst).
  The appliance now retains the session during scan-to-pair handoff; bounded
  recent unpaired results remain selectable and are rediscovered if necessary.
  Paired/connected state is always taken from BlueZ, not the cache.
* Agent cancellation must terminate the in-flight call even if BlueZ never
  returns a Pair result. The application rejects stale prompt IDs, validates
  the sender and target object, explicitly cancels remote work, and bounds
  both the operation and its cancellation. Power-off runs after cancellation.
* The old system-mode PulseAudio warnings were not evidence of a pairing
  failure. Upstream [system-wide documentation](https://www.freedesktop.org/projects/pulseaudio/Documentation/User/SystemWide/)
  explicitly notes that disabling module loading breaks Bluetooth hotplug.
  A dedicated non-root daemon runs as pulse, retaining hotplug; local clients
  authenticate through UNIX peer credentials and pulse-access group membership,
  not a missing cookie. The private daemon runtime directory is separate from
  the group-authenticated socket, since PulseAudio sets the runtime path to mode
  0700 outside system mode. No anonymous or network access is enabled. The packaged
  UPower service supplies the omitted D-Bus interface. Exactly one Bluetooth
  discovery module registers the native headset backend.
* BlueZ's [advertisement monitor implementation](https://github.com/bluez/bluez/blob/master/src/adv_monitor.c)
  logs the unexpected NULL manager and returns; the message alone does not
  establish a manager crash. Do not mask it or disable controller capabilities.
  The serialized discovery/pair/power transitions reduce unnecessary races,
  but a daemon/driver defect may require an updated BlueZ/kernel/firmware.

## Verification

The sanitized fake BlueZ service models disappearing temporary devices,
same-client discovery ownership, stale prompts, agent cancellation without
a Pair reply, power-off and reconnection. The Debian CI job separately runs a
real PulseAudio null sink and checks authorized group access, denied foreign
users and volume control. Neither substitutes for over-the-air testing.

On the target:

```sh
journalctl -b -u bluetooth.service -u hlmo-audio.service -u hlmo-tv.service --no-pager
bluetoothctl show
bluetoothctl devices
pactl info
pactl list cards short
```

Test a keyboard/remote and A2DP headset separately: scan, wait beyond one
scan interval, pair, reject/cancel a prompt, retry, disconnect/reconnect,
toggle power during pairing, and reconnect after reboot. If hardware still
fails, record the accessory model, adapter chipset, BlueZ version and
the above logs after the failed operation.
