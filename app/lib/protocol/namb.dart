// Neural captures: .nam (Neural Amp Modeler's JSON) to .namb (TONE3000's compact binary), the
// format the amp stores and plays (firmware/daisy/core/capture.h).
//
// The converter is a port of TONE3000's nam2namb (github.com/tone-3000/nam-binary-loader, by way of
// the TypeScript port in github.com/tone-3000/t3k-diy-pedal, app/src/lib/namb.ts), MIT License,
// Copyright (c) 2026 TONE3000. Format version 1, little-endian.
//
// The amp runs A2-Lite only: an A2 capture (a "SlimmableContainer" holding A2-Lite and A2-Full)
// is converted at its smallest size; an older A1 capture can't run on the amp's processor.
import 'dart:convert';
import 'dart:typed_data';

class CaptureFormatError implements Exception {
  final String message;
  CaptureFormatError(this.message);
  @override
  String toString() => message;
}

/// The A2-Lite shape the amp's engine runs.
const a2LiteWeightCount = 1871;

/// A file ready to upload: the .namb bytes and what the app shows about it.
class CaptureFile {
  final Uint8List namb;
  final double? loudnessDb;
  const CaptureFile(this.namb, this.loudnessDb);
}

/// Converts a .nam (JSON) or checks a .namb, and returns an A2-Lite .namb for the amp.
/// Throws [CaptureFormatError] with a message for the user when the file can't run on the amp.
CaptureFile captureFromFile(Uint8List file) {
  if (file.length >= 4 && ByteData.sublistView(file).getUint32(0, Endian.little) == _magic) {
    final info = nambInfo(file);
    _checkA2Lite(info.architecture, info.weightCount, info.channels);
    return CaptureFile(file, info.loudnessDb);
  }
  Object? json;
  try {
    json = jsonDecode(utf8.decode(file, allowMalformed: true));
  } catch (_) {
    throw CaptureFormatError('This isn\'t a NAM capture (.nam or .namb).');
  }
  if (json is! Map<String, dynamic> || json['architecture'] == null) {
    throw CaptureFormatError('This isn\'t a NAM capture (.nam or .namb).');
  }
  final namb = convertNamToNamb(json);
  final info = nambInfo(namb);
  _checkA2Lite(info.architecture, info.weightCount, info.channels);
  return CaptureFile(namb, info.loudnessDb);
}

void _checkA2Lite(int arch, int weights, int channels) {
  if (arch == _archIds['WaveNet'] && weights == a2LiteWeightCount && channels == 3) return;
  if (arch == _archIds['WaveNet'] && weights > 10000) {
    throw CaptureFormatError('This is an A1 (or A2-Full only) capture. The amp plays A2 captures: '
        'download the A2 version of this capture from TONE3000.');
  }
  throw CaptureFormatError('This capture uses a model the amp can\'t run. '
      'The amp plays A2 captures (A2-Lite size).');
}

/// What the amp checks in a .namb header (see namb_reader.c).
class NambInfo {
  final int architecture, weightCount, channels;
  final double sampleRate;
  final double? loudnessDb;
  const NambInfo(this.architecture, this.weightCount, this.channels, this.sampleRate, this.loudnessDb);
}

NambInfo nambInfo(Uint8List d) {
  if (d.length < 88) throw CaptureFormatError('The capture file is cut short.');
  final b = ByteData.sublistView(d);
  if (b.getUint32(0, Endian.little) != _magic) throw CaptureFormatError('Not a .namb file.');
  if (b.getUint16(4, Endian.little) != _formatVersion) throw CaptureFormatError('Unknown .namb version.');
  if (b.getUint32(8, Endian.little) != d.length) throw CaptureFormatError('The capture file is cut short.');
  if (_crc32(d) != b.getUint32(24, Endian.little)) throw CaptureFormatError('The capture file is damaged (CRC).');
  final flags = d[35];
  final loud = b.getFloat64(44, Endian.little);
  final arch = d[80];
  var channels = 0;
  if (arch == _archIds['WaveNet'] && d.length > 84 + 4 + 12) {
    // WaveNet config at 84: in_channels, has_head, num_layer_arrays, has_condition_dsp, then layer
    // array 0: input_size, condition_size, head_size, channels (u16 each).
    if (d[87] == 0) channels = b.getUint16(84 + 4 + 6, Endian.little);
  }
  return NambInfo(arch, b.getUint32(16, Endian.little), channels, b.getFloat64(36, Endian.little),
      (flags & _metaHasLoudness) != 0 && loud.isFinite && loud > -100 && loud <= 0 ? loud : null);
}

// ---------------------------------------------------------------- converter

const _magic = 0x4E414D42; // "NAMB"
const _formatVersion = 1;
const _archIds = {'Linear': 0, 'ConvNet': 1, 'LSTM': 2, 'WaveNet': 3};
// NAM/activations.h ActivationType order
const _activationTypes = {
  'Tanh': 0, 'Hardtanh': 1, 'Fasttanh': 2, 'ReLU': 3, 'LeakyReLU': 4, 'PReLU': 5, 'Sigmoid': 6,
  'SiLU': 7, 'Hardswish': 8, 'LeakyHardtanh': 9, 'LeakyHardTanh': 9, 'Softsign': 10,
};
const _gatingNone = 0, _gatingGated = 1, _gatingBlended = 2;
const _metaHasLoudness = 0x01, _metaHasInputLevel = 0x02, _metaHasOutputLevel = 0x04;

class _Writer {
  var _buf = Uint8List(4096);
  var _len = 0;

  void _ensure(int n) {
    if (_len + n <= _buf.length) return;
    var cap = _buf.length * 2;
    while (cap < _len + n) {
      cap *= 2;
    }
    _buf = Uint8List(cap)..setRange(0, _len, _buf);
  }

  ByteData get _view => ByteData.sublistView(_buf);
  void u8(int v) { _ensure(1); _buf[_len++] = v & 0xFF; }
  void u16(int v) { _ensure(2); _view.setUint16(_len, v & 0xFFFF, Endian.little); _len += 2; }
  void u32(int v) { _ensure(4); _view.setUint32(_len, v & 0xFFFFFFFF, Endian.little); _len += 4; }
  void i32(int v) { _ensure(4); _view.setInt32(_len, v, Endian.little); _len += 4; }
  void f32(num v) { _ensure(4); _view.setFloat32(_len, v.toDouble(), Endian.little); _len += 4; }
  void f64(num v) { _ensure(8); _view.setFloat64(_len, v.toDouble(), Endian.little); _len += 8; }
  void zeros(int n) { _ensure(n); _len += n; }
  void setU32(int at, int v) => _view.setUint32(at, v, Endian.little);
  void setU16(int at, int v) => _view.setUint16(at, v, Endian.little);
  int get position => _len;
  Uint8List bytes() => Uint8List.fromList(_buf.sublist(0, _len));
}

int _crc32(Uint8List d) {
  var crc = 0xFFFFFFFF;
  for (var i = 0; i < d.length; i++) {
    if (i >= 24 && i < 28) continue; // the checksum field itself
    var c = (crc ^ d[i]) & 0xFF;
    for (var k = 0; k < 8; k++) {
      c = (c & 1) != 0 ? (c >> 1) ^ 0xEDB88320 : c >> 1;
    }
    crc = c ^ (crc >> 8);
  }
  return (crc ^ 0xFFFFFFFF) & 0xFFFFFFFF;
}

int _activationId(Object? name) {
  final id = _activationTypes[name];
  if (id == null) throw CaptureFormatError('Unknown activation type: $name');
  return id;
}

void _writeActivation(_Writer w, Object? act) {
  int type;
  final params = <num>[];
  if (act is String) {
    type = _activationId(act);
    if (act == 'LeakyHardtanh' || act == 'LeakyHardTanh') params.addAll([-1.0, 1.0, 0.01, 0.01]);
  } else if (act is Map) {
    type = _activationId(act['type']);
    if (type == _activationTypes['LeakyReLU']) {
      params.add((act['negative_slope'] as num?) ?? 0.01);
    } else if (type == _activationTypes['PReLU']) {
      if (act['negative_slope'] != null) {
        params.add(act['negative_slope'] as num);
      } else if (act['negative_slopes'] is List) {
        params.addAll((act['negative_slopes'] as List).cast<num>());
      }
    } else if (type == _activationTypes['LeakyHardtanh']) {
      params.addAll([
        (act['min_val'] as num?) ?? -1.0, (act['max_val'] as num?) ?? 1.0,
        (act['min_slope'] as num?) ?? 0.01, (act['max_slope'] as num?) ?? 0.01,
      ]);
    }
  } else {
    throw CaptureFormatError('Invalid activation config');
  }
  if (params.length > 255) throw CaptureFormatError('Activation has too many parameters');
  w.u8(type);
  w.u8(params.length);
  for (final p in params) {
    w.f32(p);
  }
}

void _writeFilm(_Writer w, Map layer, String key) {
  final film = layer[key];
  if (film == null || film == false) {
    w.u8(0); // not active
    w.u8(0);
    w.u16(1); // groups
    return;
  }
  final f = film as Map;
  var flags = 0;
  if ((f['active'] as bool?) ?? true) flags |= 0x01;
  if ((f['shift'] as bool?) ?? true) flags |= 0x02;
  w.u8(flags);
  w.u8(0);
  w.u16((f['groups'] as int?) ?? 1);
}

int _gatingMode(Object? s) => switch (s) {
      'gated' => _gatingGated,
      'blended' => _gatingBlended,
      'none' => _gatingNone,
      _ => throw CaptureFormatError('Invalid gating_mode: $s'),
    };

List<int> _gatingModes(Map layer, int n) {
  final gm = layer['gating_mode'];
  if (gm != null) {
    if (gm is List) return [for (final g in gm) _gatingMode(g)];
    return List.filled(n, _gatingMode(gm));
  }
  if (layer['gated'] != null) return List.filled(n, layer['gated'] == true ? _gatingGated : _gatingNone);
  return List.filled(n, _gatingNone);
}

void _writeMetadata(_Writer w, Map model) {
  final parts = ((model['version'] as String?) ?? '0.0.0').split('.').map((s) => int.tryParse(s) ?? 0).toList();
  for (var i = 0; i < 3; i++) {
    w.u8(i < parts.length ? parts[i] : 0);
  }
  var flags = 0;
  num loudness = 0, inputLevel = 0, outputLevel = 0;
  final meta = model['metadata'];
  if (meta is Map) {
    if (meta['loudness'] != null) { flags |= _metaHasLoudness; loudness = meta['loudness'] as num; }
    if (meta['input_level_dbu'] != null) { flags |= _metaHasInputLevel; inputLevel = meta['input_level_dbu'] as num; }
    if (meta['output_level_dbu'] != null) { flags |= _metaHasOutputLevel; outputLevel = meta['output_level_dbu'] as num; }
  }
  w.u8(flags);
  w.f64((model['sample_rate'] as num?) ?? -1.0);
  w.f64(loudness);
  w.f64(inputLevel);
  w.f64(outputLevel);
  w.zeros(12);
}

void _collectWeights(Map model, List<num> out) {
  final config = model['config'];
  if (model['architecture'] == 'WaveNet' && config is Map && config['condition_dsp'] != null) {
    _collectWeights(config['condition_dsp'] as Map, out);
  }
  final ws = model['weights'];
  if (ws is List) out.addAll(ws.cast<num>());
}

void _writeLinear(_Writer w, Map c) {
  w.i32(c['receptive_field'] as int);
  w.u8(c['bias'] == true ? 1 : 0);
  w.u8((c['in_channels'] as int?) ?? 1);
  w.u8((c['out_channels'] as int?) ?? 1);
  w.u8(0);
}

void _writeLstm(_Writer w, Map c) {
  w.u16(c['num_layers'] as int);
  w.u16(c['input_size'] as int);
  w.u16(c['hidden_size'] as int);
  w.u8((c['in_channels'] as int?) ?? 1);
  w.u8((c['out_channels'] as int?) ?? 1);
  w.u16(0);
}

void _writeConvnet(_Writer w, Map c) {
  final dil = (c['dilations'] as List).cast<int>();
  w.u16(c['channels'] as int);
  w.u8(c['batchnorm'] == true ? 1 : 0);
  w.u8(dil.length);
  w.u16((c['groups'] as int?) ?? 1);
  w.u8((c['in_channels'] as int?) ?? 1);
  w.u8((c['out_channels'] as int?) ?? 1);
  _writeActivation(w, c['activation']);
  for (final d in dil) {
    w.i32(d);
  }
}

void _writeWavenet(_Writer w, Map model) {
  final config = model['config'] as Map;
  final layers = (config['layers'] as List).cast<Map>();
  final cdsp = config['condition_dsp'];
  w.u8((config['in_channels'] as int?) ?? 1);
  w.u8(config['head'] != null ? 1 : 0);
  w.u8(layers.length);
  w.u8(cdsp != null ? 1 : 0);
  if (cdsp != null) {
    final cw = <num>[];
    _collectWeights(cdsp as Map, cw);
    w.u32(cw.length);
    _writeMetadata(w, cdsp);
    _writeModel(w, cdsp);
  }
  for (final layer in layers) {
    final channels = layer['channels'] as int;
    final bottleneck = (layer['bottleneck'] as int?) ?? channels;
    final dilations = (layer['dilations'] as List).cast<int>();
    final n = dilations.length;
    List<int> kernels;
    if (layer['kernel_sizes'] is List) {
      kernels = (layer['kernel_sizes'] as List).cast<int>();
    } else if (layer['kernel_size'] != null) {
      kernels = List.filled(n, layer['kernel_size'] as int);
    } else {
      throw CaptureFormatError('Layer array missing kernel_size');
    }
    if (kernels.length != n) throw CaptureFormatError('kernel_sizes length does not match dilations');

    int headSize, headKernel = 1;
    bool headBias;
    final head = layer['head'];
    if (head is Map) {
      headSize = head['out_channels'] as int;
      headKernel = head['kernel_size'] as int;
      headBias = head['bias'] == true;
    } else if (layer['head_size'] != null) {
      headSize = layer['head_size'] as int;
      headBias = layer['head_bias'] == true;
    } else {
      throw CaptureFormatError("Layer array missing 'head' or 'head_size'");
    }

    w.u16(layer['input_size'] as int);
    w.u16(layer['condition_size'] as int);
    w.u16(headSize);
    w.u16(channels);
    w.u16(bottleneck);
    w.u16(headKernel);
    w.u8(headBias ? 1 : 0);
    w.u8(n);
    w.u16((layer['groups_input'] as int?) ?? 1);
    w.u16((layer['groups_input_mixin'] as int?) ?? 1);

    var l1Active = true, l1Groups = 1;
    final l1 = layer['layer1x1'];
    if (l1 is Map) {
      l1Active = l1['active'] == true;
      l1Groups = l1['groups'] as int;
    }
    w.u8(l1Active ? 1 : 0);
    w.u16(l1Groups);
    w.u8(0);

    var h1Active = false, h1Out = channels, h1Groups = 1;
    final h1 = layer['head1x1'];
    if (h1 is Map) {
      h1Active = h1['active'] == true;
      h1Out = h1['out_channels'] as int;
      h1Groups = h1['groups'] as int;
    }
    w.u8(h1Active ? 1 : 0);
    w.u16(h1Out);
    w.u16(h1Groups);
    w.u8(0);

    for (final key in const [
      'conv_pre_film', 'conv_post_film', 'input_mixin_pre_film', 'input_mixin_post_film',
      'activation_pre_film', 'activation_post_film', 'layer1x1_post_film', 'head1x1_post_film',
    ]) {
      _writeFilm(w, layer, key);
    }
    for (final d in dilations) {
      w.i32(d);
    }
    for (final k in kernels) {
      w.u16(k);
    }
    final act = layer['activation'];
    if (act is List) {
      for (final a in act) {
        _writeActivation(w, a);
      }
    } else {
      for (var i = 0; i < n; i++) {
        _writeActivation(w, act);
      }
    }
    final gating = _gatingModes(layer, n);
    for (final g in gating) {
      w.u8(g);
    }
    for (var i = 0; i < n; i++) {
      if (gating[i] != _gatingNone) {
        final sec = layer['secondary_activation'];
        if (sec != null) {
          _writeActivation(w, sec is List ? sec[i] : sec);
        } else {
          w.u8(_activationTypes['Sigmoid']!);
          w.u8(0);
        }
      } else {
        w.u8(_activationTypes['Tanh']!); // ignored when not gated
        w.u8(0);
      }
    }
  }
}

void _writeModel(_Writer w, Map model) {
  final arch = _archIds[model['architecture']];
  if (arch == null) throw CaptureFormatError('Unknown model architecture: ${model['architecture']}');
  w.u8(arch);
  w.u8(0);
  final sizeAt = w.position;
  w.u16(0);
  final start = w.position;
  final config = model['config'] as Map;
  switch (arch) {
    case 0:
      _writeLinear(w, config);
    case 1:
      _writeConvnet(w, config);
    case 2:
      _writeLstm(w, config);
    case 3:
      _writeWavenet(w, model);
  }
  final size = w.position - start;
  if (size > 65535) throw CaptureFormatError('Model config too large');
  w.setU16(sizeAt, size);
}

/// An A2 capture holds several sizes of one model. Picks the first whose max_value exceeds
/// [slim] (0 = the smallest, A2-Lite), as NeuralAmpModelerCore's ContainerModel does. Metadata
/// (loudness, calibration levels) always comes from the container.
Map<String, dynamic> resolveSlimmableContainer(Map<String, dynamic> model, [double slim = 0.0]) {
  final subs = (model['config'] as Map?)?['submodels'];
  if (subs is! List || subs.isEmpty) throw CaptureFormatError('SlimmableContainer without submodels');
  var active = subs.length - 1;
  for (var i = 0; i < subs.length; i++) {
    if (slim < ((subs[i] as Map)['max_value'] as num)) {
      active = i;
      break;
    }
  }
  final selected = Map<String, dynamic>.from((subs[active] as Map)['model'] as Map);
  for (final k in const ['version', 'sample_rate']) {
    if (model[k] != null && selected[k] == null) selected[k] = model[k];
  }
  selected['metadata'] = model['metadata'] ?? <String, dynamic>{};
  return selected;
}

/// .nam JSON to .namb bytes (any architecture the format knows).
Uint8List convertNamToNamb(Map<String, dynamic> nam, [double slim = 0.0]) {
  var model = nam;
  if (model['architecture'] == 'SlimmableContainer') model = resolveSlimmableContainer(model, slim);
  final w = _Writer();
  w.u32(_magic);
  w.u16(_formatVersion);
  w.u16(0); // flags
  final sizeAt = w.position;
  w.u32(0);
  final weightsAt = w.position;
  w.u32(0);
  final countAt = w.position;
  w.u32(0);
  final modelSizeAt = w.position;
  w.u32(0);
  w.u32(0); // CRC, backpatched
  w.u32(0); // reserved
  _writeMetadata(w, model);
  final modelStart = w.position;
  _writeModel(w, model);
  final modelSize = w.position - modelStart;
  while (w.position % 4 != 0) {
    w.u8(0);
  }
  final weightsOffset = w.position;
  final weights = <num>[];
  _collectWeights(model, weights);
  for (final x in weights) {
    w.f32(x);
  }
  w.setU32(sizeAt, w.position);
  w.setU32(weightsAt, weightsOffset);
  w.setU32(countAt, weights.length);
  w.setU32(modelSizeAt, modelSize);
  final out = w.bytes();
  ByteData.sublistView(out).setUint32(24, _crc32(out), Endian.little);
  return out;
}
