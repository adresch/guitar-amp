// Share a preset (QR code, copy the code, share or save a .pamp file) and import one (paste, scan, open).
import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'package:share_plus/share_plus.dart';

import '../cloud/cloud_api.dart';
import '../cloud/library.dart';
import '../cloud/preset_json.dart';
import '../protocol/protocol.dart';
import '../share/preset_share.dart';
import 'common.dart';

/// The camera scanner exists on phones, macOS and in the browser, not on Windows or Linux.
bool get _canScan =>
    kIsWeb ||
    defaultTargetPlatform == TargetPlatform.android ||
    defaultTargetPlatform == TargetPlatform.iOS ||
    defaultTargetPlatform == TargetPlatform.macOS;

/// A system share sheet (Messages, WhatsApp, AirDrop...) exists on phones, macOS and most browsers.
bool get _canShareSheet => _canScan;

void _snack(BuildContext context, String text) => ScaffoldMessenger.of(context)
  ..clearSnackBars()
  ..showSnackBar(SnackBar(content: Text(text), behavior: SnackBarBehavior.floating));

// --------------------------------------------------------------------------------------------- share

/// The sound playing now (unsaved edits included).
Future<void> shareCurrentSound(BuildContext context) async {
  final c = AmpScope.of(context);
  final p = c.edit;
  if (p == null) return;
  await showShareSheet(context, exportPreset(p, c));
}

/// A stored preset. The one playing is shared as you hear it, edits included.
Future<void> sharePresetSlot(BuildContext context, int i) async {
  final c = AmpScope.of(context);
  Preset? p;
  await runAction(context, () async => p = i == c.current && c.edit != null ? c.edit : await c.readPreset(i));
  if (p == null || !context.mounted) return;
  await showShareSheet(context, exportPreset(p!, c));
}

Future<void> showShareSheet(BuildContext context, ShareExport ex) async {
  final code = ex.code;
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Palette.card,
    builder: (ctx) => SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Share “${ex.name}”', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          const SizedBox(height: 16),
          Center(
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(14)),
              child: QrImageView(
                data: code,
                size: 240,
                backgroundColor: Colors.white,
                errorCorrectionLevel: QrErrorCorrectLevel.L,
                semanticsLabel: 'QR code of the preset',
              ),
            ),
          ),
          const SizedBox(height: 10),
          const Text('Scan it in the Pocket amp app: Presets → Import.',
              textAlign: TextAlign.center, style: TextStyle(color: Palette.muted, fontSize: 13)),
          for (final n in ex.notes)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Icon(Icons.info_outline, size: 16, color: Palette.muted),
                const SizedBox(width: 8),
                Expanded(child: Text(n, style: const TextStyle(color: Palette.muted, fontSize: 13))),
              ]),
            ),
          const SizedBox(height: 18),
          Wrap(alignment: WrapAlignment.center, spacing: 8, runSpacing: 8, children: [
            OutlinedButton.icon(
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: code));
                if (ctx.mounted) _snack(ctx, 'Preset code copied. Paste it in a message.');
              },
              icon: const Icon(Icons.copy),
              label: const Text('Copy code'),
            ),
            if (_canShareSheet)
              Builder(
                builder: (bctx) => OutlinedButton.icon(
                  onPressed: () async {
                    final box = bctx.findRenderObject() as RenderBox?;
                    await SharePlus.instance.share(ShareParams(
                      text: '${ex.name}: a Pocket amp preset. Open the app, Presets → Import, and paste this:\n$code',
                      subject: '${ex.name} (Pocket amp preset)',
                      files: [XFile.fromData(ex.fileBytes, name: ex.fileName, mimeType: 'application/json')],
                      fileNameOverrides: [ex.fileName],
                      sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size,
                    ));
                  },
                  icon: const Icon(Icons.ios_share),
                  label: const Text('Share…'),
                ),
              ),
            OutlinedButton.icon(
              onPressed: () async {
                try {
                  final saved = await FilePicker.saveFile(
                    fileName: ex.fileName,
                    bytes: ex.fileBytes,
                    mimeType: 'application/json',
                    dialogTitle: 'Save the preset',
                  );
                  if (saved != null && ctx.mounted) _snack(ctx, 'Saved ${ex.fileName}');
                } catch (e) {
                  if (ctx.mounted) _snack(ctx, 'Couldn\'t save the file: $e');
                }
              },
              icon: const Icon(Icons.save_alt),
              label: const Text('Save file'),
            ),
          ]),
        ]),
      ),
    ),
  );
}

// -------------------------------------------------------------------------------------------- import

/// Paste a code, scan a QR code or open a .pamp file, then load the preset on the amp or keep it in
/// the song library. [onLoaded] runs after it was loaded on the amp.
Future<void> importPreset(BuildContext context, {VoidCallback? onLoaded}) async {
  final how = await showModalBottomSheet<String>(
    context: context,
    backgroundColor: Palette.card,
    builder: (ctx) => SafeArea(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Padding(
          padding: EdgeInsets.fromLTRB(20, 16, 20, 4),
          child: Align(alignment: Alignment.centerLeft, child: Text('Import a preset', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600))),
        ),
        ListTile(leading: const Icon(Icons.content_paste), title: const Text('Paste a code'), onTap: () => Navigator.pop(ctx, 'paste')),
        if (_canScan)
          ListTile(leading: const Icon(Icons.qr_code_scanner), title: const Text('Scan a QR code'), onTap: () => Navigator.pop(ctx, 'scan')),
        ListTile(leading: const Icon(Icons.file_open_outlined), title: const Text('Open a .pamp file'), onTap: () => Navigator.pop(ctx, 'file')),
      ]),
    ),
  );
  if (how == null || !context.mounted) return;
  final Future<String?> pending;
  if (how == 'paste') {
    pending = _pasteDialog(context);
  } else if (how == 'scan') {
    pending = Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const _ScanPage()));
  } else {
    pending = _openFile(context);
  }
  final text = await pending;
  if (text == null || !context.mounted) return;
  final Map<String, dynamic> json;
  try {
    json = decodeShared(text);
  } on FormatException catch (e) {
    _snack(context, e.message);
    return;
  }
  await _preview(context, json, onLoaded);
}

Future<String?> _pasteDialog(BuildContext context) async {
  final clip = (await Clipboard.getData(Clipboard.kTextPlain))?.text ?? '';
  final ctl = TextEditingController(text: clip.contains(shareCodePrefix) ? clip.trim() : '');
  if (!context.mounted) return null;
  return showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Paste a preset code'),
      content: SizedBox(
        width: 480, // a code is one long word: without a width the dialog stretches across a desktop window
        child: TextField(
          controller: ctl,
          autofocus: true,
          minLines: 3,
          maxLines: 6,
          style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
          decoration: const InputDecoration(hintText: 'pamp1:…', border: OutlineInputBorder()),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(ctx, ctl.text), child: const Text('Import')),
      ],
    ),
  );
}

Future<String?> _openFile(BuildContext context) async {
  final f = await FilePicker.pickFile(type: FileType.custom, allowedExtensions: [presetFileExtension, 'json']);
  if (f == null) return null;
  final bytes = await f.readAsBytes();
  if (bytes.length > 256 * 1024) {
    if (context.mounted) _snack(context, 'This file is too large to be a preset.');
    return null;
  }
  return utf8.decode(bytes, allowMalformed: true);
}

Future<void> _preview(BuildContext context, Map<String, dynamic> json, VoidCallback? onLoaded) async {
  final c = AmpScope.of(context);
  if (!context.mounted) return;
  final conv = presetFromJson(json, c);
  final song = '${json['song'] ?? ''}', artist = '${json['artist'] ?? ''}';
  final chain = [
    for (final s in conv.preset.slots)
      if (!s.isEmpty) '${c.block(s.typeId)?.name ?? '?'}${s.enabled ? '' : ' (off)'}',
  ];
  final action = await showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(conv.preset.name),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (song.isNotEmpty || artist.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text([song, artist].where((s) => s.isNotEmpty).join(' — '), style: const TextStyle(color: Palette.muted)),
          ),
        Text(chain.isEmpty ? 'No blocks this amp knows.' : chain.join(' → ')),
        if (conv.skipped.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Text('Not on this amp, left out: ${conv.skipped.join(', ')}', style: const TextStyle(color: Palette.muted, fontSize: 13)),
          ),
      ]),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
        TextButton(onPressed: () => Navigator.pop(ctx, 'library'), child: const Text('Save to library')),
        FilledButton(onPressed: chain.isEmpty ? null : () => Navigator.pop(ctx, 'amp'), child: const Text('Load to the amp')),
      ],
    ),
  );
  if (!context.mounted || action == null) return;
  if (action == 'library') {
    await runAction(context, () async {
      final entry = NewEntry(preset: json, name: conv.preset.name, song: song, artist: artist, origin: 'shared');
      try {
        final lib = await activeLibrary();
        await lib.add(entry);
        if (context.mounted) _snack(context, 'Saved to the Songs library ${lib.where}');
      } on CloudError {
        await DeviceLibrary.instance.add(entry);
        if (context.mounted) _snack(context, 'The server can\'t be reached: saved on this device instead.');
      }
    });
    return;
  }
  if (await loadPresetIntoAmp(context, conv)) onLoaded?.call();
}

/// Asks which slot to use (the first empty "Init" one by default) and writes the preset there.
/// Returns true once it is on the amp.
Future<bool> loadPresetIntoAmp(BuildContext context, PresetConversion conv) async {
  final c = AmpScope.of(context);
  if (conv.preset.slots.every((s) => s.isEmpty)) {
    _snack(context, 'This amp has none of the preset\'s blocks.');
    return false;
  }
  var target = List.generate(presetCount, (i) => i).firstWhere((i) => c.presets[i]?.name == 'Init', orElse: () => c.current);
  final slot = await showDialog<int>(
    context: context,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, setState) => AlertDialog(
        title: Text('Load “${conv.preset.name}”'),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          DropdownButtonFormField<int>(
            initialValue: target,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Into preset slot'),
            items: [
              for (var i = 0; i < presetCount; i++)
                DropdownMenuItem(value: i, child: Text('${presetNumber(i)}  ${c.presets[i]?.name ?? ''}', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (v) => setState(() => target = v ?? target),
          ),
          const SizedBox(height: 12),
          Text(
            [
              if (c.presets[target]?.name != 'Init') 'This replaces “${c.presets[target]?.name}” on the amp.',
              if (c.dirty) 'Unsaved edits to the current sound are lost.',
            ].join(' '),
            style: const TextStyle(color: Palette.muted, fontSize: 13),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, target), child: const Text('Load')),
        ],
      ),
    ),
  );
  if (slot == null || !context.mounted) return false;
  var ok = false;
  await runAction(context, () async {
    await c.writePreset(slot, conv.preset);
    ok = true;
  });
  if (!ok || !context.mounted) return false;
  _snack(
      context,
      conv.skipped.isEmpty
          ? '“${conv.preset.name}” is on preset ${presetNumber(slot)}'
          : 'Loaded on ${presetNumber(slot)} without: ${conv.skipped.join(', ')} (not on this amp)');
  return true;
}

class _ScanPage extends StatefulWidget {
  const _ScanPage();
  @override
  State<_ScanPage> createState() => _ScanPageState();
}

class _ScanPageState extends State<_ScanPage> {
  final controller = MobileScannerController(formats: const [BarcodeFormat.qrCode]);
  bool done = false;

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Scan a preset')),
        body: Stack(children: [
          MobileScanner(
            controller: controller,
            onDetect: (capture) {
              if (done) return;
              for (final b in capture.barcodes) {
                final v = b.rawValue;
                if (v != null && v.contains(shareCodePrefix)) {
                  done = true;
                  Navigator.pop(context, v);
                  return;
                }
              }
            },
            errorBuilder: (context, e) => Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  e.errorCode == MobileScannerErrorCode.permissionDenied
                      ? 'The app needs the camera to scan. Allow it in the system settings.'
                      : 'The camera isn\'t available: ${e.errorDetails?.message ?? e.errorCode.name}',
                  textAlign: TextAlign.center,
                ),
              ),
            ),
          ),
          const Align(
            alignment: Alignment.bottomCenter,
            child: Padding(
              padding: EdgeInsets.all(24),
              child: Text('Point the camera at the preset\'s QR code.', style: TextStyle(color: Colors.white, shadows: [Shadow(blurRadius: 6)])),
            ),
          ),
        ]),
      );
}
