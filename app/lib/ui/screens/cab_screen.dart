import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../common.dart';
import '../ir_upload.dart';
import '../skins.dart';

/// Drag two virtual mics across the speaker: distance from the centre = mic position (cap -> edge).
class CabScreen extends StatelessWidget {
  const CabScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final slot = c.cabSlot;
    if (slot < 0) return Scaffold(appBar: AppBar(), body: const Center(child: Text('No cab in this preset')));
    final d = c.block(c.edit!.slots[slot].typeId)!;
    final v = c.edit!.slots[slot].values;
    int idx(String k) => d.paramIndex(k);
    final skin = c.skin;
    const micB = Color(0xFF9FD3C7);
    final irOn = idx('ir') >= 0 && v[idx('ir')] != 0;

    Widget slider(String key, {String? label}) {
      final i = idx(key);
      if (i < 0) return const SizedBox.shrink();
      final p = d.params[i];
      return Row(children: [
        SizedBox(width: 110, child: Text(label ?? p.name, style: const TextStyle(color: Palette.muted))),
        Expanded(
          child: Slider(
            value: p.toNorm(v[i]),
            activeColor: c.accent,
            onChanged: (n) {
              c.grabbed = (slot, i);
              c.setParam(slot, i, p.fromNorm(n));
            },
            onChangeEnd: (_) => c.commitParam(),
          ),
        ),
        SizedBox(width: 70, child: Text(p.format(v[i]), textAlign: TextAlign.right)),
      ]);
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Cab and mics')),
      body: ListView(padding: centredPadding(context, 820, const EdgeInsets.fromLTRB(16, 4, 16, 24)), children: [
        IrSelector(slot: slot),
        if (irOn)
          const Padding(
            padding: EdgeInsets.only(bottom: 8),
            child: Text('An IR is a recording of a real cab and mic: the mics, blend and cab model below '
                'only shape the built-in model. Low and high cut apply to both.',
                style: TextStyle(color: Palette.muted, fontSize: 12)),
          ),
        Container(
          height: 330,
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(color: skin.panelColor, borderRadius: BorderRadius.circular(18)),
          child: Container(
            decoration: BoxDecoration(color: const Color(0xFF2A1712), borderRadius: BorderRadius.circular(10)),
            child: LayoutBuilder(builder: (context, box) {
              final center = Offset(box.maxWidth / 2, box.maxHeight / 2);
              final radius = math.min(box.maxWidth, box.maxHeight) / 2 - 18;
              Offset micOffset(String key, double angle) {
                final pos = v[idx(key)] / 100;
                return center + Offset(math.cos(angle), math.sin(angle)) * (pos * radius);
              }

              Widget mic(String label, String key, double angle, Color color, bool filled) {
                final o = micOffset(key, angle);
                return Positioned(
                  left: o.dx - 18,
                  top: o.dy - 18,
                  child: Semantics(
                    label: 'Mic $label position',
                    value: '${v[idx(key)].round()}% from the centre',
                    child: GestureDetector(
                      onPanUpdate: (g) {
                        final local = (o + g.delta) - center;
                        c.grabbed = (slot, idx(key));
                        c.setParam(slot, idx(key), (local.distance / radius * 100).clamp(0, 100));
                      },
                      onPanEnd: (_) => c.commitParam(),
                      child: Container(
                        width: 36,
                        height: 36,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: filled ? color : const Color(0xFF0F0E0C),
                          border: filled ? null : Border.all(color: color, width: 2),
                          boxShadow: [BoxShadow(color: color.withValues(alpha: 0.35), blurRadius: 0, spreadRadius: 4)],
                        ),
                        child: Text(label, style: TextStyle(color: filled ? Colors.black : color, fontWeight: FontWeight.w700)),
                      ),
                    ),
                  ),
                );
              }

              return Stack(children: [
                Positioned.fill(child: CustomPaint(painter: SpeakerPainter())),
                mic('A', 'mic_a_pos', -0.5, c.accent, true),
                mic('B', 'mic_b_pos', 0.6, micB, false),
                const Positioned(left: 12, bottom: 10, child: Text('Drag the mics: centre = bright, edge = warm', style: TextStyle(color: Color(0xB3F4EDE1), fontSize: 11))),
              ]);
            }),
          ),
        ),
        const SizedBox(height: 16),
        if (idx('cab') >= 0) Center(child: EnumSelector(slot: slot, param: idx('cab'))),
        const SizedBox(height: 12),
        slider('mic_a_dist', label: 'Mic A distance'),
        slider('mic_b_dist', label: 'Mic B distance'),
        slider('blend', label: 'Blend (A)'),
        slider('low_cut'),
        slider('high_cut'),
      ]),
    );
  }
}
