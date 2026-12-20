import 'package:flutter/material.dart';

import '../../protocol/protocol.dart';
import '../common.dart';
import '../preset_share_ui.dart';
import '../skins.dart';
import 'amp_screen.dart';

class PresetsScreen extends StatefulWidget {
  const PresetsScreen({super.key, required this.onOpened});
  final VoidCallback onOpened;
  @override
  State<PresetsScreen> createState() => _PresetsScreenState();
}

class _PresetsScreenState extends State<PresetsScreen> {
  String query = '';
  bool favorites = false;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final items = <int>[
      for (var i = 0; i < presetCount; i++)
        if (c.presets[i] != null &&
            (!favorites || (c.presets[i]!.flags & 1) != 0) &&
            (query.isEmpty ||
                c.presets[i]!.name.toLowerCase().contains(query) ||
                (c.block(c.presets[i]!.ampType)?.name.toLowerCase().contains(query) ?? false)))
          i,
    ];
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
        child: Row(children: [
          const Text('Presets', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
          const Spacer(),
          IconButton(tooltip: 'Import a preset', onPressed: () => importPreset(context, onLoaded: widget.onOpened), icon: const Icon(Icons.download_outlined)),
          if (c.dirty)
            FilledButton.icon(
              style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black),
              onPressed: () => showSaveSheet(context),
              icon: const Icon(Icons.save_outlined),
              label: const Text('Save edits'),
            ),
        ]),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 0),
        child: TextField(
          decoration: InputDecoration(
            hintText: 'Search presets or amps',
            prefixIcon: const Icon(Icons.search),
            filled: true,
            fillColor: Palette.card,
            border: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide.none),
          ),
          onChanged: (v) => setState(() => query = v.toLowerCase()),
        ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
        child: Row(children: [
          ChoiceChip(label: Text('All $presetCount'), selected: !favorites, onSelected: (_) => setState(() => favorites = false)),
          const SizedBox(width: 8),
          ChoiceChip(label: const Text('Favorites'), selected: favorites, onSelected: (_) => setState(() => favorites = true)),
        ]),
      ),
      Expanded(
        child: ListView.builder(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          itemCount: items.length,
          itemBuilder: (context, k) {
            final i = items[k];
            final p = c.presets[i]!;
            final amp = c.block(p.ampType);
            final active = i == c.current;
            final chain = c.current == i && c.edit != null
                ? c.edit!.slots.where((s) => !s.isEmpty && s.typeId >> 8 != 3 && s.typeId >> 8 != 4).map((s) => c.block(s.typeId)?.name).join(' · ')
                : '';
            return Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Material(
                color: active ? c.accent.withValues(alpha: 0.14) : Palette.card,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                  side: active ? BorderSide(color: c.accent, width: 1.5) : BorderSide.none,
                ),
                child: ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                  leading: Row(mainAxisSize: MainAxisSize.min, children: [
                    SizedBox(
                      width: 24,
                      child: Text(presetNumber(i),
                          style: TextStyle(color: active ? c.accent : Palette.faint, fontWeight: FontWeight.w700, fontSize: 12)),
                    ),
                    SkinThumb(skin: skinFor(amp?.key, amp?.name ?? '')),
                  ]),
                  title: Text(p.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text([amp?.name ?? 'No amp', if (chain.isNotEmpty) chain].join(' · '),
                      maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Palette.muted, fontSize: 12)),
                  trailing: (p.flags & 1) != 0 ? Icon(Icons.star, color: c.accent, size: 18) : null,
                  onTap: () async {
                    await runAction(context, () => c.loadPreset(i));
                    widget.onOpened();
                  },
                  onLongPress: () => _menu(context, i),
                ),
              ),
            );
          },
        ),
      ),
    ]);
  }

  Future<void> _menu(BuildContext context, int i) async {
    final c = AmpScope.of(context);
    final action = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Palette.card,
      builder: (ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(leading: const Icon(Icons.ios_share), title: const Text('Share'), onTap: () => Navigator.pop(ctx, 'share')),
          ListTile(leading: const Icon(Icons.edit_outlined), title: const Text('Rename'), onTap: () => Navigator.pop(ctx, 'rename')),
          if (i > 0) ListTile(leading: const Icon(Icons.arrow_upward), title: const Text('Move up'), onTap: () => Navigator.pop(ctx, 'up')),
          if (i < presetCount - 1)
            ListTile(leading: const Icon(Icons.arrow_downward), title: const Text('Move down'), onTap: () => Navigator.pop(ctx, 'down')),
        ]),
      ),
    );
    if (!context.mounted || action == null) return;
    if (action == 'share') return sharePresetSlot(context, i);
    if (action == 'up') return runAction(context, () => c.movePreset(i, i - 1));
    if (action == 'down') return runAction(context, () => c.movePreset(i, i + 1));
    final ctl = TextEditingController(text: c.presets[i]?.name);
    final name = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Rename preset'),
        content: TextField(controller: ctl, autofocus: true, maxLength: 23),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, ctl.text.trim()), child: const Text('Rename')),
        ],
      ),
    );
    if (name != null && name.isNotEmpty && context.mounted) await runAction(context, () => c.rename(i, name));
  }
}
