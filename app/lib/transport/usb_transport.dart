// The amp over its USB serial port (the Daisy's micro-USB). Web: Chrome/Edge Web Serial.
// Other platforms: not available yet (UsbTransport.supported is false).
export 'usb_transport_stub.dart' if (dart.library.js_interop) 'usb_transport_web.dart';
