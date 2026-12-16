// Remembers the last amp the app used over Bluetooth, and whether to connect to it on its own.
//
// The connect screen looks for that amp whenever it shows (app start, or the link dropped because the
// amp was switched off) and connects as soon as it sees it. Tapping Disconnect pauses this until an amp
// is connected by hand again or the app restarts, so the app doesn't jump straight back on.
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

class AutoConnect extends ChangeNotifier {
  AutoConnect._();
  static final instance = AutoConnect._();

  static const _kEnabled = 'autoConnect', _kId = 'lastAmpId', _kName = 'lastAmpName';

  /// Off until the user turns it on.
  bool enabled = false;
  String? lastId, lastName;

  /// The user tapped Disconnect (or an automatic try failed): don't connect on our own.
  bool paused = false;

  /// Web Bluetooth can only find a device through the browser's picker, after a tap.
  bool get supported => !kIsWeb;

  bool get shouldTry => supported && enabled && lastId != null && !paused;

  Future<void> load() async {
    try {
      final p = await SharedPreferences.getInstance();
      enabled = p.getBool(_kEnabled) ?? false;
      lastId = p.getString(_kId);
      lastName = p.getString(_kName);
    } catch (_) {
      // No storage (tests, unsupported platform): stay off.
    }
    notifyListeners();
  }

  Future<void> setEnabled(bool on) async {
    enabled = on;
    if (on) paused = false;
    notifyListeners();
    try {
      await (await SharedPreferences.getInstance()).setBool(_kEnabled, on);
    } catch (_) {}
  }

  Future<void> remember(String id, String name) async {
    paused = false;
    if (id == lastId && name == lastName) return;
    lastId = id;
    lastName = name;
    notifyListeners();
    try {
      final p = await SharedPreferences.getInstance();
      await p.setString(_kId, id);
      await p.setString(_kName, name);
    } catch (_) {}
  }

  void pause() {
    paused = true;
    notifyListeners();
  }
}
