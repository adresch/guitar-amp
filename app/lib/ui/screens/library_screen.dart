import 'package:flutter/material.dart';

import '../common.dart';
import '../capture_upload.dart';
import '../ir_upload.dart';
import '../skins.dart';

class LibraryScreen extends StatelessWidget {
  const LibraryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final amps = c.catalog.where((b) => b.category == 3).toList();
    final cab = c.catalog.where((b) => b.category == 4).firstOrNull;
    final cabNames = cab == null ? <String>[] : cab.params.firstWhere((p) => p.isEnum, orElse: () => cab.params.first).enumLabels;
    return ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 24), children: [
      Row(children: [
        const Text('Library', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
        const Spacer(),
        PopupMenuButton<int>(
          tooltip: 'Upload',
          onSelected: (v) => v == 0 ? pickAndUploadCapture(context, c) : pickAndUploadIr(context, c),
          itemBuilder: (_) => const [
            PopupMenuItem(value: 0, child: ListTile(leading: Icon(Icons.memory), title: Text('Amp capture (.nam)'))),
            PopupMenuItem(value: 1, child: ListTile(leading: Icon(Icons.graphic_eq), title: Text('Cab IR (WAV)'))),
          ],
          child: IgnorePointer(
            child: IconButton.filled(
              style: IconButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black),
              onPressed: () {},
              icon: const Icon(Icons.upload),
            ),
          ),
        ),
      ]),
      const SizedBox(height: 16),
      const Text('AMPS', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      const SizedBox(height: 10),
      GridView.count(
        crossAxisCount: 2,
        shrinkWrap: true,
        physics: const NeverScrollableScrollPhysics(),
        mainAxisSpacing: 12,
        crossAxisSpacing: 12,
        childAspectRatio: 1.15,
        children: [
          for (final a in amps)
            Builder(builder: (context) {
              final s = skinFor(a.key, a.name);
              return Container(
                decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(14)),
                clipBehavior: Clip.antiAlias,
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Expanded(
                    child: Container(
                      color: s.panelColor,
                      child: CustomPaint(
                        painter: s.panelTexture(),
                        child: Center(child: Text(s.logo, style: s.logoFont(s.key == 'amp.ranchero57' ? 28 : 16).copyWith(color: s.key == 'amp.velvet' ? s.grilleColor : s.logoColor))),
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(a.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                      Text(a.key == 'amp.capture' ? 'Plays your NAM captures' : 'Built in · ${a.params.where((p) => !p.hidden).length} controls',
                          style: const TextStyle(color: Palette.muted, fontSize: 11)),
                    ]),
                  ),
                ]),
              );
            }),
        ],
      ),
      const SizedBox(height: 22),
      const Text('CAPTURES', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      const SizedBox(height: 10),
      if (c.captures.isEmpty)
        const Padding(
          padding: EdgeInsets.only(bottom: 4),
          child: Text('Neural captures of real amps (NAM A2, from TONE3000). Upload one, then pick the Capture amp '
              'on the pedalboard.', style: TextStyle(color: Palette.muted, fontSize: 12)),
        ),
      for (final f in c.captures)
        Card(
          color: Palette.card,
          child: ListTile(
            leading: const Icon(Icons.memory),
            title: Text(f.name),
            subtitle: Text('NAM A2 capture · ${formatIrSize(f)}'),
            trailing: IconButton(
              tooltip: 'Delete from the amp',
              icon: const Icon(Icons.delete_outline),
              onPressed: () async {
                final ok = await showDialog<bool>(
                  context: context,
                  builder: (ctx) => AlertDialog(
                    title: Text('Delete "${f.name}"?'),
                    content: const Text('Presets that use it pass the guitar straight through until you pick another capture.'),
                    actions: [
                      TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
                      TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
                    ],
                  ),
                );
                if (ok == true) await c.deleteFile(f.id);
              },
            ),
          ),
        ),
      const SizedBox(height: 22),
      const Text('CABS', style: TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
      const SizedBox(height: 10),
      for (final n in cabNames)
        Card(
          color: Palette.card,
          child: ListTile(leading: const Icon(Icons.speaker), title: Text(n), subtitle: const Text('Built-in cab model with two mics')),
        ),
      for (final f in c.irs)
        Card(
          color: Palette.card,
          child: ListTile(
            leading: const Icon(Icons.graphic_eq),
            title: Text(f.name),
            subtitle: Text('Impulse response · ${formatIrSize(f)}'),
            trailing: IconButton(
              tooltip: 'Delete from the amp',
              icon: const Icon(Icons.delete_outline),
              onPressed: () async {
                final ok = await showDialog<bool>(
                  context: context,
                  builder: (ctx) => AlertDialog(
                    title: Text('Delete "${f.name}"?'),
                    content: const Text('Presets that use it fall back to the built-in cab model.'),
                    actions: [
                      TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
                      TextButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Delete')),
                    ],
                  ),
                );
                if (ok == true) await c.deleteFile(f.id);
              },
            ),
          ),
        ),
      const SizedBox(height: 22),
      Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(14)),
        child: Row(children: [
          const Icon(Icons.sd_storage_outlined, color: Palette.muted),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              !c.filesSupported
                  ? 'Update the amp firmware to upload captures and cab IRs'
                  : '${c.captures.length} capture${c.captures.length == 1 ? '' : 's'} · ${c.irs.length} IR${c.irs.length == 1 ? '' : 's'} on the amp · ${c.status.storageFreeMb} MB free',
              style: const TextStyle(color: Palette.muted),
            ),
          ),
        ]),
      ),
    ]);
  }
}
