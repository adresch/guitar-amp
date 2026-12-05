// Rotary knob: drag up/down to turn, double-tap to reset, value bubble while turning.
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'skins.dart';

class Knob extends StatefulWidget {
  const Knob({
    super.key,
    required this.norm,
    required this.label,
    required this.valueText,
    required this.onChanged,
    required this.onEnd,
    required this.defaultNorm,
    this.style = KnobStyle.generic,
    this.size = 46,
    this.labelColor = Colors.white70,
    this.accent = Colors.white,
  });

  final double norm, defaultNorm, size;
  final String label, valueText;
  final ValueChanged<double> onChanged;
  final VoidCallback onEnd;
  final KnobStyle style;
  final Color labelColor, accent;

  @override
  State<Knob> createState() => _KnobState();
}

class _KnobState extends State<Knob> {
  bool _dragging = false;
  double _start = 0, _startNorm = 0;

  void _set(double n) {
    final old = widget.norm;
    n = n.clamp(0.0, 1.0);
    if ((old - 0.5).sign != (n - 0.5).sign) HapticFeedback.selectionClick();   // detent at noon
    widget.onChanged(n);
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: widget.label,
      value: widget.valueText,
      increasedValue: 'more',
      decreasedValue: 'less',
      onIncrease: () => _set(widget.norm + 0.05),
      onDecrease: () => _set(widget.norm - 0.05),
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onDoubleTap: () {
          _set(widget.defaultNorm);
          widget.onEnd();
        },
        onVerticalDragStart: (d) => setState(() {
          _dragging = true;
          _start = d.globalPosition.dy;
          _startNorm = widget.norm;
        }),
        onVerticalDragUpdate: (d) => _set(_startNorm + (_start - d.globalPosition.dy) / 180),
        onVerticalDragEnd: (_) {
          setState(() => _dragging = false);
          widget.onEnd();
        },
        onVerticalDragCancel: () {
          if (!_dragging) return;
          setState(() => _dragging = false);
          widget.onEnd();
        },
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          SizedBox(
            width: widget.size + 12,
            height: widget.size + 12,
            child: Stack(clipBehavior: Clip.none, alignment: Alignment.center, children: [
              CustomPaint(
                size: Size.square(widget.size + 12),
                painter: _KnobPainter(widget.norm, widget.style, widget.accent),
              ),
              if (_dragging)
                Positioned(
                  top: -30,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    decoration: BoxDecoration(color: Colors.black87, borderRadius: BorderRadius.circular(8)),
                    child: Text(widget.valueText,
                        style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.w600)),
                  ),
                ),
            ]),
          ),
          const SizedBox(height: 4),
          Text(widget.label.toUpperCase(),
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: TextStyle(color: widget.labelColor, fontSize: 9.5, fontWeight: FontWeight.w700, letterSpacing: 1.1)),
        ]),
      ),
    );
  }
}

class _KnobPainter extends CustomPainter {
  _KnobPainter(this.norm, this.style, this.accent);
  final double norm;
  final KnobStyle style;
  final Color accent;

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final r = size.width / 2 - 6;
    const start = math.pi * 0.75, sweep = math.pi * 1.5;
    final angle = start + sweep * norm;

    if (style == KnobStyle.ring || style == KnobStyle.generic) {
      final track = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3.5
        ..strokeCap = StrokeCap.round
        ..color = const Color(0xFF2A2A2E);
      final rect = Rect.fromCircle(center: c, radius: r + 4);
      canvas.drawArc(rect, start, sweep, false, track);
      canvas.drawArc(rect, start, sweep * norm, false, track..color = accent);
    }

    canvas.drawCircle(c.translate(0, 3), r, Paint()..color = const Color(0x66000000));
    final colors = switch (style) {
      KnobStyle.chickenHead => [const Color(0xFF5A4636), const Color(0xFF2B1F17), const Color(0xFF140E0A)],
      KnobStyle.goldCap => [const Color(0xFF2A2A2A), const Color(0xFF111111), const Color(0xFF050505)],
      KnobStyle.cream => [const Color(0xFFFFF6E0), const Color(0xFFE2D3B0), const Color(0xFFA8957A)],
      _ => [const Color(0xFF3A3A3E), const Color(0xFF18181B), const Color(0xFF0A0A0B)],
    };
    canvas.drawCircle(
        c,
        r,
        Paint()
          ..shader = RadialGradient(center: const Alignment(-0.3, -0.4), colors: colors, stops: const [0, 0.55, 1])
              .createShader(Rect.fromCircle(center: c, radius: r)));
    if (style == KnobStyle.goldCap) {
      canvas.drawCircle(
          c,
          r * 0.42,
          Paint()
            ..shader = const RadialGradient(colors: [Color(0xFFF1DC98), Color(0xFFC8A447), Color(0xFF7B5D1C)])
                .createShader(Rect.fromCircle(center: c, radius: r * 0.42)));
    }
    final dir = Offset(math.cos(angle), math.sin(angle));
    final pointer = Paint()
      ..strokeWidth = 2.4
      ..strokeCap = StrokeCap.round
      ..color = switch (style) {
        KnobStyle.chickenHead => const Color(0xFFF3E6C8),
        KnobStyle.cream => const Color(0xFF3A2A14),
        KnobStyle.goldCap => const Color(0xFFF7F0DC),
        _ => accent,
      };
    canvas.drawLine(c + dir * (r * 0.35), c + dir * (r * 0.9), pointer);
  }

  @override
  bool shouldRepaint(covariant _KnobPainter old) => old.norm != norm || old.style != style || old.accent != accent;
}
