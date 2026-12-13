import 'transport.dart';

class UsbTransport {
  static bool get supported => false;

  /// Asks the user for the amp's serial port. Null if cancelled or not supported.
  static Future<AmpTransport?> pick() async => null;
}
