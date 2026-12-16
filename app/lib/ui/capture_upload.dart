import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../client/amp_client.dart';
import '../protocol/namb.dart';
import 'common.dart';
import 'ir_upload.dart' show MissingIrNote;

/// Lets the user pick a NAM capture (.nam or .namb), converts it and uploads it with a progress
/// dialog. When [selectInSlot] is given, that Capture block switches to it.
Future<void> pickAndUploadCapture(BuildContext context, AmpClient c, {int? selectInSlot}) async {
  final messenger = ScaffoldMessenger.of(context);
  if (!c.filesSupported) {
    messenger.showSnackBar(const SnackBar(content: Text('Update the amp firmware to upload captures.')));
    return;
  }
  final file = await FilePicker.pickFile(type: FileType.custom, allowedExtensions: ['nam', 'namb']);
  if (file == null || !context.mounted) return;
  final bytes = await file.readAsBytes();
  if (!context.mounted) return;
  final name = file.name.replaceAll(RegExp(r'\.(nam|namb)$', caseSensitive: false), '');

  // Check the file before opening the progress dialog, so an A1 capture gets a clear message.
  try {
    captureFromFile(bytes);
  } on CaptureFormatError catch (e) {
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Can\'t use "$name"'),
        content: Text(e.message),
        actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('OK'))],
      ),
    );
    return;
  }
  if (!context.mounted) return;

  final progress = ValueNotifier<double>(0);
  showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (_) => AlertDialog(
      title: Text('Uploading "$name"'),
      content: ValueListenableBuilder<double>(
        valueListenable: progress,
        builder: (_, v, __) => LinearProgressIndicator(value: v == 0 ? null : v),
      ),
    ),
  );
  try {
    final id = await c.uploadCapture(name, bytes, onProgress: (v) => progress.value = v);
    if (selectInSlot != null) {
      final d = c.block(c.edit!.slots[selectInSlot].typeId);
      final i = d?.paramIndex('capture') ?? -1;
      if (i >= 0) {
        c.setParam(selectInSlot, i, id.toDouble());
        c.commitParam();
      }
    }
    messenger.showSnackBar(SnackBar(content: Text('"$name" is on the amp')));
  } catch (e) {
    messenger.showSnackBar(SnackBar(content: Text('Upload failed: $e')));
  } finally {
    if (context.mounted) Navigator.of(context, rootNavigator: true).pop();
    progress.dispose();
  }
}

/// The capture the Capture amp block in [slot] plays, with an upload button.
class CaptureSelector extends StatelessWidget {
  const CaptureSelector({super.key, required this.slot});
  final int slot;

  @override
  Widget build(BuildContext context) {
    final c = AmpScope.of(context);
    final d = c.block(c.edit!.slots[slot].typeId)!;
    final i = d.paramIndex('capture');
    if (i < 0) return const SizedBox.shrink();
    final current = c.edit!.slots[slot].values[i].round();
    final items = <DropdownMenuItem<int>>[
      const DropdownMenuItem(value: 0, child: Text('No capture')),
      for (final f in c.captures) DropdownMenuItem(value: f.id, child: Text(f.name, overflow: TextOverflow.ellipsis)),
      if (current != 0 && !c.captures.any((f) => f.id == current))
        DropdownMenuItem(value: current, child: Text(c.captureName(current))),
    ];
    final selector = Row(children: [
      const SizedBox(width: 90, child: Text('Capture', style: TextStyle(color: Palette.muted))),
      Expanded(
        child: DropdownButton<int>(
          isExpanded: true,
          value: current,
          items: items,
          onChanged: (v) {
            if (v == null) return;
            c.setParam(slot, i, v.toDouble());
            c.commitParam();
          },
        ),
      ),
      IconButton(
        tooltip: 'Upload a NAM capture (.nam)',
        icon: const Icon(Icons.upload_file),
        onPressed: () => pickAndUploadCapture(context, c, selectInSlot: slot),
      ),
    ]);
    final note = current == 0
        ? 'Pick a capture, or upload an A2 capture (.nam) from TONE3000. Until then the guitar passes straight through.'
        : c.captureMissing(current)
            ? 'This capture is no longer on the amp, so the guitar passes straight through. Upload it again or pick another.'
            : null;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        selector,
        if (note != null) MissingIrNote(text: note),
      ]),
    );
  }
}
