import 'package:flutter/material.dart';

import '../../protocol/protocol.dart';
import '../capture_upload.dart';
import '../common.dart';
import '../knob.dart';
import '../skins.dart';
import 'cab_screen.dart';
import 'pedalboard_screen.dart';
import '../ir_upload.dart';

class AmpScreen extends StatelessWidget {
  const AmpScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    if (c.edit == null) return const SizedBox.shrink();
    final slot = c.ampSlot;
    return ListView(padding: const EdgeInsets.only(bottom: 24), children: [
      const PresetHeader(),
      const SizedBox(height: 18),
      if (slot < 0)
        _NoAmp(onAdd: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PedalboardScreen())))
      else
        AnimatedSwitcher(
          duration: const Duration(milliseconds: 350),
          transitionBuilder: (child, a) => FadeTransition(opacity: a, child: ScaleTransition(scale: Tween(begin: 0.96, end: 1.0).animate(a), child: child)),
          child: AmpPanel(key: ValueKey(c.ampBlock!.key), slot: slot),
        ),
      if (slot >= 0 && c.ampBlock?.key == 'amp.capture') ...[
        const SizedBox(height: 12),
        CaptureSelector(slot: slot),
      ],
      const SizedBox(height: 16),
      if (slot >= 0) Center(child: _ModelPill(slot: slot)),
      const SizedBox(height: 22),
      const _ChainStrip(),
      const SizedBox(height: 16),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(children: [
          Expanded(
            child: OutlinedButton.icon(
              icon: const Icon(Icons.dashboard_customize_outlined),
              label: const Text('Pedalboard'),
              style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PedalboardScreen())),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: OutlinedButton.icon(
              icon: const Icon(Icons.speaker_outlined),
              label: const Text('Cab and mics'),
              style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
              onPressed: c.cabSlot < 0 ? null : () => Navigator.push(context, MaterialPageRoute(builder: (_) => const CabScreen())),
            ),
          ),
        ]),
      ),
    ]);
  }
}

/// The skinned faceplate: grille with logo, then the control plate with this amp's knobs.
class AmpPanel extends StatelessWidget {
  const AmpPanel({super.key, required this.slot});
  final int slot;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final d = c.ampBlock!;
    final skin = c.skin;
    final s = c.edit!.slots[slot];
    final knobs = [for (var i = 0; i < d.params.length; i++) if (!d.params[i].hidden && !d.params[i].isEnum) i];
    final enums = [for (var i = 0; i < d.params.length; i++) if (d.params[i].isEnum) i];
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 16),
      decoration: BoxDecoration(
        color: skin.panelColor,
        borderRadius: BorderRadius.circular(18),
        boxShadow: const [BoxShadow(color: Color(0x99000000), blurRadius: 30, offset: Offset(0, 14))],
      ),
      clipBehavior: Clip.antiAlias,
      child: CustomPaint(
        painter: skin.panelTexture(),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(children: [
            // grille + logo
            Container(
              height: isWide(context) ? 190 : 132,
              decoration: BoxDecoration(color: skin.grilleColor, borderRadius: BorderRadius.circular(10)),
              clipBehavior: Clip.antiAlias,
              child: CustomPaint(
                painter: skin.grilleTexture(),
                child: Center(
                  child: Transform.rotate(
                    angle: skin.key == 'amp.ranchero57' ? -0.1 : 0,
                    child: Text(skin.logo,
                        style: skin.logoFont(skin.key == 'amp.ranchero57' ? 46 : 26).copyWith(
                          color: skin.logoColor,
                          shadows: const [Shadow(color: Color(0xAA000000), blurRadius: 8, offset: Offset(0, 3))],
                        )),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 14),
            // control plate
            Container(
              padding: const EdgeInsets.fromLTRB(8, 16, 8, 12),
              decoration: BoxDecoration(color: skin.plateColor, borderRadius: BorderRadius.circular(8)),
              child: Column(children: [
                for (final e in enums) Padding(padding: const EdgeInsets.only(bottom: 12), child: EnumSelector(slot: slot, param: e)),
                LayoutBuilder(builder: (context, box) {
                  final perRow = knobs.length <= 4 ? knobs.length : (knobs.length / 2).ceil().clamp(3, 6);
                  final size = (box.maxWidth / perRow - 20).clamp(34.0, 50.0);
                  return Wrap(alignment: WrapAlignment.spaceEvenly, runSpacing: 12, children: [
                    for (final i in knobs)
                      SizedBox(
                        width: box.maxWidth / perRow,
                        child: Knob(
                          norm: d.params[i].toNorm(s.values[i]),
                          defaultNorm: d.params[i].toNorm(d.params[i].def),
                          label: d.params[i].name,
                          valueText: d.params[i].format(s.values[i]),
                          style: skin.knob,
                          size: size,
                          accent: skin.accent,
                          labelColor: skin.labelColor,
                          onChanged: (n) {
                            c.grabbed = (slot, i);
                            c.setParam(slot, i, d.params[i].fromNorm(n));
                          },
                          onEnd: c.commitParam,
                        ),
                      ),
                  ]);
                }),
                const SizedBox(height: 10),
                Row(children: [
                  const SizedBox(width: 4),
                  Expanded(
                    child: Text(skin.plateText,
                        style: TextStyle(color: skin.labelColor, fontSize: 9.5, fontWeight: FontWeight.w700, letterSpacing: 1.6)),
                  ),
                  _PilotLight(color: skin.pilot, on: s.enabled),
                  const SizedBox(width: 4),
                ]),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

class _PilotLight extends StatelessWidget {
  const _PilotLight({required this.color, required this.on});
  final Color color;
  final bool on;
  @override
  Widget build(BuildContext context) => Container(
        width: 15,
        height: 15,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          gradient: RadialGradient(colors: on ? [Colors.white, color, color.withValues(alpha: 0.6)] : [const Color(0xFF555555), const Color(0xFF222222)]),
          boxShadow: on ? [BoxShadow(color: color.withValues(alpha: 0.6), blurRadius: 12, spreadRadius: 2)] : null,
        ),
      );
}

class _ModelPill extends StatelessWidget {
  const _ModelPill({required this.slot});
  final int slot;
  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final amps = c.catalog.where((b) => b.category == 3).toList();
    return Column(children: [
      ActionChip(
        avatar: Icon(Icons.expand_more, color: c.accent),
        label: Text.rich(TextSpan(children: [
          const TextSpan(text: 'Amp  ', style: TextStyle(color: Palette.muted)),
          TextSpan(text: c.ampBlock!.name, style: const TextStyle(fontWeight: FontWeight.w600)),
        ])),
        backgroundColor: Palette.card,
        onPressed: () => showModalBottomSheet<void>(
          context: context,
          backgroundColor: Palette.card,
          // The bottom padding keeps the last amp clear of Android's navigation bar.
          builder: (ctx) => ListView(shrinkWrap: true, padding: EdgeInsets.only(top: 12, bottom: 12 + MediaQuery.paddingOf(ctx).bottom), children: [
            for (final a in amps)
              ListTile(
                leading: _SkinThumb(typeKey: a.key, name: a.name),
                title: Text(a.name),
                subtitle: Text(
                    '${a.params.where((p) => !p.hidden).length} controls · about ${(a.cpuCost / 10).toStringAsFixed(0)}% DSP'),
                trailing: a.typeId == c.ampBlock!.typeId ? Icon(Icons.check, color: c.accent) : null,
                onTap: () {
                  Navigator.pop(ctx);
                  runAction(context, () => c.setBlock(slot, a.typeId));
                },
              ),
          ]),
        ),
      ),
      const SizedBox(height: 8),
      Row(mainAxisSize: MainAxisSize.min, children: [
        for (final a in amps)
          AnimatedContainer(
            duration: const Duration(milliseconds: 250),
            margin: const EdgeInsets.symmetric(horizontal: 3),
            width: a.typeId == c.ampBlock!.typeId ? 18 : 6,
            height: 4,
            decoration: BoxDecoration(
              color: a.typeId == c.ampBlock!.typeId ? c.accent : const Color(0xFF3A352E),
              borderRadius: BorderRadius.circular(2),
            ),
          ),
      ]),
    ]);
  }
}

class _SkinThumb extends StatelessWidget {
  const _SkinThumb({required this.typeKey, required this.name});
  final String typeKey, name;
  @override
  Widget build(BuildContext context) => SkinThumb(skin: skinFor(typeKey, name));
}

/// Small faceplate picture used in lists.
class SkinThumb extends StatelessWidget {
  const SkinThumb({super.key, required this.skin, this.width = 52, this.height = 38});
  final AmpSkin skin;
  final double width, height;
  @override
  Widget build(BuildContext context) => Container(
        width: width,
        height: height,
        decoration: BoxDecoration(
          color: skin.panelColor,
          borderRadius: BorderRadius.circular(7),
          border: Border.all(color: const Color(0x33FFFFFF), width: 0.5),   // keeps black faceplates visible
        ),
        padding: const EdgeInsets.all(4),
        child: Column(children: [
          Expanded(flex: 3, child: Container(decoration: BoxDecoration(color: skin.grilleColor, borderRadius: BorderRadius.circular(3)))),
          const SizedBox(height: 3),
          Expanded(child: Container(decoration: BoxDecoration(color: skin.plateColor, borderRadius: BorderRadius.circular(2)))),
        ]),
      );
}

class _NoAmp extends StatelessWidget {
  const _NoAmp({required this.onAdd});
  final VoidCallback onAdd;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.all(32),
        child: Column(children: [
          const Icon(Icons.speaker_group_outlined, size: 48, color: Palette.faint),
          const SizedBox(height: 12),
          const Text('This preset has no amp', style: TextStyle(fontSize: 16)),
          const SizedBox(height: 12),
          FilledButton(onPressed: onAdd, child: const Text('Open the pedalboard')),
        ]),
      );
}

/// One chip per chain slot: tap to edit, long-press to switch on/off.
class _ChainStrip extends StatelessWidget {
  const _ChainStrip();
  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final slots = c.edit!.slots;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Text('SIGNAL CHAIN', style: TextStyle(color: Palette.faint, fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: 2)),
          const Spacer(),
          Text('DSP ${(c.cpuCost / 10).round()}% of 90%', style: const TextStyle(color: Palette.faint, fontSize: 11)),
        ]),
        if (c.missingIrCount > 0)
          const Padding(
            padding: EdgeInsets.only(top: 6),
            child: MissingIrNote(text: 'The cab IR of this preset is missing on the amp: the built-in cab model plays instead.'),
          ),
        const SizedBox(height: 10),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            for (var i = 0; i < slots.length; i++)
              if (!slots[i].isEmpty)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: _ChainChip(slot: i),
                ),
          ]),
        ),
      ]),
    );
  }
}

class _ChainChip extends StatelessWidget {
  const _ChainChip({required this.slot});
  final int slot;
  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final s = c.edit!.slots[slot];
    final d = c.block(s.typeId);
    final isAmp = s.typeId >> 8 == 3;
    final on = s.enabled;
    return Semantics(
      button: true,
      label: '${d?.name ?? 'Block'}, ${on ? 'on' : 'off'}',
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PedalboardScreen(initialSlot: slot))),
        onLongPress: () => runAction(context, () => c.toggleBlock(slot)),
        child: Container(
          constraints: const BoxConstraints(minWidth: 62, minHeight: 56),
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
          decoration: BoxDecoration(color: isAmp ? c.accent : Palette.card, borderRadius: BorderRadius.circular(12)),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Container(
              width: 7,
              height: 7,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: isAmp ? Colors.black : (on ? c.accent : const Color(0xFF4A443C)),
                boxShadow: on && !isAmp ? [BoxShadow(color: c.accent, blurRadius: 6)] : null,
              ),
            ),
            const SizedBox(height: 6),
            Text(_short(d?.name ?? '?'),
                style: TextStyle(fontSize: 11.5, fontWeight: isAmp ? FontWeight.w700 : FontWeight.w500, color: isAmp ? Colors.black : Palette.muted)),
          ]),
        ),
      ),
    );
  }

  static String _short(String n) => n.length <= 9 ? n : n.split(' ').first;
}

/// Exposed for other screens.
Widget skinThumbFor(int ampType, AmpBlockLookup lookup) {
  final b = lookup(ampType);
  return SkinThumb(skin: skinFor(b?.key, b?.name ?? ''));
}

typedef AmpBlockLookup = BlockDesc? Function(int typeId);
