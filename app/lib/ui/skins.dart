// Amp skins: each amp model's faceplate look. Chosen by the amp block's catalog key,
// with a generic fallback so new firmware amps never break an older app.
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

enum KnobStyle { chickenHead, goldCap, ring, cream, generic }

class AmpSkin {
  final String key;
  final String logo;
  final Color accent;
  final TextStyle Function(double size) logoFont;
  final Color panelColor, grilleColor, plateColor, labelColor, logoColor;
  final CustomPainter Function() panelTexture, grilleTexture;
  final KnobStyle knob;
  final String plateText;
  final Color pilot;
  /// Script logo (Yellowtail): drawn larger than the block-letter ones.
  final bool script;

  const AmpSkin({
    required this.key,
    required this.logo,
    required this.accent,
    required this.logoFont,
    required this.panelColor,
    required this.grilleColor,
    required this.plateColor,
    required this.labelColor,
    required this.logoColor,
    required this.panelTexture,
    required this.grilleTexture,
    required this.knob,
    required this.plateText,
    required this.pilot,
    this.script = false,
  });
}

TextStyle _yellowtail(double s) => GoogleFonts.yellowtail(fontSize: s);
TextStyle _cinzel(double s) => GoogleFonts.cinzel(fontSize: s, fontWeight: FontWeight.w700, letterSpacing: s * 0.06);
TextStyle _michroma(double s) => GoogleFonts.michroma(fontSize: s, letterSpacing: s * 0.22);

final Map<String, AmpSkin> skins = {
  'amp.ranchero57': AmpSkin(
    key: 'amp.ranchero57', logo: 'Ranchero', accent: const Color(0xFFE0A54A), logoFont: _yellowtail,
    panelColor: const Color(0xFFC9A467), grilleColor: const Color(0xFF5B3122), plateColor: const Color(0xFFD9D6CF),
    labelColor: const Color(0xFF3A2A1C), logoColor: const Color(0xFFF6EAD0),
    panelTexture: () => TwillPainter(const Color(0x29502814), const Color(0x1AFFF0C8)),
    grilleTexture: () => WeavePainter(const Color(0x1AFFDCAA), const Color(0x38000000)),
    knob: KnobStyle.chickenHead, plateText: 'MODEL 57 · 5 WATT', pilot: const Color(0xFFF0A530), script: true,
  ),
  'amp.albion': AmpSkin(
    key: 'amp.albion', logo: 'Albion', accent: const Color(0xFFD6B65E), logoFont: _cinzel,
    panelColor: const Color(0xFF141414), grilleColor: const Color(0xFFBDB39D), plateColor: const Color(0xFFC9A64C),
    labelColor: const Color(0xFF1D1608), logoColor: const Color(0xFFF7F3E8),
    panelTexture: () => DotsPainter(const Color(0x0DFFFFFF), 4),
    grilleTexture: () => TwillPainter(const Color(0x473C321E), const Color(0x2EFFFFFF)),
    knob: KnobStyle.goldCap, plateText: 'JTM · 50 WATT LEAD', pilot: const Color(0xFFE2412A),
  ),
  'amp.obsidian': AmpSkin(
    key: 'amp.obsidian', logo: 'OBSIDIAN', accent: const Color(0xFFFF4A3D), logoFont: _michroma,
    panelColor: const Color(0xFF121214), grilleColor: const Color(0xFF0C0C0D), plateColor: const Color(0xFF18181A),
    labelColor: const Color(0xFF8D8D93), logoColor: const Color(0xFFE9E9EC),
    panelTexture: () => DotsPainter(const Color(0x00000000), 4),
    grilleTexture: () => DotsPainter(const Color(0xFF2B2B2F), 7, radius: 1.4),
    knob: KnobStyle.ring, plateText: 'HG-100 · 3 CHANNEL', pilot: const Color(0xFFFF4A3D),
  ),
  'amp.capture': AmpSkin(
    key: 'amp.capture', logo: 'CAPTURE', accent: const Color(0xFF9D8CFF), logoFont: _michroma,
    panelColor: const Color(0xFF1B1A24), grilleColor: const Color(0xFF101017), plateColor: const Color(0xFF262433),
    labelColor: const Color(0xFFA9A4C8), logoColor: const Color(0xFFE6E2FF),
    panelTexture: () => DotsPainter(const Color(0x0DFFFFFF), 4),
    grilleTexture: () => DotsPainter(const Color(0xFF2A2840), 6, radius: 1.2),
    knob: KnobStyle.ring, plateText: 'NEURAL AMP MODEL · NAM A2', pilot: const Color(0xFF9D8CFF),
  ),
  'amp.velvet': AmpSkin(
    key: 'amp.velvet', logo: 'VELVET', accent: const Color(0xFF7FC4B0), logoFont: _cinzel,
    panelColor: const Color(0xFFE8E2D2), grilleColor: const Color(0xFF3B4A45), plateColor: const Color(0xFFB9BCC0),
    labelColor: const Color(0xFF26302D), logoColor: const Color(0xFFE8E2D2),
    panelTexture: () => DotsPainter(const Color(0x14000000), 5),
    grilleTexture: () => WeavePainter(const Color(0x1AFFFFFF), const Color(0x26000000)),
    knob: KnobStyle.cream, plateText: 'OVERDRIVE SPECIAL', pilot: const Color(0xFF6FE0B8),
  ),
  'amp.bluebird': AmpSkin(
    key: 'amp.bluebird', logo: 'Bluebird', accent: const Color(0xFF6FA8DC), logoFont: _yellowtail,
    panelColor: const Color(0xFF17171A), grilleColor: const Color(0xFF6E6C68), plateColor: const Color(0xFF1F1F22),
    labelColor: const Color(0xFFCFD3D8), logoColor: const Color(0xFFF2F4F7),
    panelTexture: () => DotsPainter(const Color(0x0AFFFFFF), 4),
    grilleTexture: () => WeavePainter(const Color(0x33FFFFFF), const Color(0x33000000)),
    knob: KnobStyle.generic, plateText: 'MODEL 65 · BLACK PANEL', pilot: const Color(0xFF4FA3FF), script: true,
  ),
  'amp.regent': AmpSkin(
    key: 'amp.regent', logo: 'REGENT', accent: const Color(0xFFC8884A), logoFont: _cinzel,
    panelColor: const Color(0xFF241A16), grilleColor: const Color(0xFF4A2E22), plateColor: const Color(0xFFB08A5A),
    labelColor: const Color(0xFF2A1A0E), logoColor: const Color(0xFFF1DDBF),
    panelTexture: () => TwillPainter(const Color(0x22000000), const Color(0x10FFE6C8)),
    grilleTexture: () => TwillPainter(const Color(0x30000000), const Color(0x24FFD7A8)),
    knob: KnobStyle.chickenHead, plateText: 'THIRTY · CLASS A', pilot: const Color(0xFFE2412A),
  ),
  'amp.sovereign': AmpSkin(
    key: 'amp.sovereign', logo: 'Sovereign', accent: const Color(0xFFE0C066), logoFont: _yellowtail,
    panelColor: const Color(0xFF101010), grilleColor: const Color(0xFF26262A), plateColor: const Color(0xFFCDB15A),
    labelColor: const Color(0xFF1D1608), logoColor: const Color(0xFFF7F3E8),
    panelTexture: () => DotsPainter(const Color(0x0DFFFFFF), 4),
    grilleTexture: () => WeavePainter(const Color(0x1FFFFFFF), const Color(0x40000000)),
    knob: KnobStyle.goldCap, plateText: 'MASTER LEAD · 100 WATT', pilot: const Color(0xFFE2412A), script: true,
  ),
  'amp.redwood': AmpSkin(
    key: 'amp.redwood', logo: 'REDWOOD', accent: const Color(0xFFD9653B), logoFont: _michroma,
    panelColor: const Color(0xFF3A2418), grilleColor: const Color(0xFF151313), plateColor: const Color(0xFF1C1A19),
    labelColor: const Color(0xFFD8C7B5), logoColor: const Color(0xFFF0E6DA),
    panelTexture: () => TwillPainter(const Color(0x1E000000), const Color(0x0EFFFFFF)),
    grilleTexture: () => DotsPainter(const Color(0xFF2E2A28), 6, radius: 1.3),
    knob: KnobStyle.ring, plateText: 'LEAD · 100 WATT', pilot: const Color(0xFFD9653B),
  ),
  'amp.titan': AmpSkin(
    key: 'amp.titan', logo: 'TITAN', accent: const Color(0xFF9FB4C8), logoFont: _michroma,
    panelColor: const Color(0xFF141416), grilleColor: const Color(0xFF1E1E22), plateColor: const Color(0xFFC7CACF),
    labelColor: const Color(0xFF1A1A1C), logoColor: const Color(0xFFF2F3F5),
    panelTexture: () => DotsPainter(const Color(0x0AFFFFFF), 4),
    grilleTexture: () => WeavePainter(const Color(0x14FFFFFF), const Color(0x40000000)),
    knob: KnobStyle.generic, plateText: 'BASS · 300 WATT', pilot: const Color(0xFF6FA8DC),
  ),
};

AmpSkin skinFor(String? key, String name) =>
    skins[key] ??
    AmpSkin(
      key: key ?? '', logo: name.toUpperCase(), accent: const Color(0xFF8AB4F8), logoFont: _michroma,
      panelColor: const Color(0xFF1E1E22), grilleColor: const Color(0xFF111114), plateColor: const Color(0xFF2A2A30),
      labelColor: const Color(0xFFA0A0A8), logoColor: Colors.white,
      panelTexture: () => DotsPainter(const Color(0x00000000), 4), grilleTexture: () => DotsPainter(const Color(0xFF26262B), 6),
      knob: KnobStyle.generic, plateText: '', pilot: const Color(0xFF8AB4F8),
    );

// ------------------------------------------------------------------ textures
class TwillPainter extends CustomPainter {
  TwillPainter(this.a, this.b);
  final Color a, b;
  @override
  void paint(Canvas canvas, Size size) {
    final pa = Paint()
      ..color = a
      ..strokeWidth = 2;
    final pb = Paint()
      ..color = b
      ..strokeWidth = 1;
    for (double x = -size.height; x < size.width; x += 5) {
      canvas.drawLine(Offset(x, size.height), Offset(x + size.height, 0), pa);
    }
    for (double x = 0; x < size.width + size.height; x += 6) {
      canvas.drawLine(Offset(x, size.height), Offset(x - size.height, 0), pb);
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}

class WeavePainter extends CustomPainter {
  WeavePainter(this.light, this.dark);
  final Color light, dark;
  @override
  void paint(Canvas canvas, Size size) {
    final l = Paint()..color = light;
    final d = Paint()..color = dark;
    for (double x = 0; x < size.width; x += 4) {
      canvas.drawRect(Rect.fromLTWH(x, 0, 1, size.height), l);
    }
    for (double y = 0; y < size.height; y += 4) {
      canvas.drawRect(Rect.fromLTWH(0, y, size.width, 1), d);
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}

class DotsPainter extends CustomPainter {
  DotsPainter(this.color, this.step, {this.radius = 1});
  final Color color;
  final double step, radius;
  @override
  void paint(Canvas canvas, Size size) {
    if (color.a == 0) return;
    final p = Paint()..color = color;
    for (double y = step / 2; y < size.height; y += step) {
      for (double x = step / 2; x < size.width; x += step) {
        canvas.drawCircle(Offset(x, y), radius, p);
      }
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}

/// Speaker cone for the cab screen.
class SpeakerPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final r = math.min(size.width, size.height) / 2;
    canvas.drawCircle(c, r, Paint()..color = const Color(0xFF3D332B));
    canvas.drawCircle(c, r - 3, Paint()..color = const Color(0xFF0C0A09));
    canvas.drawCircle(
        c,
        r * 0.92,
        Paint()
          ..shader = const RadialGradient(colors: [Color(0xFF2E2926), Color(0xFF1A1716), Color(0xFF121010)], stops: [0.2, 0.7, 1])
              .createShader(Rect.fromCircle(center: c, radius: r)));
    final ring = Paint()
      ..style = PaintingStyle.stroke
      ..color = const Color(0x22FFFFFF);
    for (final f in [0.85, 0.65, 0.45]) {
      canvas.drawCircle(c, r * f, ring);
    }
    canvas.drawCircle(
        c,
        r * 0.18,
        Paint()
          ..shader = const RadialGradient(colors: [Color(0xFF5A524C), Color(0xFF2B2522)])
              .createShader(Rect.fromCircle(center: c, radius: r * 0.18)));
  }

  @override
  bool shouldRepaint(covariant CustomPainter old) => false;
}
