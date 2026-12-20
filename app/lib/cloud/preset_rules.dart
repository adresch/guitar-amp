// The amp's chain rules for key-based presets: what Claude is told about the blocks, and the check
// of what it answers. Uses the catalog the connected amp reports, so the rules always match its firmware.
import '../protocol/protocol.dart';

const cpuBudget = 900; // sum of cpuCost over all used slots, enabled or not (protocol §3.3)
const nameMax = 23; // char[24] with its terminating zero

const _units = {0: '', 1: 'dB', 2: 'ms', 3: 'Hz', 4: '%', 5: 'note', 6: 'choice', 7: 'file', 8: '0-10 knob'};

/// A block that does nothing without a file uploaded to the amp (the Capture amp).
bool needsFile(BlockDesc b) => b.key == 'amp.capture' || b.params.any((p) => p.unit == Units.file && p.min > 0);

/// Blocks Claude may use: everything that works without a file on the amp.
List<BlockDesc> generatable(List<BlockDesc> catalog) => [for (final b in catalog) if (!needsFile(b)) b];

String _num(double v) => v == v.roundToDouble() ? v.toInt().toString() : v.toString();

/// The catalog as compact text for the system prompt.
String describeCatalog(List<BlockDesc> catalog) {
  final lines = <String>[];
  final blocks = generatable(catalog);
  for (var cat = 1; cat <= 9; cat++) {
    final inCat = blocks.where((b) => b.category == cat).toList();
    if (inCat.isEmpty) continue;
    lines.add('## ${inCat.first.categoryName}');
    for (final b in inCat) {
      lines.add('- `${b.key}` "${b.name}" (cpu ${b.cpuCost})');
      for (final p in b.params) {
        if (p.unit == Units.file) continue; // file references: the user picks files on the amp
        final range = p.enumLabels.isNotEmpty
            ? 'choice: ${[for (var i = 0; i < p.enumLabels.length; i++) '$i=${p.enumLabels[i]}'].join(', ')}'
            : '${_num(p.min)}..${_num(p.max)} ${_units[p.unit] ?? ''}'.trimRight();
        lines.add('    - `${p.key}` ${p.name}: $range; default ${_num(p.def)}');
      }
    }
  }
  return lines.join('\n');
}

double _value(Object? v, double d) => v is num && v.isFinite ? v.toDouble() : d;

/// Checks a key-based preset against the catalog and the chain limits. Returns the cleaned preset
/// (every parameter filled in, values clamped) and the problems found. With [strict] (Claude's answer)
/// unknown blocks and parameters are problems to report back; otherwise they are dropped quietly.
({Map<String, dynamic> preset, List<String> errors}) normalizePreset(Map<String, dynamic> preset, List<BlockDesc> catalog,
    {required bool strict}) {
  final byKey = {for (final b in catalog) b.key: b};
  final errors = <String>[];
  var name = '${preset['name'] ?? ''}'.trim();
  if (name.isEmpty) name = 'Untitled';
  if (name.length > nameMax) name = name.substring(0, nameMax);
  var slots = (preset['slots'] as List? ?? const []).whereType<Map>().toList();
  if (slots.length > slotCount) {
    errors.add('The chain has ${slots.length} blocks; the amp has only $slotCount slots.');
    slots = slots.sublist(0, slotCount);
  }
  var amps = 0, cabs = 0, cpu = 0;
  final out = <Map<String, dynamic>>[];
  for (var i = 0; i < slots.length; i++) {
    final s = slots[i];
    final key = '${s['block'] ?? ''}';
    final b = byKey[key];
    if (b == null) {
      if (strict) errors.add('Slot ${i + 1}: unknown block `$key`.');
      continue;
    }
    if (strict && needsFile(b)) {
      errors.add('Slot ${i + 1}: `$key` needs a capture file on the amp; use a modelled amp.');
      continue;
    }
    var given = <String, Object?>{};
    final raw = s['params'];
    if (raw is List) {
      // Claude's form: [{"key": ..., "value": ...}]
      for (final p in raw.whereType<Map>()) {
        given['${p['key']}'] = p['value'];
      }
    } else if (raw is Map) {
      given = raw.map((k, v) => MapEntry('$k', v));
    }
    final values = <String, double>{
      for (final p in b.params) p.key: p.unit == Units.file && strict ? p.def : p.clamp(_value(given[p.key], p.def)),
    };
    if (strict) {
      for (final k in given.keys) {
        if (b.paramIndex(k) < 0) errors.add('Slot ${i + 1}: `$key` has no parameter `$k`.');
      }
    }
    if (b.category == 3) amps++;
    if (b.category == 4) cabs++;
    cpu += b.cpuCost;
    out.add({'block': key, 'enabled': s['enabled'] != false, 'params': values});
  }
  if (amps > 1) errors.add('The chain has more than one amp block; the amp allows one.');
  if (cabs > 1) errors.add('The chain has more than one cab block; the amp allows one.');
  if (cpu > cpuBudget) {
    errors.add('The chain costs $cpu CPU; the limit is $cpuBudget (bypassed blocks count too). Remove or swap blocks.');
  }
  return (
    preset: {
      'name': name,
      'tempo_bpm': _value(preset['tempo_bpm'], 120).clamp(30.0, 300.0),
      'level_db': _value(preset['level_db'], 0).clamp(-20.0, 6.0),
      'slots': out,
    },
    errors: errors,
  );
}

/// CPU cost of a key-based preset on this amp (blocks it doesn't know count as 0).
int presetCpu(Map<String, dynamic> preset, List<BlockDesc> catalog) {
  final byKey = {for (final b in catalog) b.key: b};
  return (preset['slots'] as List? ?? const []).whereType<Map>().fold(0, (n, s) => n + (byKey['${s['block']}']?.cpuCost ?? 0));
}
