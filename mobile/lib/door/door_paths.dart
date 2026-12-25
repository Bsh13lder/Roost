/// The phone relay's routes on the gateway (roost/gateway/routes/door.py).
const doorPath = '/api/door';
const doorDevicesPath = '/api/door/devices';

String doorDevicePath(String id) => '$doorDevicesPath/${Uri.encodeComponent(id)}';

/// How long a gateway being left gets to take this phone off its list.
const doorDropTimeout = Duration(seconds: 5);
