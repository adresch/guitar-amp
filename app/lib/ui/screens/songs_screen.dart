// Songs: ask Claude for a preset that sounds like a song, with your own Claude API key, straight from
// the app; keep presets in a library on this device, or on your Pocket amp server if it has a database.
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../client/amp_client.dart';
import '../../cloud/claude_generator.dart';
import '../../cloud/claude_settings.dart';
import '../../cloud/cloud_api.dart';
import '../../cloud/library.dart';
import '../../cloud/preset_json.dart';
import '../../cloud/preset_rules.dart';
import '../../protocol/protocol.dart';
import '../../share/preset_share.dart';
import '../common.dart';
import '../preset_share_ui.dart';
import '../skins.dart';
import 'amp_screen.dart' show SkinThumb;

class SongsScreen extends StatefulWidget {
  const SongsScreen({super.key, this.onLoaded});
  /// Called after a preset was sent to the amp (the shell switches to the Amp page).
  final VoidCallback? onLoaded;
  @override
  State<SongsScreen> createState() => _SongsScreenState();
}

class _SongsScreenState extends State<SongsScreen> {
  final api = CloudApi.instance;
  final claude = ClaudeSettings.instance;
  final song = TextEditingController(), artist = TextEditingController();
  final guitar = TextEditingController(), wish = TextEditingController();
  bool more = false, generating = false, loading = false, favorites = false;
  String query = '';
  String? listError, serverNote;
  PresetLibrary library = DeviceLibrary.instance;
  List<LibraryEntry> entries = [];

  @override
  void initState() {
    super.initState();
    Future.wait([api.load(), claude.load()]).then((_) => _refresh());
  }

  @override
  void dispose() {
    for (final c in [song, artist, guitar, wish]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _refresh() async {
    if (!mounted) return;
    final catalog = AmpScope.of(context).catalog;
    setState(() => loading = true);
    try {
      final lib = await activeLibrary();
      final list = await lib.list(query: query, favorites: favorites, catalog: catalog);
      if (!mounted) return;
      setState(() {
        library = lib;
        entries = list;
        listError = null;
        serverNote = api.configured && api.explicit && lib is DeviceLibrary
            ? 'Your server has no database, so presets are kept on this device.'
            : null;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          entries = [];
          library = ServerLibrary(api);
          listError = '$e. Check the address in the settings, or clear it to keep presets on this device.';
        });
      }
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void _snack(String text) {
    ScaffoldMessenger.of(context)
      ..clearSnackBars()
      ..showSnackBar(SnackBar(content: Text(text), behavior: SnackBarBehavior.floating));
  }

  /// Adds to the library in use; if the server can't be reached, keeps the preset on this device
  /// rather than losing it.
  Future<LibraryEntry> _addToLibrary(NewEntry e) async {
    try {
      return await (await activeLibrary()).add(e);
    } on CloudError {
      final saved = await DeviceLibrary.instance.add(e);
      if (mounted) _snack('The server can\'t be reached: saved on this device instead.');
      return saved;
    }
  }

  Future<void> _generate() async {
    if (song.text.trim().isEmpty || generating) return;
    if (!claude.configured) return _settings(context);
    FocusScope.of(context).unfocus();
    final c = AmpScope.of(context);
    setState(() => generating = true);
    final gen = ClaudeGenerator(apiKey: claude.apiKey, model: claude.model, catalog: c.catalog);
    try {
      final r = await gen.generate(GenerationRequest(song: song.text.trim(), artist: artist.text.trim(), guitar: guitar.text.trim(), notes: wish.text.trim()));
      final saved = await _addToLibrary(NewEntry(
        preset: r.preset,
        name: '${r.preset['name']}',
        song: r.song,
        artist: r.artist,
        notes: r.notes,
        tips: r.tips,
        sources: r.sources,
        origin: 'ai',
        model: r.model,
      ));
      if (!mounted) return;
      song.clear();
      artist.clear();
      wish.clear();
      await _refresh();
      if (mounted) await _open(saved);
    } catch (e) {
      if (mounted) _snack(e.toString());
    } finally {
      gen.close();
      if (mounted) setState(() => generating = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    return ListenableBuilder(
      listenable: Listenable.merge([api, claude]),
      builder: (context, _) => RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 24), children: [
          Row(children: [
            const Text('Songs', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
            const Spacer(),
            IconButton(
              tooltip: 'Save the current sound to the library',
              onPressed: c.edit == null ? null : () => _saveCurrent(context),
              icon: const Icon(Icons.library_add_outlined),
            ),
            IconButton(tooltip: 'Claude and library settings', onPressed: () => _settings(context), icon: const Icon(Icons.settings_outlined)),
          ]),
          const SizedBox(height: 4),
          if (claude.configured) _generateCard(context, c) else _keyCard(context, c),
          if (serverNote != null) Padding(padding: const EdgeInsets.only(top: 12), child: _note(serverNote!)),
          const SizedBox(height: 20),
          _libraryHeader(),
          const SizedBox(height: 8),
          if (listError != null)
            Padding(padding: const EdgeInsets.all(16), child: Text(listError!, style: const TextStyle(color: Palette.muted)))
          else if (loading && entries.isEmpty)
            const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))
          else if (entries.isEmpty)
            Padding(
              padding: const EdgeInsets.all(24),
              child: Text(
                  claude.configured
                      ? 'No presets yet. Generate one from a song above, or save the amp\'s current sound.'
                      : 'No presets yet. Save the amp\'s current sound, or import a shared preset from the Presets list.',
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Palette.muted)),
            )
          else
            for (final e in entries) _tile(context, c, e),
        ]),
      ),
    );
  }

  Widget _keyCard(BuildContext context, AmpClient c) => Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(14)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(Icons.auto_awesome, color: c.accent, size: 20),
            const SizedBox(width: 8),
            const Expanded(child: Text('Presets from a song, made by Claude', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16))),
          ]),
          const SizedBox(height: 8),
          const Text(
              'Type a song and Claude works out the guitar tone and builds a preset for your amp. '
              'It uses your own Claude API key: create one in the Claude Console (platform.claude.com, API keys). '
              'Each preset costs a few cents on your Anthropic account.',
              style: TextStyle(color: Palette.muted)),
          const SizedBox(height: 12),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black),
            onPressed: () => _settings(context),
            child: const Text('Add your API key'),
          ),
        ]),
      );

  Widget _note(String text) => Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: const Color(0xFF3A2A14), borderRadius: BorderRadius.circular(12)),
        child: Row(children: [
          const Icon(Icons.info_outline, color: Color(0xFFE0A54A)),
          const SizedBox(width: 10),
          Expanded(child: Text(text)),
        ]),
      );

  Widget _generateCard(BuildContext context, AmpClient c) => Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(14)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Icon(Icons.auto_awesome, color: c.accent, size: 20),
            const SizedBox(width: 8),
            const Text('Preset from a song', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16)),
          ]),
          const SizedBox(height: 12),
          TextField(
            controller: song,
            enabled: !generating,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(labelText: 'Song', hintText: 'e.g. Sultans of Swing'),
          ),
          TextField(
            controller: artist,
            enabled: !generating,
            textInputAction: more ? TextInputAction.next : TextInputAction.done,
            onSubmitted: (_) => more ? null : _generate(),
            decoration: const InputDecoration(labelText: 'Artist (optional)'),
          ),
          if (more) ...[
            TextField(
              controller: guitar,
              enabled: !generating,
              decoration: const InputDecoration(labelText: 'Your guitar (optional)', hintText: 'e.g. Telecaster, single coils'),
            ),
            TextField(
              controller: wish,
              enabled: !generating,
              decoration: const InputDecoration(labelText: 'Anything else (optional)', hintText: 'e.g. the solo tone, less gain'),
            ),
          ],
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
              onPressed: generating ? null : () => setState(() => more = !more),
              child: Text(more ? 'Fewer options' : 'More options'),
            ),
          ),
          FilledButton.icon(
            style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black, minimumSize: const Size(0, 48)),
            onPressed: generating ? null : _generate,
            icon: generating
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.auto_awesome),
            label: Text(generating ? 'Claude is working out the tone…' : 'Generate preset'),
          ),
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
                generating
                    ? 'Researching the gear can take a minute or two. Keep the app open.'
                    : 'With ${claudeModels.firstWhere((m) => m.id == claude.model).name}, on your API key',
                textAlign: TextAlign.center,
                style: const TextStyle(color: Palette.faint, fontSize: 12)),
          ),
        ]),
      );

  Widget _libraryHeader() => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('LIBRARY · ${library.where.toUpperCase()}',
            style: const TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
        const SizedBox(height: 10),
        TextField(
          decoration: InputDecoration(
            hintText: 'Search songs, artists, notes or amps',
            prefixIcon: const Icon(Icons.search),
            filled: true,
            fillColor: Palette.card,
            border: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide.none),
          ),
          onSubmitted: (v) {
            query = v.trim();
            _refresh();
          },
          onChanged: (v) {
            if (v.isEmpty && query.isNotEmpty) {
              query = '';
              _refresh();
            }
          },
        ),
        const SizedBox(height: 8),
        Row(children: [
          ChoiceChip(label: const Text('All'), selected: !favorites, onSelected: (_) {
            setState(() => favorites = false);
            _refresh();
          }),
          const SizedBox(width: 8),
          ChoiceChip(label: const Text('Favorites'), selected: favorites, onSelected: (_) {
            setState(() => favorites = true);
            _refresh();
          }),
        ]),
      ]);

  Widget _tile(BuildContext context, AmpClient c, LibraryEntry e) {
    final ampKey = (e.preset['slots'] as List? ?? const [])
        .whereType<Map>()
        .map((s) => '${s['block']}')
        .firstWhere((k) => k.startsWith('amp.'), orElse: () => '');
    final amp = c.catalog.where((b) => b.key == ampKey).firstOrNull;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        color: Palette.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          leading: SkinThumb(skin: skinFor(amp?.key, amp?.name ?? '')),
          title: Text(e.name, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(
              [
                // The song is usually the preset's name already: show it only when it adds something.
                if (e.song.isNotEmpty && e.song.toLowerCase() != e.name.toLowerCase()) e.song,
                if (e.artist.isNotEmpty) e.artist,
                amp?.name ?? 'No amp',
              ].join(' · '),
              maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Palette.muted, fontSize: 12)),
          trailing: Row(mainAxisSize: MainAxisSize.min, children: [
            if (e.favorite) Icon(Icons.star, color: c.accent, size: 18),
            const SizedBox(width: 4),
            Icon(_originIcon(e.origin), color: Palette.faint, size: 16),
          ]),
          onTap: () => _open(e),
        ),
      ),
    );
  }

  // ------------------------------------------------------------------ details
  Future<void> _open(LibraryEntry e) async {
    final c = AmpScope.of(context);
    final lib = library;
    final action = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Palette.card,
      builder: (ctx) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.75,
        maxChildSize: 0.95,
        builder: (ctx, scroll) => _Details(entry: e, client: c, scroll: scroll),
      ),
    );
    if (!mounted || action == null) return;
    switch (action) {
      case 'load':
        if (await loadPresetIntoAmp(context, presetFromJson(e.preset, c))) widget.onLoaded?.call();
      case 'share':
        await showShareSheet(context, exportJson(e.preset, c, song: e.song, artist: e.artist));
      case 'favorite':
        await runAction(context, () async {
          await lib.update(e.id, {'favorite': !e.favorite});
          await _refresh();
        });
      case 'rename':
        final ctl = TextEditingController(text: e.name);
        final name = await showDialog<String>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: const Text('Rename'),
            content: TextField(controller: ctl, autofocus: true, maxLength: 23),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
              FilledButton(onPressed: () => Navigator.pop(ctx, ctl.text.trim()), child: const Text('Rename')),
            ],
          ),
        );
        if (name == null || name.isEmpty || !mounted) return;
        await runAction(context, () async {
          await lib.update(e.id, {'name': name, 'preset': {...e.preset, 'name': name}});
          await _refresh();
        });
      case 'delete':
        final ok = await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text('Delete “${e.name}”?'),
            content: Text('It is removed from the library ${lib.where}. Presets already on the amp stay.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
              FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
            ],
          ),
        );
        if (ok != true || !mounted) return;
        await runAction(context, () async {
          await lib.delete(e.id);
          await _refresh();
        });
    }
  }

  Future<void> _saveCurrent(BuildContext context) async {
    final c = AmpScope.of(context);
    final edit = c.edit;
    if (edit == null) return;
    final name = TextEditingController(text: edit.name), songC = TextEditingController(), artistC = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Save the current sound'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(controller: name, maxLength: 23, decoration: const InputDecoration(labelText: 'Name')),
          TextField(controller: songC, decoration: const InputDecoration(labelText: 'Song (optional)')),
          TextField(controller: artistC, decoration: const InputDecoration(labelText: 'Artist (optional)')),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final json = presetToJson(edit, c)..['name'] = name.text.trim().isEmpty ? edit.name : name.text.trim();
    await runAction(this.context, () async {
      await _addToLibrary(NewEntry(preset: json, name: json['name'] as String, song: songC.text.trim(), artist: artistC.text.trim()));
      await _refresh();
      if (mounted) _snack('Saved to the library');
    });
  }

  Future<void> _settings(BuildContext context) async {
    final key = TextEditingController(text: claude.apiKey);
    var model = claude.model;
    final url = TextEditingController(text: api.explicit ? api.baseUrl : '');
    final tok = TextEditingController(text: api.token);
    String? status;
    var busy = false, showKey = false;
    Widget heading(String t) => Padding(
          padding: const EdgeInsets.only(top: 4, bottom: 4),
          child: Text(t, style: const TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
        );
    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('Songs settings'),
          content: SizedBox(
            width: 460,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                heading('CLAUDE'),
                TextField(
                  controller: key,
                  obscureText: !showKey,
                  autocorrect: false,
                  enableSuggestions: false,
                  decoration: InputDecoration(
                    labelText: 'Your Claude API key',
                    hintText: 'sk-ant-…',
                    suffixIcon: IconButton(
                      tooltip: showKey ? 'Hide' : 'Show',
                      onPressed: () => setState(() => showKey = !showKey),
                      icon: Icon(showKey ? Icons.visibility_off : Icons.visibility),
                    ),
                  ),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  initialValue: model,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Model'),
                  items: [
                    for (final m in claudeModels)
                      DropdownMenuItem(value: m.id, child: Text('${m.name} · ${m.note}', overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => setState(() => model = v ?? model),
                ),
                const SizedBox(height: 8),
                Text(
                    'Create a key in the Claude Console (platform.claude.com, API keys). Usage is billed to that account. '
                    'The key stays on this device and is only sent to Anthropic.'
                    '${kIsWeb ? ' In a browser, scripts on this page could read it: use it only on your own devices.' : ''}',
                    style: const TextStyle(color: Palette.muted, fontSize: 12)),
                const SizedBox(height: 20),
                heading('LIBRARY SERVER (OPTIONAL)'),
                TextField(
                  controller: url,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(labelText: 'Server address', hintText: 'https://192.168.1.20:8443'),
                ),
                TextField(
                  controller: tok,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: 'Server token, if it has one'),
                ),
                const SizedBox(height: 8),
                const Text('A Pocket amp server with a database keeps one library for all your devices. '
                    'Leave it empty to keep presets on this device.',
                    style: TextStyle(color: Palette.muted, fontSize: 12)),
                if (status != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(status!, style: const TextStyle(color: Color(0xFFE0A54A)))),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(
              onPressed: busy
                  ? null
                  : () async {
                      setState(() {
                        busy = true;
                        status = 'Checking…';
                      });
                      try {
                        final k = key.text.trim();
                        if (k.isNotEmpty && k != claude.apiKey) await checkClaudeKey(k);
                        await claude.save(key: k, newModel: model);
                        if (url.text.trim().isNotEmpty || api.explicit) {
                          await api.configure(url.text, tok.text);
                          if (api.explicit) await api.check();
                        }
                        if (ctx.mounted) Navigator.pop(ctx);
                      } catch (e) {
                        setState(() => status = e.toString());
                      } finally {
                        if (ctx.mounted) setState(() => busy = false);
                      }
                    },
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (mounted) _refresh();
  }
}

IconData _originIcon(String origin) => switch (origin) {
      'ai' => Icons.auto_awesome,
      'shared' => Icons.call_received,
      _ => Icons.memory,
    };

String _originLabel(LibraryEntry e) => switch (e.origin) {
      'ai' => 'Generated${e.model.isNotEmpty ? ' by ${e.model}' : ''}',
      'shared' => 'Imported',
      _ => 'Saved from the amp',
    };

class _Details extends StatelessWidget {
  const _Details({required this.entry, required this.client, required this.scroll});
  final LibraryEntry entry;
  final AmpClient client;
  final ScrollController scroll;

  @override
  Widget build(BuildContext context) {
    final e = entry, c = client;
    final byKey = {for (final b in c.catalog) b.key: b};
    final slots = (e.preset['slots'] as List? ?? const []).whereType<Map>().toList();
    final tempo = (e.preset['tempo_bpm'] as num?)?.toDouble();
    Widget section(String title, String body) => Padding(
          padding: const EdgeInsets.only(top: 16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: const TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
            const SizedBox(height: 6),
            Text(body, style: const TextStyle(height: 1.4)),
          ]),
        );
    return ListView(controller: scroll, padding: const EdgeInsets.fromLTRB(20, 12, 20, 24), children: [
      Center(
        child: Container(width: 36, height: 4, decoration: BoxDecoration(color: Palette.faint, borderRadius: BorderRadius.circular(2))),
      ),
      const SizedBox(height: 12),
      Text(e.name, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w600)),
      if (e.subtitle.isNotEmpty) Text(e.subtitle, style: const TextStyle(color: Palette.muted)),
      const SizedBox(height: 4),
      Text(
        [
          if (tempo != null) '${tempo.round()} BPM',
          'CPU ${(presetCpu(e.preset, c.catalog) / 10).toStringAsFixed(0)} %',
          _originLabel(e),
        ].join(' · '),
        style: const TextStyle(color: Palette.faint, fontSize: 12),
      ),
      const SizedBox(height: 16),
      for (final s in slots) _slot(byKey[s['block']], s),
      if (e.notes.isNotEmpty) section('WHY THESE SETTINGS', e.notes),
      if (e.tips.isNotEmpty) section('ON THE GUITAR', e.tips),
      if (e.sources.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('SOURCES', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
            for (final s in e.sources)
              InkWell(
                onTap: () {
                  Clipboard.setData(ClipboardData(text: s.url));
                  ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Link copied'), behavior: SnackBarBehavior.floating));
                },
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Text(s.title.isEmpty ? s.url : s.title,
                      maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Palette.muted, decoration: TextDecoration.underline)),
                ),
              ),
          ]),
        ),
      const SizedBox(height: 20),
      FilledButton.icon(
        style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black, minimumSize: const Size(0, 48)),
        onPressed: () => Navigator.pop(context, 'load'),
        icon: const Icon(Icons.download),
        label: const Text('Load to the amp'),
      ),
      const SizedBox(height: 8),
      Row(children: [
        Expanded(
          child: OutlinedButton.icon(
            onPressed: () => Navigator.pop(context, 'favorite'),
            icon: Icon(e.favorite ? Icons.star : Icons.star_border),
            label: Text(e.favorite ? 'Unfavorite' : 'Favorite'),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: OutlinedButton.icon(onPressed: () => Navigator.pop(context, 'rename'), icon: const Icon(Icons.edit_outlined), label: const Text('Rename')),
        ),
        const SizedBox(width: 8),
        IconButton(tooltip: 'Share', onPressed: () => Navigator.pop(context, 'share'), icon: const Icon(Icons.ios_share)),
        IconButton(tooltip: 'Delete', onPressed: () => Navigator.pop(context, 'delete'), icon: const Icon(Icons.delete_outline)),
      ]),
    ]);
  }

  Widget _slot(BlockDesc? d, Map s) {
    final params = (s['params'] as Map?) ?? const {};
    final enabled = s['enabled'] != false;
    final label = d == null
        ? '${s['block']} (not on this amp)'
        : [
            for (final p in d.params)
              if (!p.hidden && p.unit != Units.file && params[p.key] is num) '${p.name} ${p.format((params[p.key] as num).toDouble())}',
          ].join(' · ');
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(
          width: 10,
          height: 10,
          margin: const EdgeInsets.only(top: 5, right: 10),
          decoration: BoxDecoration(
            color: d == null ? Palette.faint : (enabled ? categoryColor(d.typeId) : Colors.transparent),
            border: Border.all(color: d == null ? Palette.faint : categoryColor(d.typeId), width: 1.5),
            shape: BoxShape.circle,
          ),
        ),
        Expanded(
          child: Text.rich(TextSpan(children: [
            TextSpan(text: d?.name ?? '${s['block']}', style: TextStyle(fontWeight: FontWeight.w600, color: enabled ? Palette.text : Palette.muted)),
            if (!enabled) const TextSpan(text: '  off', style: TextStyle(color: Palette.faint, fontSize: 12)),
            TextSpan(text: '\n$label', style: const TextStyle(color: Palette.muted, fontSize: 12)),
          ])),
        ),
      ]),
    );
  }
}
