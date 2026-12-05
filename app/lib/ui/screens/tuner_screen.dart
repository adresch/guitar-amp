import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../protocol/protocol.dart';
import '../common.dart';

class TunerScreen extends StatefulWidget {
  const TunerScreen({super.key});
  @override
  State<TunerScreen> createState() => _TunerScreenState();
}

class _TunerScreenState extends State<TunerScreen> {
  late final client = AmpScope.of(context);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!client.tunerOn) client.setTuner(true).catchError((Object _) {});
  }

  @override
  void dispose() {
    client.setTuner(false).catchError((Object _) {});
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final t = c.tuner;
    final inTune = t != null && t.hasSignal && t.cents.abs() <= 3;
    const green = Color(0xFF3FBF7F);
    final needle = t != null && t.hasSignal ? (inTune ? green : c.accent) : Palette.faint;
    final ref = c.globals[GlobalKeys.tunerRef] ?? 440;
    return ListView(padding: const EdgeInsets.fromLTRB(20, 12, 20, 24), children: [
      Row(children: [
        const Text('Tuner', style: TextStyle(fontSize: 30, fontWeight: FontWeight.w600)),
        const Spacer(),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          decoration: BoxDecoration(color: const Color(0xFF2A1512), borderRadius: BorderRadius.circular(16)),
          child: const Text('Output muted', style: TextStyle(color: Color(0xFFFF8A7A), fontSize: 12, fontWeight: FontWeight.w600)),
        ),
      ]),
      const SizedBox(height: 24),
      SizedBox(
        height: 220,
        child: CustomPaint(painter: _Gauge(t?.hasSignal == true ? t!.cents / 50 : 0, needle)),
      ),
      Center(
        child: Text.rich(TextSpan(children: [
          TextSpan(text: t?.noteName ?? '–', style: const TextStyle(fontSize: 84, fontWeight: FontWeight.w600)),
          if (t != null && t.hasSignal) TextSpan(text: '${t.octave}', style: const TextStyle(fontSize: 28, color: Palette.muted)),
        ])),
      ),
      Center(
        child: Text(
          t == null || !t.hasSignal ? 'Play a string' : '${t.cents >= 0 ? '+' : ''}${t.cents} cents${inTune ? ' · in tune' : ''}',
          style: TextStyle(color: inTune ? green : Palette.muted, fontSize: 15, fontWeight: FontWeight.w600),
        ),
      ),
      if (t != null && t.hasSignal)
        Center(child: Text('${t.hz.toStringAsFixed(1)} Hz', style: const TextStyle(color: Palette.faint))),
      const SizedBox(height: 28),
      ListTile(
        tileColor: Palette.card,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        title: const Text('Reference pitch'),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          IconButton(onPressed: () => runAction(context, () => c.setGlobal(GlobalKeys.tunerRef, ref - 1)), icon: const Icon(Icons.remove)),
          Text('A = ${ref.round()} Hz'),
          IconButton(onPressed: () => runAction(context, () => c.setGlobal(GlobalKeys.tunerRef, ref + 1)), icon: const Icon(Icons.add)),
        ]),
      ),
    ]);
  }
}

class _Gauge extends CustomPainter {
  _Gauge(this.pos, this.color);
  final double pos; // -1 .. 1
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final c = Offset(size.width / 2, size.height - 10);
    final r = math.min(size.width / 2 - 20, size.height - 30);
    final arc = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 20
      ..strokeCap = StrokeCap.round
      ..color = const Color(0xFF1F1C18);
    canvas.drawArc(Rect.fromCircle(center: c, radius: r), math.pi * 1.17, math.pi * 0.66, false, arc);
    canvas.drawArc(Rect.fromCircle(center: c, radius: r), math.pi * 1.47, math.pi * 0.06, false,
        arc..color = const Color(0x553FBF7F));
    for (var i = -6; i <= 6; i++) {
      final a = -math.pi / 2 + i * (math.pi * 0.33 / 6);
      final d = Offset(math.cos(a), math.sin(a));
      canvas.drawLine(c + d * (r - 26), c + d * (r - (i % 3 == 0 ? 40 : 34)),
          Paint()
            ..strokeWidth = i == 0 ? 3 : 2
            ..color = i == 0 ? const Color(0xFF3FBF7F) : const Color(0xFF4A443C));
    }
    final a = -math.pi / 2 + pos.clamp(-1.0, 1.0) * math.pi * 0.33;
    canvas.drawLine(c, c + Offset(math.cos(a), math.sin(a)) * (r - 12),
        Paint()
          ..strokeWidth = 4
          ..strokeCap = StrokeCap.round
          ..color = color);
    canvas.drawCircle(c, 9, Paint()..color = color);
  }

  @override
  bool shouldRepaint(covariant _Gauge old) => old.pos != pos || old.color != color;
}
