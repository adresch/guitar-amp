import 'package:flutter/material.dart';

import '../client/amp_client.dart';
import '../protocol/protocol.dart';
import 'knob.dart';
import 'preset_share_ui.dart';
import 'skins.dart';

/// Windows at least this wide (a computer, a tablet in landscape) get the desktop layout:
/// a side rail instead of the bottom bar, and the preset list next to the amp.
const double wideLayoutWidth = 1000;

bool isWide(BuildContext context) => MediaQuery.sizeOf(context).width >= wideLayoutWidth;

/// Centres [child] and keeps it from stretching past [maxWidth] on big screens.
class MaxWidth extends StatelessWidget {
  const MaxWidth({super.key, this.maxWidth = 960, required this.child});
  final double maxWidth;
  final Widget child;
  @override
  Widget build(BuildContext context) =>
      Center(child: ConstrainedBox(constraints: BoxConstraints(maxWidth: maxWidth), child: child));
}

/// [base] padding, widened on the sides so a scrolling page's content stays [maxWidth] wide and centred.
EdgeInsets centredPadding(BuildContext context, double maxWidth, EdgeInsets base) {
  final extra = (MediaQuery.sizeOf(context).width - maxWidth) / 2;
  if (extra <= 0) return base;
  return base.copyWith(left: base.left + extra, right: base.right + extra);
}

class Palette {
  static const bg = Color(0xFF0F0E0C);
  static const card = Color(0xFF1B1916);
  static const cardHi = Color(0xFF26231F);
  static const text = Color(0xFFF4EDE1);
  static const muted = Color(0xFFA69A88);
  static const faint = Color(0xFF6F675C);
}

/// Gives every screen the AmpClient and rebuilds it on changes.
class AmpScope extends InheritedNotifier<AmpClient> {
  const AmpScope({super.key, required AmpClient client, required super.child}) : super(notifier: client);
  static AmpClient of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<AmpScope>()!.notifier!;
}

extension AmpLook on AmpClient {
  AmpSkin get skin => skinFor(ampBlock?.key, ampBlock?.name ?? 'Amp');
  Color get accent => skin.accent;
}

/// Pedal colours by category (amps and cabs use their skins).
Color categoryColor(int typeId) => switch (typeId >> 8) {
      1 => const Color(0xFF6F7378),
      2 => const Color(0xFFC8642B),
      3 => skinFor(null, '').accent,
      4 => const Color(0xFF8C6A3E),
      5 => const Color(0xFF4F5B6B),
      6 => const Color(0xFF2F5D8A),
      7 => const Color(0xFFE9DCC0),
      8 => const Color(0xFF2C6E67),
      _ => const Color(0xFF555555),
    };

Color onCategory(int typeId) => typeId >> 8 == 7 ? const Color(0xFF3A2A14) : Colors.white;

Future<void> runAction(BuildContext context, Future<void> Function() fn) async {
  try {
    await fn();
  } catch (e) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context)
      ..clearSnackBars()
      ..showSnackBar(SnackBar(content: Text(e.toString()), behavior: SnackBarBehavior.floating));
  }
}

String presetNumber(int i) => (i + 1).toString().padLeft(2, '0');

/// Status line + preset name with previous/next and the save button.
class PresetHeader extends StatelessWidget {
  const PresetHeader({super.key});

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final accent = c.accent;
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 0),
        child: Row(children: [
          Icon(Icons.bluetooth_connected, size: 16, color: accent),
          const SizedBox(width: 6),
          Expanded(
              child: Text(c.ampName, style: const TextStyle(color: Palette.muted, fontSize: 12), overflow: TextOverflow.ellipsis)),
          Text(
            c.status.hasBattery ? '${c.status.batteryPct}%' : 'USB powered',
            style: const TextStyle(color: Palette.muted, fontSize: 12),
          ),
          IconButton(
            tooltip: 'Share this sound',
            visualDensity: VisualDensity.compact,
            iconSize: 18,
            color: Palette.muted,
            onPressed: c.edit == null ? null : () => shareCurrentSound(context),
            icon: const Icon(Icons.ios_share),
          ),
        ]),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 0),
        child: Row(children: [
          _RoundButton(icon: Icons.chevron_left, label: 'Previous preset', onTap: () => runAction(context, () => c.step(-1))),
          Expanded(
            child: Column(children: [
              Text('PRESET ${presetNumber(c.current)}${c.dirty ? ' · EDITED' : ''}',
                  style: TextStyle(color: accent, fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: 2)),
              const SizedBox(height: 4),
              Text(c.edit?.name ?? '', style: const TextStyle(fontSize: 21, fontWeight: FontWeight.w600)),
            ]),
          ),
          _RoundButton(icon: Icons.chevron_right, label: 'Next preset', onTap: () => runAction(context, () => c.step(1))),
        ]),
      ),
      if (c.dirty)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            TextButton(onPressed: () => runAction(context, c.revert), child: const Text('Revert')),
            const SizedBox(width: 8),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: accent, foregroundColor: Colors.black),
              onPressed: () => showSaveSheet(context),
              child: const Text('Save'),
            ),
          ]),
        ),
    ]);
  }
}

class _RoundButton extends StatelessWidget {
  const _RoundButton({required this.icon, required this.label, required this.onTap});
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => IconButton(
        tooltip: label,
        onPressed: onTap,
        style: IconButton.styleFrom(backgroundColor: Palette.card, minimumSize: const Size(44, 44)),
        icon: Icon(icon),
      );
}

Future<void> showSaveSheet(BuildContext context) async {
  final c = AmpScope.of(context);
  final name = TextEditingController(text: c.edit?.name ?? '');
  var target = c.current;
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Palette.card,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setState) => Padding(
        padding: EdgeInsets.fromLTRB(20, 20, 20, 20 + MediaQuery.of(ctx).viewInsets.bottom + MediaQuery.paddingOf(ctx).bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Save preset', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          const SizedBox(height: 16),
          TextField(controller: name, maxLength: 23, decoration: const InputDecoration(labelText: 'Name')),
          DropdownButtonFormField<int>(
            value: target,
            decoration: const InputDecoration(labelText: 'Save to'),
            items: [
              for (var i = 0; i < presetCount; i++)
                DropdownMenuItem(value: i, child: Text('${presetNumber(i)}  ${c.presets[i]?.name ?? ''}')),
            ],
            onChanged: (v) => setState(() => target = v ?? target),
          ),
          const SizedBox(height: 20),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: c.accent, foregroundColor: Colors.black, minimumSize: const Size(0, 48)),
            onPressed: () async {
              Navigator.pop(ctx);
              await runAction(context, () async {
                await c.saveTo(target);
                if (name.text.trim().isNotEmpty && name.text != c.presets[target]?.name) await c.rename(target, name.text.trim());
              });
            },
            child: Text(target == c.current ? 'Save' : 'Save to ${presetNumber(target)}'),
          ),
        ]),
      ),
    ),
  );
}

/// Knob values for a block, laid out in a wrap (used by the pedal and generic amp panels).
class ParamKnobs extends StatelessWidget {
  const ParamKnobs({super.key, required this.slot, this.style = KnobStyle.generic, this.labelColor = Palette.muted, this.showHidden = false});
  final int slot;
  final KnobStyle style;
  final Color labelColor;
  final bool showHidden;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final s = c.edit!.slots[slot];
    final d = c.block(s.typeId);
    if (d == null) return const SizedBox.shrink();
    return Wrap(alignment: WrapAlignment.center, spacing: 10, runSpacing: 14, children: [
      for (var i = 0; i < d.params.length; i++)
        if ((showHidden || !d.params[i].hidden) && d.params[i].unit != Units.file)
          d.params[i].isEnum
              ? EnumSelector(slot: slot, param: i)
              : Knob(
                  norm: d.params[i].toNorm(s.values[i]),
                  defaultNorm: d.params[i].toNorm(d.params[i].def),
                  label: d.params[i].name,
                  valueText: d.params[i].format(s.values[i]),
                  style: style,
                  accent: c.accent,
                  labelColor: labelColor,
                  onChanged: (n) {
                    c.grabbed = (slot, i);
                    c.setParam(slot, i, d.params[i].fromNorm(n));
                  },
                  onEnd: c.commitParam,
                ),
    ]);
  }
}

class EnumSelector extends StatelessWidget {
  const EnumSelector({super.key, required this.slot, required this.param, this.dark = true});
  final int slot, param;
  final bool dark;
  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final p = c.block(c.edit!.slots[slot].typeId)!.params[param];
    final v = c.edit!.slots[slot].values[param].round();
    return Wrap(spacing: 6, children: [
      for (var i = 0; i < p.enumLabels.length; i++)
        ChoiceChip(
          label: Text(p.enumLabels[i].toUpperCase(),
              style: TextStyle(fontSize: 10, letterSpacing: 1.2, fontWeight: FontWeight.w700, color: v == i ? c.accent : Palette.text)),
          selected: v == i,
          checkmarkColor: c.accent,
          selectedColor: c.accent.withValues(alpha: 0.18),
          onSelected: (_) {
            c.setParam(slot, param, i.toDouble());
            c.commitParam();
          },
        ),
    ]);
  }
}
