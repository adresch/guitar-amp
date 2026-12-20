// The song preset library: on this device, or on a Pocket amp server that has a database.
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import '../protocol/protocol.dart';
import 'cloud_api.dart';

/// A preset to add to the library.
class NewEntry {
  final Map<String, dynamic> preset;
  final String name, song, artist, notes, tips, origin, model;
  final List<({String title, String url})> sources;
  const NewEntry({
    required this.preset,
    required this.name,
    this.song = '',
    this.artist = '',
    this.notes = '',
    this.tips = '',
    this.origin = 'amp',
    this.model = '',
    this.sources = const [],
  });

  Map<String, dynamic> toJson() => {
        'preset': preset,
        'name': name,
        'song': song,
        'artist': artist,
        'notes': notes,
        'tips': tips,
        'origin': origin,
        'model': model,
        'sources': [for (final s in sources) {'title': s.title, 'url': s.url}],
      };
}

abstract class PresetLibrary {
  /// Where the presets live, for the screen ("on this device", "on the server").
  String get where;
  /// [query] matches the name, song, artist, notes and tips, and the name of any block in the chain
  /// (amps, pedals, cabs). [catalog] names the blocks; the server uses its own.
  Future<List<LibraryEntry>> list({String query = '', bool favorites = false, List<BlockDesc> catalog = const []});
  Future<LibraryEntry> add(NewEntry e);
  /// [changes] may hold name, song, artist, notes, tips, favorite and preset.
  Future<LibraryEntry> update(int id, Map<String, dynamic> changes);
  Future<void> delete(int id);
}

class ServerLibrary implements PresetLibrary {
  ServerLibrary(this.api);
  final CloudApi api;
  @override
  String get where => 'on the server';
  @override
  Future<List<LibraryEntry>> list({String query = '', bool favorites = false, List<BlockDesc> catalog = const []}) =>
      api.list(query: query, favorites: favorites);
  @override
  Future<LibraryEntry> add(NewEntry e) => api.add(e.toJson());
  @override
  Future<LibraryEntry> update(int id, Map<String, dynamic> changes) => api.update(id, changes);
  @override
  Future<void> delete(int id) => api.delete(id);
}

/// The library kept in the app's own storage (works offline, on every platform, web included).
class DeviceLibrary implements PresetLibrary {
  DeviceLibrary._();
  static final instance = DeviceLibrary._();
  static const _kEntries = 'library.v1', _kNextId = 'library.next_id';

  @override
  String get where => 'on this device';

  Future<List<Map<String, dynamic>>> _read() async {
    final raw = (await SharedPreferences.getInstance()).getString(_kEntries);
    if (raw == null) return [];
    try {
      return [for (final e in jsonDecode(raw) as List) (e as Map).cast<String, dynamic>()];
    } catch (_) {
      return [];
    }
  }

  Future<void> _write(List<Map<String, dynamic>> rows) async =>
      (await SharedPreferences.getInstance()).setString(_kEntries, jsonEncode(rows));

  @override
  Future<List<LibraryEntry>> list({String query = '', bool favorites = false, List<BlockDesc> catalog = const []}) async {
    final q = query.trim().toLowerCase();
    final blocks = {
      for (final b in catalog)
        if (q.isNotEmpty && (b.name.toLowerCase().contains(q) || b.key.toLowerCase().contains(q))) b.key,
    };
    bool usesBlock(Map<String, dynamic> r) =>
        ((r['preset'] as Map?)?['slots'] as List? ?? const []).whereType<Map>().any((s) => blocks.contains(s['block']));
    final rows = await _read();
    return [
      for (final r in rows.reversed)
        if ((!favorites || r['favorite'] == true) &&
            (q.isEmpty || '${r['name']} ${r['song']} ${r['artist']} ${r['notes']} ${r['tips']}'.toLowerCase().contains(q) || usesBlock(r)))
          LibraryEntry.fromJson(r),
    ];
  }

  @override
  Future<LibraryEntry> add(NewEntry e) async {
    final p = await SharedPreferences.getInstance();
    final id = p.getInt(_kNextId) ?? 1;
    await p.setInt(_kNextId, id + 1);
    final now = DateTime.now().toIso8601String();
    final row = {...e.toJson(), 'id': id, 'favorite': false, 'created_at': now, 'updated_at': now};
    await _write([...await _read(), row]);
    return LibraryEntry.fromJson(row);
  }

  @override
  Future<LibraryEntry> update(int id, Map<String, dynamic> changes) async {
    final rows = await _read();
    final i = rows.indexWhere((r) => r['id'] == id);
    if (i < 0) throw CloudError('This preset is no longer in the library');
    const editable = {'name', 'song', 'artist', 'notes', 'tips', 'favorite', 'preset'};
    rows[i] = {
      ...rows[i],
      for (final e in changes.entries)
        if (editable.contains(e.key)) e.key: e.value,
      'updated_at': DateTime.now().toIso8601String(),
    };
    await _write(rows);
    return LibraryEntry.fromJson(rows[i]);
  }

  @override
  Future<void> delete(int id) async {
    final rows = await _read();
    rows.removeWhere((r) => r['id'] == id);
    await _write(rows);
  }
}

/// The library in use: the server's if one with a database is set up, otherwise this device's.
/// Throws a [CloudError] when a server is set up but can't be reached, so presets don't silently
/// land in a different place.
Future<PresetLibrary> activeLibrary() async {
  final api = CloudApi.instance;
  await api.load();
  if (!api.configured) return DeviceLibrary.instance;
  try {
    final h = await api.health();
    return h.database ? ServerLibrary(api) : DeviceLibrary.instance;
  } on CloudError {
    // A web app loaded from somewhere that isn't a Pocket amp server: nothing to fall back from.
    if (!api.explicit) return DeviceLibrary.instance;
    rethrow;
  }
}
