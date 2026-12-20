// The user's own Claude API key and model choice. The key stays on this device: the system keychain
// on phones and computers, encrypted browser storage on the web. It is only ever sent to Anthropic.
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'claude_generator.dart';

class ClaudeSettings extends ChangeNotifier {
  ClaudeSettings._();
  static final instance = ClaudeSettings._();

  static const _kKey = 'claude.api_key', _kModel = 'claude.model';
  // The file-based macOS keychain needs no Keychain Sharing entitlement (or signing team) in the app.
  static const _store = FlutterSecureStorage(mOptions: MacOsOptions(usesDataProtectionKeychain: false));

  String apiKey = '';
  String model = defaultClaudeModel;
  bool _loaded = false;

  bool get configured => apiKey.isNotEmpty;

  Future<void> load() async {
    if (_loaded) return;
    try {
      apiKey = await _store.read(key: _kKey) ?? '';
    } catch (_) {
      apiKey = ''; // an unreadable keychain entry: ask for the key again
    }
    final p = await SharedPreferences.getInstance();
    final m = p.getString(_kModel);
    model = claudeModels.any((x) => x.id == m) ? m! : defaultClaudeModel;
    _loaded = true;
    notifyListeners();
  }

  Future<void> save({required String key, required String newModel}) async {
    apiKey = key.trim();
    model = newModel;
    if (apiKey.isEmpty) {
      await _store.delete(key: _kKey);
    } else {
      await _store.write(key: _kKey, value: apiKey);
    }
    await (await SharedPreferences.getInstance()).setString(_kModel, model);
    notifyListeners();
  }
}
