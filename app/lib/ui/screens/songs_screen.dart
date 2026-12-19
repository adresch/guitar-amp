// Songs: ask Claude (through the Pocket amp server) for a preset that sounds like a song, and keep
// presets in the server's library to send to the amp later.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../client/amp_client.dart';
import '../../cloud/cloud_api.dart';
import '../../cloud/preset_json.dart';
import '../../protocol/protocol.dart';
import '../common.dart';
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
  final song = TextEditingController(), artist = TextEditingController();
  final guitar = TextEditingController(), wish = TextEditingController();
  bool more = false, generating = false, loading = false, favorites = false;
  String query = '';
  String? listError;
  ServerHealth? health;
  List<LibraryEntry> entries = [];

  @override
  void initState() {
    super.initState();
    api.load().then((_) => _refresh());
  }

  @override
  void dispose() {
    for (final c in [song, artist, guitar, wish]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _refresh() async {
    if (!api.configured) {
      if (mounted) setState(() {});
      return;
    }
    setState(() => loading = true);
    try {
      health ??= await api.health();
      final list = await api.list(query: query, favorites: favorites);
      if (!mounted) return;
      setState(() {
        entries = list;
        listError = null;
      });
    } catch (e) {
      if (mounted) setState(() => listError = e.toString());
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void _snack(String text) {
    ScaffoldMessenger.of(context)
      ..clearSnackBars()
      ..showSnackBar(SnackBar(content: Text(text), behavior: SnackBarBehavior.floating));
  }

  Future<void> _generate() async {
    if (song.text.trim().isEmpty || generating) return;
    FocusScope.of(context).unfocus();
    setState(() => generating = true);
    try {
      final e = await api.generate(song: song.text.trim(), artist: artist.text.trim(), guitar: guitar.text.trim(), notes: wish.text.trim());
      if (!mounted) return;
      song.clear();
      artist.clear();
      wish.clear();
      await _refresh();
      if (mounted) await _open(e);
    } catch (e) {
      if (mounted) _snack(e.toString());
    } finally {
      if (mounted) setState(() => generating = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    return ListenableBuilder(
      listenable: api,
      builder: (context, _) => RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 24), children: [
          Row(children: [
            const Text('Songs', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
            const Spacer(),
            if (api.configured)
              IconButton(
                tooltip: 'Save the current sound to the library',
                onPressed: c.edit == null ? null : () => _saveCurrent(context),
                icon: const Icon(Icons.cloud_upload_outlined),
              ),
            IconButton(tooltip: 'Server', onPressed: () => _settings(context), icon: const Icon(Icons.dns_outlined)),
          ]),
          const SizedBox(height: 4),
          if (!api.configured) _setupCard(context, c) else ...[
            if (health != null && (!health!.claude || !health!.database)) _warning(health!),
            _generateCard(context, c),
            const SizedBox(height: 20),
            _libraryHeader(),
            const SizedBox(height: 8),
            if (listError != null)
              Padding(padding: const EdgeInsets.all(16), child: Text(listError!, style: const TextStyle(color: Palette.muted)))
            else if (loading && entries.isEmpty)
              const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))
            else if (entries.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text('No presets yet. Generate one from a song above, or save the amp\'s current sound.',
                    textAlign: TextAlign.center, style: TextStyle(color: Palette.muted)),
              )
            else
              for (final e in entries) _tile(context, c, e),
          ],
        ]),
      ),
    );
  }

  Widget _setupCard(BuildContext context, AmpClient c) => Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(14)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Connect to your Pocket amp server', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16)),
          const SizedBox(height: 8),
          const Text('Song presets are made by Claude on your server, which also keeps the preset library. '
              'Enter its address, for example https://192.168.1.20:8443.',
              style: TextStyle(color: Palette.muted)),
          const SizedBox(height: 12),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black),
            onPressed: () => _settings(context),
            child: const Text('Set up'),
          ),
        ]),
      );

  Widget _warning(ServerHealth h) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: const Color(0xFF3A2A14), borderRadius: BorderRadius.circular(12)),
        child: Row(children: [
          const Icon(Icons.warning_amber, color: Color(0xFFE0A54A)),
          const SizedBox(width: 10),
          Expanded(
            child: Text([
              if (!h.claude) 'The server has no Anthropic API key, so it can\'t generate presets.',
              if (!h.database) 'The server can\'t reach its database.',
            ].join(' ')),
          ),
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
          if (generating)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('Researching the gear can take a minute or two.',
                  textAlign: TextAlign.center, style: TextStyle(color: Palette.faint, fontSize: 12)),
            ),
        ]),
      );

  Widget _libraryHeader() => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('LIBRARY', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
        const SizedBox(height: 10),
        TextField(
          decoration: InputDecoration(
            hintText: 'Search songs, artists or names',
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
            Icon(e.generated ? Icons.auto_awesome : Icons.memory, color: Palette.faint, size: 16),
          ]),
          onTap: () => _open(e),
        ),
      ),
    );
  }

  // ------------------------------------------------------------------ details
  Future<void> _open(LibraryEntry e) async {
    final c = AmpScope.of(context);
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
        await _sendToAmp(e);
      case 'favorite':
        await runAction(context, () async {
          await api.update(e.id, {'favorite': !e.favorite});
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
          await api.update(e.id, {'name': name, 'preset': {...e.preset, 'name': name}});
          await _refresh();
        });
      case 'delete':
        final ok = await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text('Delete “${e.name}”?'),
            content: const Text('It is removed from the server\'s library. Presets already on the amp stay.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
              FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
            ],
          ),
        );
        if (ok != true || !mounted) return;
        await runAction(context, () async {
          await api.delete(e.id);
          await _refresh();
        });
    }
  }

  Future<void> _sendToAmp(LibraryEntry e) async {
    final c = AmpScope.of(context);
    final conv = presetFromJson(e.preset, c);
    if (conv.preset.slots.every((s) => s.isEmpty)) {
      _snack('This amp has none of the preset\'s blocks.');
      return;
    }
    // Default to the first empty ("Init") slot, else the current one.
    var target = List.generate(presetCount, (i) => i).firstWhere((i) => c.presets[i]?.name == 'Init', orElse: () => c.current);
    final slot = await showDialog<int>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: Text('Load “${conv.preset.name}”'),
          content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            DropdownButtonFormField<int>(
              initialValue: target,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Into preset slot'),
              items: [
                for (var i = 0; i < presetCount; i++)
                  DropdownMenuItem(value: i, child: Text('${presetNumber(i)}  ${c.presets[i]?.name ?? ''}', overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (v) => setState(() => target = v ?? target),
            ),
            const SizedBox(height: 12),
            Text(
              [
                if (c.presets[target]?.name != 'Init') 'This replaces “${c.presets[target]?.name}” on the amp.',
                if (c.dirty) 'Unsaved edits to the current sound are lost.',
              ].join(' '),
              style: const TextStyle(color: Palette.muted, fontSize: 13),
            ),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            FilledButton(onPressed: () => Navigator.pop(ctx, target), child: const Text('Load')),
          ],
        ),
      ),
    );
    if (slot == null || !mounted) return;
    var ok = false;
    await runAction(context, () async {
      await c.writePreset(slot, conv.preset);
      ok = true;
    });
    if (!ok || !mounted) return;
    _snack(conv.skipped.isEmpty
        ? '“${conv.preset.name}” is on preset ${presetNumber(slot)}'
        : 'Loaded on ${presetNumber(slot)} without: ${conv.skipped.join(', ')} (not on this amp)');
    widget.onLoaded?.call();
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
      await api.add(preset: json, name: json['name'] as String, song: songC.text.trim(), artist: artistC.text.trim());
      await _refresh();
      if (mounted) _snack('Saved to the library');
    });
  }

  Future<void> _settings(BuildContext context) async {
    final url = TextEditingController(text: api.baseUrl.isEmpty ? api.defaultUrl : api.baseUrl);
    final tok = TextEditingController(text: api.token);
    String? status;
    var busy = false;
    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setState) => AlertDialog(
          title: const Text('Pocket amp server'),
          content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              controller: url,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(labelText: 'Address', hintText: 'https://192.168.1.20:8443'),
            ),
            TextField(
              controller: tok,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'API token (if the server has one)'),
            ),
            if (status != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(status!, style: const TextStyle(color: Palette.muted))),
          ]),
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
                      await api.configure(url.text, tok.text);
                      try {
                        final h = await api.check();
                        health = h;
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
          'CPU ${(e.cpu / 10).toStringAsFixed(0)} %',
          e.generated ? 'Generated${e.model.isNotEmpty ? ' by ${e.model}' : ''}' : 'Saved from the amp',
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
