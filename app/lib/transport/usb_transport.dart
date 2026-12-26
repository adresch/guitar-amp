// The amp over its USB serial port (the Daisy's USB-C). Web: Chrome/Edge Web Serial. Android,
// macOS, Windows and Linux: usb_transport_io.dart. iOS: not available (UsbTransport.supported is false).
export 'usb_transport_stub.dart'
    if (dart.library.js_interop) 'usb_transport_web.dart'
    if (dart.library.io) 'usb_transport_io.dart';
