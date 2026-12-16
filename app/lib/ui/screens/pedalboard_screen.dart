import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import '../../protocol/protocol.dart';
import '../common.dart';

class PedalboardScreen extends StatefulWidget {
  const PedalboardScreen({super.key, this.initialSlot});
  final int? initialSlot;
  @override
  State<PedalboardScreen> createState() => _PedalboardScreenState();
}

class _PedalboardScreenState extends State<PedalboardScreen> {
  int? selected;

  @override
  void initState() {
    super.initState();
    selected = widget.initialSlot;
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final e = c.edit;
    if (e == null) return const Scaffold();
    final sel = selected != null && selected! < slotCount && !e.slots[selected!].isEmpty ? selected : null;
    return Scaffold(
      appBar: AppBar(
        title: Text(e.name),
        actions: [
          if (c.dirty)
            TextButton(onPressed: () => showSaveSheet(context), child: Text('Save', style: TextStyle(color: c.accent))),
        ],
      ),
      body: ListView(padding: centredPadding(context, 1200, const EdgeInsets.fromLTRB(14, 4, 14, 24)), children: [
        Row(children: [
          const Text('IN', style: TextStyle(color: Palette.faint, fontSize: 11, fontWeight: FontWeight.w700)),
          const SizedBox(width: 8),
          Expanded(child: Container(height: 2, color: c.accent.withValues(alpha: 0.6))),
          const SizedBox(width: 8),
          Text('DSP ${(c.cpuCost / 10).round()}% of 90%', style: const TextStyle(color: Palette.faint, fontSize: 11)),
          const SizedBox(width: 8),
          Expanded(child: Container(height: 2, color: c.accent.withValues(alpha: 0.6))),
          const SizedBox(width: 8),
          const Text('OUT', style: TextStyle(color: Palette.faint, fontSize: 11, fontWeight: FontWeight.w700)),
        ]),
        const SizedBox(height: 14),
        Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: const Color(0xFF1A1816), borderRadius: BorderRadius.circular(16)),
          child: GridView.count(
            crossAxisCount: isWide(context) ? 8 : 4,   // a computer shows the whole chain in one row
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            childAspectRatio: 0.62,
            children: [
              for (var i = 0; i < slotCount; i++)
                e.slots[i].isEmpty
                    ? _EmptySlot(onTap: () => _pickBlock(context, i))
                    : _Pedal(
                        slot: i,
                        selected: sel == i,
                        onTap: () => setState(() => selected = i),
                        onFootswitch: () => runAction(context, () => c.toggleBlock(i)),
                      ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        if (sel != null) _BlockPanel(slot: sel, onMoved: (to) => setState(() => selected = to), onReplace: () => _pickBlock(context, sel))
        else
          const Padding(
            padding: EdgeInsets.all(20),
            child: Text('Tap a pedal to edit it, tap its footswitch to turn it on or off, or tap an empty slot to add an effect.',
                textAlign: TextAlign.center, style: TextStyle(color: Palette.muted)),
          ),
      ]),
    );
  }

  Future<void> _pickBlock(BuildContext context, int slot) async {
    final c = AmpScope.of(context);
    final groups = <String, List<BlockDesc>>{};
    for (final b in c.catalog) {
      groups.putIfAbsent(b.categoryName, () => []).add(b);
    }
    final type = await showModalBottomSheet<int>(
      context: context,
      backgroundColor: Palette.card,
      isScrollControlled: true,
      builder: (ctx) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.7,
        builder: (ctx, scroll) => ListView(controller: scroll, padding: EdgeInsets.only(bottom: 12 + MediaQuery.paddingOf(ctx).bottom), children: [
          const Padding(padding: EdgeInsets.all(16), child: Text('Add to the chain', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600))),
          for (final g in groups.entries) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Text(g.key.toUpperCase(), style: const TextStyle(color: Palette.faint, fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.w700)),
            ),
            for (final b in g.value)
              ListTile(
                leading: CircleAvatar(backgroundColor: categoryColor(b.typeId), radius: 12),
                title: Text(b.name),
                subtitle: Text('${b.stereo ? 'Stereo · ' : ''}about ${(b.cpuCost / 10).toStringAsFixed(1)}% DSP'),
                onTap: () => Navigator.pop(ctx, b.typeId),
              ),
          ],
          if (!c.edit!.slots[slot].isEmpty)
            ListTile(
              leading: const Icon(Icons.delete_outline),
              title: const Text('Remove from the chain'),
              onTap: () => Navigator.pop(ctx, 0),
            ),
          const SizedBox(height: 24),
        ]),
      ),
    );
    if (type == null || !context.mounted) return;
    await runAction(context, () => c.setBlock(slot, type));
    if (mounted) setState(() => selected = type == 0 ? null : slot);
  }
}

class _Pedal extends StatelessWidget {
  const _Pedal({required this.slot, required this.selected, required this.onTap, required this.onFootswitch});
  final int slot;
  final bool selected;
  final VoidCallback onTap, onFootswitch;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final s = c.edit!.slots[slot];
    final d = c.block(s.typeId);
    final isAmp = s.typeId >> 8 == 3;
    final color = isAmp ? c.skin.panelColor : categoryColor(s.typeId);
    final fg = isAmp ? c.skin.logoColor : onCategory(s.typeId);
    return Semantics(
      button: true,
      label: '${d?.name}, ${s.enabled ? 'on' : 'off'}',
      child: GestureDetector(
        onTap: onTap,
        child: AnimatedOpacity(
          duration: const Duration(milliseconds: 200),
          opacity: s.enabled ? 1 : 0.5,
          child: Container(
            decoration: BoxDecoration(
              color: color,
              borderRadius: BorderRadius.circular(12),
              border: selected ? Border.all(color: c.accent, width: 2) : null,
              boxShadow: const [BoxShadow(color: Color(0x88000000), blurRadius: 10, offset: Offset(0, 6))],
            ),
            padding: const EdgeInsets.fromLTRB(6, 10, 6, 8),
            child: Column(children: [
              Container(
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: s.enabled ? const Color(0xFFFF5A3D) : const Color(0xFF3A1A14),
                  boxShadow: s.enabled ? const [BoxShadow(color: Color(0xB3FF5A3D), blurRadius: 8, spreadRadius: 1)] : null,
                ),
              ),
              const SizedBox(height: 8),
              Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                for (var k = 0; k < (d?.params.where((p) => p.main).length ?? 0).clamp(1, 3); k++)
                  Container(
                    margin: const EdgeInsets.symmetric(horizontal: 2),
                    width: 13,
                    height: 13,
                    decoration: const BoxDecoration(shape: BoxShape.circle, color: Color(0xFF151515)),
                  ),
              ]),
              const Spacer(),
              Text(d?.name ?? '?',
                  textAlign: TextAlign.center,
                  maxLines: 2,
                  style: GoogleFonts.bebasNeue(fontSize: 15, letterSpacing: 0.8, color: fg, height: 1)),
              const Spacer(),
              Semantics(
                button: true,
                label: 'Footswitch',
                child: GestureDetector(
                  onTap: onFootswitch,
                  child: Container(
                    width: 30,
                    height: 30,
                    decoration: const BoxDecoration(
                      shape: BoxShape.circle,
                      gradient: RadialGradient(center: Alignment(-0.3, -0.4), colors: [Color(0xFFF2F2F2), Color(0xFF9A9A9A), Color(0xFF4D4D4D)]),
                      boxShadow: [BoxShadow(color: Color(0x80000000), blurRadius: 4, offset: Offset(0, 2))],
                    ),
                  ),
                ),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}

class _EmptySlot extends StatelessWidget {
  const _EmptySlot({required this.onTap});
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          decoration: BoxDecoration(borderRadius: BorderRadius.circular(12), border: Border.all(color: const Color(0xFF3A352E), width: 1.5)),
          child: const Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            Icon(Icons.add, color: Palette.muted),
            SizedBox(height: 4),
            Text('Add', style: TextStyle(color: Palette.muted, fontSize: 12)),
          ]),
        ),
      );
}

class _BlockPanel extends StatelessWidget {
  const _BlockPanel({required this.slot, required this.onMoved, required this.onReplace});
  final int slot;
  final ValueChanged<int> onMoved;
  final VoidCallback onReplace;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final s = c.edit!.slots[slot];
    final d = c.block(s.typeId)!;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 18),
      decoration: BoxDecoration(color: Palette.card, borderRadius: BorderRadius.circular(18)),
      child: Column(children: [
        Row(children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(d.name, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
              Text('Slot ${slot + 1} · ${d.categoryName}${d.stereo ? ' · stereo' : ''}', style: const TextStyle(color: Palette.muted, fontSize: 12)),
            ]),
          ),
          Switch(value: s.enabled, activeColor: c.accent, onChanged: (_) => runAction(context, () => c.toggleBlock(slot))),
        ]),
        const SizedBox(height: 14),
        ParamKnobs(slot: slot, showHidden: true),
        const SizedBox(height: 16),
        Row(children: [
          IconButton(
            tooltip: 'Move earlier in the chain',
            onPressed: slot == 0 ? null : () => runAction(context, () async {
              await c.moveBlock(slot, slot - 1);
              onMoved(slot - 1);
            }),
            icon: const Icon(Icons.arrow_back),
          ),
          IconButton(
            tooltip: 'Move later in the chain',
            onPressed: slot == slotCount - 1 ? null : () => runAction(context, () async {
              await c.moveBlock(slot, slot + 1);
              onMoved(slot + 1);
            }),
            icon: const Icon(Icons.arrow_forward),
          ),
          const Spacer(),
          TextButton.icon(onPressed: onReplace, icon: const Icon(Icons.swap_horiz), label: const Text('Replace or remove')),
        ]),
      ]),
    );
  }
}
